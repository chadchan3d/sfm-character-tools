# -*- coding: utf-8 -*-
"""Focused offline tests of the shared process detector (TEST-ONLY; updater and Workshop Setup).

No SFM and no Steam process is started, stopped or inspected beyond the ordinary process list. The
controlled-process tests run renamed copies of Windows' own sort.exe from a temporary folder; they
wait for input that never comes and end when their input is closed. The integrity tests also start this
file's own Python with restricted copies of the tester's token (support/isolated.py); none is elevated.

usage: python -B updater/tests/test_process_gate.py
"""
import ctypes
import json
import locale
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from ctypes import wintypes as wt
from unittest import mock

sys.dont_write_bytecode = True
UPDATER = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [UPDATER, os.path.join(UPDATER, "tests", "support")]

import isolated  # noqa: E402

from sfm_character_tools_updater import hooks, process_gate  # noqa: E402
from sfm_character_tools_updater.messages import Stop  # noqa: E402

ME = (os.getpid(), "python.exe")
END = process_gate.ERROR_NO_MORE_FILES
OTHERS = [(0, "[System Process]"), (4, "System"), (500, "steam.exe"), (501, "explorer.exe")]


def decide(*names, end=END, me=True, first=1000):
    entries = OTHERS + ([ME] if me else []) + [(first + i, n) for i, n in enumerate(names)]
    with mock.patch.object(hooks, "process_snapshot", lambda: (entries, end)):
        return process_gate.process_status()


class DecisionTests(unittest.TestCase):
    def check(self, report, status, *blockers):
        self.assertEqual((report[0], report.blockers), (status, blockers), report)

    def test_editor_launcher_and_both_are_identified_separately(self):
        self.check(decide(), "CLEAR")
        self.check(decide("sfm.exe"), "RUNNING", ("sfm.exe", 1000))
        self.check(decide("qsdklauncher.exe"), "RUNNING", ("qsdklauncher.exe", 1000))
        self.check(decide("qsdklauncher.exe", "sfm.exe"), "RUNNING", ("sfm.exe", 1001), ("qsdklauncher.exe", 1000))

    def test_every_instance_is_reported_and_case_is_ignored(self):
        report = decide("SFM.EXE", "QSDKLauncher.exe", "Sfm.exe", "sfm.exe")
        self.check(report, "RUNNING", ("sfm.exe", 1000), ("sfm.exe", 1002), ("sfm.exe", 1003),
                   ("qsdklauncher.exe", 1001))
        for pid in ("1000", "1001", "1002", "1003"):
            self.assertIn(pid, report[1])

    def test_similar_names_and_our_own_programs_do_not_block(self):
        names = ("notsfm.exe", "sfm", "sfm.exe.bak", "sfm.exe ", " sfm.exe", "sfm_x64.exe", "sfm.com", "my sfm.exe",
                 "qsdklauncher", "qsdklauncher2.exe", "xqsdklauncher.exe", "SCT_Setup.exe",
                 "SFM Control Group Updater.exe", "sct-updater-worker.exe", "Steam.exe", "steamwebhelper.exe",
                 "GameOverlayUI.exe", "hlmv.exe", "プロセス.exe", "Überwachung.exe")
        self.check(decide(*names), "CLEAR")
        for name in names:
            with self.subTest(name=name):
                self.check(decide(name), "CLEAR")

    def test_incomplete_or_malformed_enumeration_is_unknown_and_never_clear(self):
        self.check(decide(end=0), "UNKNOWN")
        self.check(decide(end=5), "UNKNOWN")
        self.check(decide(end=None), "UNKNOWN")
        self.check(decide(""), "UNKNOWN")
        self.check(decide(None), "UNKNOWN")
        self.check(decide(me=False), "UNKNOWN")
        for bad in (([], END), ([ME], 6), (None, END), ([ME, (7,)], END), ([(ME[0], 42)], END), None, "text"):
            with self.subTest(snapshot=bad), mock.patch.object(hooks, "process_snapshot", lambda bad=bad: bad):
                self.assertEqual(process_gate.process_status()[0], "UNKNOWN")

        def fail():
            raise OSError("access denied")
        with mock.patch.object(hooks, "process_snapshot", fail):
            report = process_gate.process_status()
        self.check(report, "UNKNOWN")
        self.assertIn("access denied", report[1])

    def test_unknown_keeps_what_was_seen_without_calling_it_running(self):
        for report in (decide("sfm.exe", end=5), decide("sfm.exe", ""), decide("sfm.exe", me=False)):
            self.check(report, "UNKNOWN", ("sfm.exe", 1000))
            self.assertIn("did show sfm.exe (process 1000)", report[1])

    def test_existing_callers_still_receive_a_status_and_reason_pair(self):
        report = decide("sfm.exe")
        status, reason = report
        self.assertEqual((len(report), report), (2, (status, reason)))
        self.assertEqual(json.loads(json.dumps({"process_status": report})), {"process_status": [status, reason]})
        with mock.patch.object(hooks, "process_snapshot", lambda: ([ME], END)):
            self.assertEqual(process_gate.process_status(no_window=True)[0], "CLEAR")
            self.assertEqual(process_gate.gate("pre-lock")[0], "CLEAR")

    def test_gate_refuses_everything_but_clear(self):
        for entries, end, status in (([ME, (9, "sfm.exe")], END, "RUNNING"),
                                     ([ME, (9, "qsdklauncher.exe")], END, "RUNNING"), ([ME], 5, "UNKNOWN")):
            with self.subTest(status=status), mock.patch.object(hooks, "process_snapshot", lambda: (entries, end)):
                with self.assertRaises(Stop) as stop:
                    process_gate.gate("pre-lock")
                self.assertEqual((stop.exception.outcome, stop.exception.details["reason"]),
                                 ("REFUSED", "SFM process status " + status))
                journal = []
                with self.assertRaises(Stop) as stop:
                    process_gate.gate("post-lock", journal)
                self.assertEqual((stop.exception.outcome, journal[0]["t"], len(journal)), ("ABANDONED", "ABANDONED", 1))


class FakeKernel:
    """The four Tool Help calls over a scripted process list, recording handles and structure sizes."""

    def __init__(self, entries, end=END, create=77, close=True, crash=None):
        self.entries, self.end, self.create, self.closes, self.crash = list(entries), end, create, close, crash
        self.closed, self.sizes, self.calls = [], [], []

    def CreateToolhelp32Snapshot(self, flags, pid):
        self.calls.append((flags, pid))
        ctypes.set_last_error(24)
        return self.create

    def _next(self, handle, ref):
        entry = ref._obj
        self.sizes.append(entry.dwSize)
        if self.crash is not None and len(self.sizes) > self.crash:
            raise OSError("simulated read fault")
        if not self.entries:
            ctypes.set_last_error(self.end)
            return 0
        entry.th32ProcessID, entry.szExeFile = self.entries.pop(0)
        entry.dwSize = 1  # the caller must restore the size before every call
        return 1

    Process32FirstW = Process32NextW = _next

    def CloseHandle(self, handle):
        self.closed.append(handle)
        ctypes.set_last_error(6)
        if isinstance(self.closes, Exception):
            raise self.closes
        return self.closes


class SnapshotTests(unittest.TestCase):
    def run_with(self, kernel):
        with mock.patch.object(process_gate, "_k32", kernel):
            return process_gate.process_status()

    def test_enumeration_size_order_and_handle_release(self):
        kernel = FakeKernel(OTHERS + [ME, (9, "sfm.exe")])
        report = self.run_with(kernel)
        self.assertEqual((report[0], report.blockers), ("RUNNING", (("sfm.exe", 9),)))
        self.assertEqual((kernel.calls, kernel.closed), ([(2, 0)], [77]))
        self.assertEqual(set(kernel.sizes), {ctypes.sizeof(process_gate.PROCESSENTRY32W)})
        self.assertEqual(ctypes.sizeof(process_gate.PROCESSENTRY32W),
                         568 if ctypes.sizeof(ctypes.c_void_p) == 8 else 556)

    def test_every_failure_is_unknown_and_releases_the_handle_once(self):
        for name, kernel, closed in (
                ("no snapshot", FakeKernel([ME], create=process_gate.w32.INVALID_HANDLE_VALUE), []),
                ("null snapshot", FakeKernel([ME], create=None), []),
                ("first call fails", FakeKernel([], end=5), [77]),
                ("empty list", FakeKernel([]), [77]),
                ("fails part way", FakeKernel([ME], end=299), [77]),
                ("ends without an error code", FakeKernel([ME], end=0), [77]),
                ("read raises", FakeKernel(OTHERS + [ME], crash=2), [77]),
                ("handle cannot be closed", FakeKernel([ME], close=False), [77])):
            with self.subTest(case=name):
                report = self.run_with(kernel)
                self.assertEqual((report[0], kernel.closed), ("UNKNOWN", closed), report)

    def test_blockers_seen_before_a_failure_are_kept(self):
        seen, blockers = [ME, (9, "sfm.exe"), (8, "QSDKLauncher.exe")], (("sfm.exe", 9), ("qsdklauncher.exe", 8))
        for name, kernel, limit, reason in (
                ("read raises", FakeKernel(seen + OTHERS, crash=3), None, "simulated read fault"),
                ("read fails", FakeKernel(seen, end=299), None, "ended unexpectedly"),
                ("too many entries", FakeKernel(seen + OTHERS * 5), 3, "did not end"),
                ("handle cannot be closed", FakeKernel(seen + OTHERS, close=False), None, "CloseHandle failed"),
                ("closing raises", FakeKernel(seen + OTHERS, close=OSError("close fault")), None, "close fault"),
                ("read raises, then closing fails", FakeKernel(seen + OTHERS, crash=3, close=False), None, "read fault; CloseHandle")):
            with self.subTest(case=name), mock.patch.object(process_gate, "MAX_ENTRIES", limit or process_gate.MAX_ENTRIES), \
                    mock.patch.object(process_gate, "_k32", kernel):
                report = process_gate.process_status()
                self.assertEqual((report[0], report.blockers, kernel.closed), ("UNKNOWN", blockers, [77]))
                self.assertIn(reason, report[1])
                self.assertIn("it did show sfm.exe (process 9), qsdklauncher.exe (process 8)", report[1])
                kernel.entries, kernel.sizes = seen + OTHERS * 5, []
                with self.assertRaises(Stop):
                    process_gate.gate("pre-lock")

    def test_an_enumeration_that_never_ends_is_unknown(self):
        kernel = FakeKernel([ME] * 60)
        with mock.patch.object(process_gate, "MAX_ENTRIES", 50):
            report = self.run_with(kernel)
        self.assertEqual((report[0], kernel.closed), ("UNKNOWN", [77]))
        self.assertIn("did not end", report[1])


def level_is(level):
    return mock.patch.object(process_gate, "_integrity_level", lambda: level)


class FakeToken:
    """advapi32's three calls over a scripted answer; handles are recorded by the kernel part."""

    def __init__(self, opens=True, reads=True, sid=None, valid=True):
        self.opens, self.reads, self.valid, self.closed = opens, reads, valid, []
        self.sid = None if sid is None else ctypes.create_string_buffer(sid, len(sid))

    def OpenProcessToken(self, process, access, ref):
        self.access = access
        ref._obj.value = 55
        ctypes.set_last_error(5)
        return self.opens

    def GetTokenInformation(self, token, kind, data, size, ref):
        self.kind = kind
        ctypes.set_last_error(6)
        label = process_gate.TOKEN_MANDATORY_LABEL.from_buffer(data)
        label.Sid = ctypes.addressof(self.sid) if self.sid else None
        return self.reads

    def IsValidSid(self, sid):
        return self.valid

    def GetCurrentProcess(self):
        return -1

    def CloseHandle(self, handle):
        self.closed.append(handle.value)
        return True


def sid(*values, authority=16):
    return bytes((1, len(values), 0, 0, 0, 0, 0, authority)) + b"".join(v.to_bytes(4, "little") for v in values)


class IntegrityTests(unittest.TestCase):
    def test_only_medium_and_above_use_the_process_list(self):
        for level in (0, 0x0FFF, 0x1000, 0x1FFF):
            for names in ((), ("sfm.exe",), ("qsdklauncher.exe",), ("sfm.exe", "qsdklauncher.exe")):
                with self.subTest(level=level, names=names), level_is(level):
                    report = decide(*names)
                    self.assertEqual((report[0], report.blockers), ("UNKNOWN", ()))
                    self.assertIn("below medium integrity", report[1])
        for level in (0x2000, 0x2100, 0x3000, 0x4000):  # medium, medium plus, high, system
            with self.subTest(level=level), level_is(level):
                self.assertEqual([decide(*n)[0] for n in ((), ("sfm.exe",), ("qsdklauncher.exe",))],
                                 ["CLEAR", "RUNNING", "RUNNING"])
                self.assertEqual(decide(end=5)[0], "UNKNOWN")

    def answer(self, fake):
        with mock.patch.object(process_gate, "_a32", fake), mock.patch.object(process_gate, "_token_k32", fake):
            return decide()

    def test_level_is_read_from_a_query_only_token_that_is_released(self):
        for level, status in ((0x1000, "UNKNOWN"), (0x2000, "CLEAR"), (0x3000, "CLEAR")):
            fake = FakeToken(sid=sid(level))
            self.assertEqual(self.answer(fake)[0], status)
            self.assertEqual((fake.access, fake.kind, fake.closed), (8, 25, [55]))

    def test_every_failure_to_read_the_level_is_unknown_and_refused(self):
        for name, fake, closed in (
                ("token can't be opened", FakeToken(opens=False), []),
                ("level can't be read", FakeToken(reads=False, sid=sid(0x2000)), [55]),
                ("no SID", FakeToken(), [55]),
                ("invalid SID", FakeToken(sid=sid(0x2000), valid=False), [55]),
                ("another kind of SID", FakeToken(sid=sid(0x2000, authority=5)), [55]),
                ("two values", FakeToken(sid=sid(0x2000, 0x2000)), [55]),
                ("no value", FakeToken(sid=sid()), [55])):
            with self.subTest(case=name):
                report = self.answer(fake)
                self.assertEqual((report[0], report.blockers, fake.closed), ("UNKNOWN", (), closed), report)
                self.assertIn("integrity level could not be read", report[1])
        with mock.patch.object(process_gate, "_integrity_level", side_effect=RuntimeError("injected")):
            for gate, journal in (("pre-lock", None), ("post-lock", []), ("recovery", None)):
                with self.assertRaises(Stop) as stop:
                    process_gate.gate(gate, journal)
                self.assertEqual(stop.exception.details["status"], "UNKNOWN")


def token(level=None, deny=(), privileges=True, lua=False):
    """A copy of the tester's own token with fewer rights, never more."""
    a, own, new = isolated.adv, wt.HANDLE(), wt.HANDLE()
    isolated._ok(a.OpenProcessToken(isolated.k32.GetCurrentProcess(), 0x00AF, ctypes.byref(own)), "OpenProcessToken")
    groups = (isolated.SidAttr * max(len(deny), 1))()
    for i, name in enumerate(deny):
        isolated._ok(a.ConvertStringSidToSidW(name, ctypes.cast(ctypes.byref(groups[i]), ctypes.POINTER(ctypes.c_void_p))), "sid")
    isolated._ok(a.CreateRestrictedToken(own, (0 if privileges else 1) | (4 if lua else 0), len(deny),
                                         groups if deny else None, 0, None, 0, None, ctypes.byref(new)), "restrict")
    if level is not None:
        value = ctypes.c_void_p()
        isolated._ok(a.ConvertStringSidToSidW("S-1-16-%d" % level, ctypes.byref(value)), "level")
        label = isolated.SidAttr(value, 0x20)
        isolated._ok(a.SetTokenInformation(new, 25, ctypes.byref(label), ctypes.sizeof(label)), "set level")
    isolated.k32.CloseHandle(own)
    return new


ANSWERS = ("CLEAR", "RUNNING", "UNKNOWN")
ASK = ("import sys; sys.dont_write_bytecode = True; sys.path.insert(0, %r); "
       "from sfm_character_tools_updater import process_gate as g; a = %r; entries, end = g._snapshot(); "
       "sys.exit(100 + 10 * a.index(g.process_status()[0]) + a.index(g._decide(entries, end)[0]))" % (UPDATER, ANSWERS))


class RealTokenTests(unittest.TestCase):
    """The real Windows answers, in a real process with each kind of token."""

    def ask(self, **kw):
        """(the detector's answer, the answer from the process list alone) inside such a process."""
        with mock.patch.object(isolated, "token", lambda: token(**kw)):
            p = isolated.Program([sys.executable, "-I", "-c", ASK], dict(os.environ), UPDATER)
        p.wait(30)
        self.assertIn(p.returncode, range(100, 123))
        return ANSWERS[(p.returncode - 100) // 10], ANSWERS[(p.returncode - 100) % 10]

    def test_each_kind_of_token_with_neither_either_and_both(self):
        if process_gate.process_status()[0] != "CLEAR":
            self.skipTest("SFM or its SDK Launcher is open; controlled processes were not started")
        folder = tempfile.mkdtemp(prefix="sct_gate_test_")
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        for names in ((), ("sfm.exe",), ("qsdklauncher.exe",), ("sfm.exe", "qsdklauncher.exe")):
            children = []
            try:
                for name in names:
                    path = os.path.join(folder, name)
                    if not os.path.exists(path):
                        shutil.copyfile(os.path.join(os.environ["SystemRoot"], "System32", "sort.exe"), path)
                    children.append(subprocess.Popen([path], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                                     creationflags=subprocess.CREATE_NO_WINDOW))
                usual = "RUNNING" if names else "CLEAR"
                for kind, kw, want in (
                        ("ordinary", {}, usual),
                        ("medium, a group denied", {"deny": ("S-1-5-11",)}, usual),
                        ("medium, without privileges", {"privileges": False}, usual),
                        ("medium, as a standard user", {"lua": True, "deny": ("S-1-5-32-544",)}, usual),
                        ("low", {"level": 0x1000}, "UNKNOWN"),
                        ("low, without privileges", {"level": 0x1000, "privileges": False}, "UNKNOWN")):
                    with self.subTest(names=names, kind=kind):
                        answer, listed = self.ask(**kw)
                        self.assertEqual([c.poll() for c in children], [None] * len(names))  # alive throughout
                        print("  open: %-26s %-28s -> %-8s (process list alone: %s)" % (
                            " + ".join(names) or "neither", kind, answer, listed))
                        self.assertEqual(answer, want)
            finally:
                for child in children:
                    child.stdin.close()
                    child.wait(10)

    def test_the_tests_themselves_are_not_elevated(self):
        self.assertEqual(process_gate._integrity_level(), 0x2000)
        self.assertFalse(ctypes.WinDLL("shell32").IsUserAnAdmin())


class RealWindowsTests(unittest.TestCase):
    """The product's own Windows query: no seam, no substitution."""

    def test_product_leaves_the_test_seam_empty(self):
        self.assertIsNone(hooks.process_snapshot)
        self.assertFalse(hasattr(hooks, "process_query"))
        self.assertFalse(hasattr(process_gate, "subprocess"))

    def test_real_enumeration_is_complete_and_starts_no_program(self):
        with mock.patch.object(subprocess, "Popen", side_effect=AssertionError("no child process")), \
                mock.patch.object(os, "system", side_effect=AssertionError("no child process")):
            entries, end = process_gate._snapshot()
            report = process_gate.process_status()
        self.assertEqual(end, END)
        self.assertIn(os.getpid(), [pid for pid, name in entries])
        self.assertTrue(all(name for pid, name in entries))
        self.assertIn(report[0], ("CLEAR", "RUNNING"))

    def test_result_does_not_depend_on_the_display_language(self):
        kernel = ctypes.WinDLL("kernel32")
        kernel.SetThreadUILanguage.restype = kernel.GetThreadUILanguage.restype = wt.WORD
        before, saved = kernel.GetThreadUILanguage(), locale.setlocale(locale.LC_ALL)
        seen = set()
        try:
            for lcid, name in ((0x409, "English_United States"), (0x407, "German_Germany"), (0x411, "Japanese_Japan"),
                               (0x419, "Russian_Russia"), (0x41F, "Turkish_Turkey")):
                kernel.SetThreadUILanguage(lcid)
                try:
                    locale.setlocale(locale.LC_ALL, name)
                except locale.Error:
                    pass
                seen.add(process_gate.process_status()[0])
                self.assertEqual(decide("SFM.EXE", "QSDKLAUNCHER.EXE")[0], "RUNNING")
        finally:
            locale.setlocale(locale.LC_ALL, saved)
            kernel.SetThreadUILanguage(before)
        self.assertEqual(len(seen), 1, seen)
        self.assertNotIn("UNKNOWN", seen)

    def test_repeated_checks_do_not_accumulate_handles(self):
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.GetCurrentProcess.restype = wt.HANDLE
        kernel.GetProcessHandleCount.argtypes = [wt.HANDLE, ctypes.POINTER(wt.DWORD)]

        def handles():
            count = wt.DWORD()
            self.assertTrue(kernel.GetProcessHandleCount(kernel.GetCurrentProcess(), ctypes.byref(count)))
            return count.value
        for _ in range(5):
            process_gate.process_status()
        before = handles()
        results = {process_gate.process_status()[0] for _ in range(400)}  # one full five-minute wait
        self.assertLessEqual(handles() - before, 2)
        self.assertNotIn("UNKNOWN", results)

    def test_controlled_windowless_processes_are_detected_and_cleared(self):
        if process_gate.process_status()[0] != "CLEAR":
            self.skipTest("SFM or its SDK Launcher is open; controlled processes were not started")
        folder = tempfile.mkdtemp(prefix="sct_gate_test_")
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        source = os.path.join(os.environ["SystemRoot"], "System32", "sort.exe")
        children = []

        def start(name):
            path = os.path.join(folder, name)
            if not os.path.exists(path):
                shutil.copyfile(source, path)
            child = subprocess.Popen([path], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
            children.append(child)
            return child.pid

        def stop(child):
            child.stdin.close()
            child.wait(10)
            children.remove(child)

        def expect(status, *blockers):
            deadline = time.monotonic() + 5
            while True:
                report = process_gate.process_status()
                if (report[0], report.blockers) == (status, blockers) or time.monotonic() > deadline:
                    break
                time.sleep(.05)
            self.assertEqual((report[0], report.blockers), (status, blockers), report)
        try:
            start("notsfm.exe")
            expect("CLEAR")
            launcher = start("QSDKLauncher.exe")
            expect("RUNNING", ("qsdklauncher.exe", launcher))
            editors = sorted((start("SFM.exe"), start("SFM.exe")))
            expect("RUNNING", ("sfm.exe", editors[0]), ("sfm.exe", editors[1]), ("qsdklauncher.exe", launcher))
            stop(next(c for c in children if c.pid == launcher))
            expect("RUNNING", ("sfm.exe", editors[0]), ("sfm.exe", editors[1]))
            stop(next(c for c in children if c.pid == editors[0]))
            expect("RUNNING", ("sfm.exe", editors[1]))
            stop(next(c for c in children if c.pid == editors[1]))
            expect("CLEAR")
        finally:
            for child in list(children):
                stop(child)


if __name__ == "__main__":
    unittest.main()
