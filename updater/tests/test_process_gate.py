# -*- coding: utf-8 -*-
"""Focused offline tests of the shared process detector (TEST-ONLY; updater and Workshop Setup).

No SFM and no Steam process is started, stopped or inspected beyond the ordinary process list. The
controlled-process test runs renamed copies of Windows' own sort.exe from a temporary folder; they
wait for input that never comes and end when their input is closed.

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
sys.path.insert(0, UPDATER)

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
