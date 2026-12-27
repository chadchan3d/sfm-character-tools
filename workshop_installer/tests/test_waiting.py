"""Waiting for SFM to close: one request, at most one handoff. Native controls, a scripted detector and
a scripted clock; core.install is replaced, so nothing is installed. No SFM or live installation access."""
import ctypes
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from ctypes import wintypes as wt
from pathlib import Path
from unittest import mock

from workshop_installer import app, core
from workshop_installer.window import user32
from updater.sfm_character_tools_updater.process_gate import ProcessStatus
from test_window import caption, labels, message

user32.GetDlgCtrlID.argtypes = [wt.HWND]
user32.SetFocus.argtypes = [wt.HWND]

SFM, SDK = (core.EDITOR, 41), (core.LAUNCHER, 42)
CLEAR = ProcessStatus("CLEAR", "complete list")
EDITOR = ProcessStatus("RUNNING", "sfm.exe (process 41)", [SFM])
LAUNCHER = ProcessStatus("RUNNING", "qsdklauncher.exe (process 42)", [SDK])
BOTH = ProcessStatus("RUNNING", "sfm.exe (process 41), qsdklauncher.exe (process 42)", [SFM, SDK])
UNKNOWN = ProcessStatus("UNKNOWN", "the process list was empty")
WAIT, POLL = app.WAIT_SECONDS, app.POLL_SECONDS


class Detector:
    """Returns one scripted report per check; the last repeats."""

    def __init__(self, *reports):
        self.reports, self.checks = list(reports), 0

    def __call__(self):
        self.checks += 1
        return self.reports.pop(0) if len(self.reports) > 1 else self.reports[0]


class WaitingCase(unittest.TestCase):
    def setUp(self):
        self.now = 1000.0
        self.setup = app.SetupWindow(Path("game"), None, Path("SCT_Setup.exe"))
        self.window = self.setup.window
        self.addCleanup(self.window.dispose)
        self.addCleanup(lambda: setattr(self.setup, "prepared", None))
        self.setup.clock = lambda: self.now
        self.setup.busy = False
        self.window.set_busy(False)
        self.setup.prepared = mock.Mock(package="p" * 64, files={core.MASTER: "new"}, root=Path("temporary package"))
        self.snapshot = {core.MASTER: "old"}
        self.review()
        patcher = mock.patch.object(core, "install", return_value={"backup": None})
        self.install = patcher.start()
        self.addCleanup(patcher.stop)
        patcher = mock.patch.object(core, "check_destination")  # real folders: test_waiting_disposable.py
        self.destination = patcher.start()
        self.addCleanup(patcher.stop)
        for name in ("_Lock", "_LegacyLock", "_backup_master", "_write_json", "recover", "uninstall"):
            patcher = mock.patch.object(core, name, side_effect=AssertionError(name + " must not run"))
            patcher.start()
            self.addCleanup(patcher.stop)

    def review(self):
        self.setup.review({"operation": None, "existing": True, "installed_version": "1.0.0",
                           "summary": {"snapshot": self.snapshot, "existing": True, "version": "1.1.0"}})

    def detect(self, *reports):
        self.detector = Detector(*reports)
        patcher = mock.patch.object(core, "process_status", self.detector)
        patcher.start()
        self.addCleanup(patcher.stop)

    def action(self, label):
        return user32.GetDlgCtrlID(next(h for h in self.window.buttons if caption(h) == label))

    def click(self, label):
        self.window._message(self.window.hwnd, 0x111, self.action(label), 0)

    def tick(self, seconds=POLL):
        self.now += seconds
        self.window._message(self.window.hwnd, 0x113, 1, 0)

    def title(self):
        return caption(self.window.children[0])

    def text(self):
        return message(self.window)

    def finish(self):
        if self.setup.worker is not None:
            self.setup.worker.join(5)
            self.setup.poll()

    def assert_disarmed(self, ticks=8):
        """No later check, timer tick or clear result installs anything."""
        self.assertIsNone(self.setup.request)
        self.detector.reports, checks = [CLEAR], self.detector.checks
        for _ in range(ticks):
            self.tick()
        self.assertEqual(self.detector.checks, checks)
        self.install.assert_not_called()

    def start_waiting(self, *reports):
        self.detect(*reports)
        self.click("Update / Reinstall")
        self.assertIsNotNone(self.setup.request)
        self.install.assert_not_called()


class DispatchTests(WaitingCase):
    def assert_installed_once(self):
        self.finish()
        for _ in range(8):
            self.tick()
        self.install.assert_called_once_with(self.setup.game, self.setup.prepared, self.snapshot)
        self.assertIsNone(self.setup.request)

    def test_closed_programs_proceed_at_once(self):
        self.detect(CLEAR)
        self.click("Update / Reinstall")
        self.assertIn("Installing SFM Character Tools", self.title())
        self.assertEqual(self.detector.checks, 1)
        self.assert_installed_once()

    def test_running_clear_clear_dispatches_once_at_the_default_timing(self):
        self.assertEqual((POLL, app.CLEAR_SAMPLES, app.GUIDANCE_SECONDS, WAIT), (0.75, 2, 10, 300))
        self.start_waiting(EDITOR, CLEAR)
        self.tick(0.70)
        self.assertEqual(self.detector.checks, 1)  # the 50 ms window timer is not the polling interval
        self.tick(0.05)
        self.assertEqual(self.detector.checks, 2)
        self.assertIsNotNone(self.setup.request)
        self.install.assert_not_called()
        self.tick(0.70)
        self.assertEqual(self.detector.checks, 2)
        self.tick(0.05)
        self.assertEqual(self.detector.checks, 3)
        self.assertIn("Installing SFM Character Tools", self.title())
        self.assertIsNone(self.setup.request)
        self.assertEqual(labels(self.window), set())
        self.assert_installed_once()
        self.assertEqual(self.title(), "Installation complete")

    def test_either_blocker_returning_resets_the_count(self):
        for returning in (EDITOR, LAUNCHER, BOTH):
            with self.subTest(returning=returning[1]):
                self.review()
                self.install.reset_mock()
                self.start_waiting(EDITOR, CLEAR, returning, CLEAR, returning, CLEAR, CLEAR)
                for _ in range(5):
                    self.tick()
                self.install.assert_not_called()
                self.tick()
                self.assertEqual(self.detector.checks, 7)
                self.assert_installed_once()

    def test_editor_then_launcher_must_both_close(self):
        self.start_waiting(BOTH, EDITOR, LAUNCHER, CLEAR, CLEAR)
        self.assertIn("Source Filmmaker and the SDK Launcher are still running", self.text())
        self.tick()
        self.assertEqual(self.title(), "Waiting for Source Filmmaker to close")
        self.tick()
        self.assertEqual(self.title(), "Waiting for the SDK Launcher to close")
        self.tick()
        self.install.assert_not_called()
        self.tick()
        self.assert_installed_once()

    def test_duplicate_and_stale_clicks_cannot_add_a_request(self):
        self.detect(EDITOR, CLEAR)
        old = self.action("Update / Reinstall")
        self.window._message(self.window.hwnd, 0x111, old, 0)
        request = self.setup.request
        self.window._message(self.window.hwnd, 0x111, old, 0)  # a second, already queued click
        self.assertIs(self.setup.request, request)
        cancel = self.action("Cancel")
        self.tick()
        self.tick()
        self.window._message(self.window.hwnd, 0x111, cancel, 0)  # too late: already handed off
        self.setup.install()                                       # refused while the worker is busy
        self.assert_installed_once()

    def test_a_late_backend_refusal_is_final(self):
        self.start_waiting(EDITOR, CLEAR)
        refusal = core.ProcessRefusal("RUNNING", LAUNCHER[1], LAUNCHER.blockers)
        self.install.side_effect = refusal
        with mock.patch.object(core, "_operation", return_value=None):
            self.tick()
            self.tick()
            self.finish()
        self.assertEqual(self.title(), "Close the SDK Launcher to continue")
        self.assertIn("Setup stopped because the SDK Launcher is running. Nothing was changed.", self.text())
        self.assertEqual(labels(self.window), {"Back to Setup", "Close"})
        for _ in range(8):
            self.tick()
        self.install.assert_called_once()
        self.assertIsNone(self.setup.request)

    def test_worker_that_cannot_start_reports_and_does_not_retry(self):
        self.start_waiting(EDITOR, CLEAR)
        with mock.patch.object(app.threading, "Thread") as thread, mock.patch.object(core, "_operation", return_value=None):
            thread.return_value.start.side_effect = RuntimeError("can't start new thread")
            self.tick()
            self.tick()
            self.assertEqual(self.title(), "Installation did not start")
            self.assertIn("can't start new thread", self.setup.details)
        self.assert_disarmed()


class DisarmTests(WaitingCase):
    def test_unknown_ends_the_request_before_and_during_a_wait(self):
        for reports in ((UNKNOWN,), (EDITOR, UNKNOWN), (EDITOR, CLEAR, UNKNOWN)):
            with self.subTest(reports=len(reports)):
                self.review()
                self.detect(*reports)
                self.click("Update / Reinstall")
                for _ in reports[1:]:
                    self.tick()
                self.assertEqual(self.title(), "Could not check Source Filmmaker")
                self.assertIn("couldn't confirm whether", self.text())
                self.assertIn("The installation did not start. Nothing was changed.", self.text())
                self.assertNotIn("still running", self.text())
                self.assertNotIn("is running", self.text())
                self.assertEqual(self.setup.details, UNKNOWN[1])
                self.assertEqual(labels(self.window), {"Try Again", "Back to Setup", "Details", "Close"})
                self.assert_disarmed()
        self.detector.reports = [CLEAR]
        self.click("Try Again")  # an explicit new request, shown with its destination
        self.finish()
        self.install.assert_called_once_with(self.setup.game, self.setup.prepared, self.snapshot)

    def test_unknown_reports_what_was_seen_as_incomplete(self):
        self.detect(ProcessStatus("UNKNOWN", "ended early", [SFM]))
        self.click("Update / Reinstall")
        self.assertIn("The incomplete check did show that Source Filmmaker is running.", self.text())
        self.assert_disarmed()

    def test_unrecognized_status_is_treated_as_unknown(self):
        self.detect(EDITOR, ProcessStatus("SOMETHING", "else"))
        self.click("Update / Reinstall")
        self.tick()
        self.assertEqual(self.title(), "Could not check Source Filmmaker")
        self.assert_disarmed()

    def test_cancel_between_clear_results(self):
        for ticks in (0, 1):
            with self.subTest(clear_results=ticks):
                self.review()
                self.start_waiting(EDITOR, CLEAR)
                for _ in range(ticks):
                    self.tick()
                self.click("Cancel")
                self.assertEqual(self.title(), "Installation cancelled")
                self.assertIn("did not start. Nothing was changed.", self.text())
                self.assert_disarmed()

    def test_closing_the_window_while_waiting(self):
        self.start_waiting(EDITOR, CLEAR)
        self.tick()
        source = self.setup.prepared
        self.window._message(self.window.hwnd, 0x10, 0, 0)
        self.assertIsNone(self.setup.request)
        self.finish()
        source.close.assert_called_once()
        self.assertFalse(user32.IsWindow(self.window.hwnd))
        for _ in range(8):
            self.now += POLL
            self.setup.poll()
        self.install.assert_not_called()

    def test_expiry_is_fixed_from_entering_the_wait(self):
        self.start_waiting(EDITOR)
        started = self.now
        for i in range(10):  # status changes must not extend it
            self.detector.reports = [(LAUNCHER, CLEAR, BOTH, EDITOR)[i % 4]]
            self.now = started + 29 * (i + 1)
            self.tick(0)
        self.detector.reports = [EDITOR]
        self.now = started + WAIT - 0.01
        self.tick(0)
        self.assertIsNotNone(self.setup.request)
        checks = self.detector.checks
        self.detector.reports = [CLEAR]
        self.now = started + WAIT
        self.tick(0)
        self.assertEqual(self.detector.checks, checks)
        self.assertEqual(self.title(), "Setup stopped waiting")
        self.assertIn("The installation did not start. Nothing was changed.", self.text())
        self.assertEqual(labels(self.window), {"Back to Setup", "Close"})  # a new review and a new click
        self.assert_disarmed()

    def test_expiry_wins_over_a_final_clear_result(self):
        self.start_waiting(EDITOR, CLEAR)
        self.tick(WAIT - 2 * POLL)  # the first CLEAR, just before the deadline
        self.assertIsNotNone(self.setup.request)

        def slow():
            self.now += 2 * POLL
            return CLEAR
        with mock.patch.object(core, "process_status", slow):
            self.tick()  # asked before the deadline, answered after it
        self.assertEqual(self.title(), "Setup stopped waiting")
        self.assert_disarmed()

    def test_any_answer_that_arrives_after_the_deadline_expires_the_request(self):
        for late in (CLEAR, EDITOR, LAUNCHER, UNKNOWN):
            for first in (EDITOR, CLEAR):  # the late answer is the first or the second in a row
                with self.subTest(late=late[1], previous=first[0]):
                    self.review()
                    self.start_waiting(EDITOR, first)
                    self.tick()
                    self.now = self.setup.request.deadline - 0.01

                    def slow():
                        self.now += 0.02
                        return late
                    with mock.patch.object(core, "process_status", slow):
                        self.tick(0)
                    self.assertEqual(self.title(), "Setup stopped waiting")
                    self.assertEqual(labels(self.window), {"Back to Setup", "Close"})  # no Try Again
                    self.assert_disarmed()

    def test_unconfirmed_destination_folder_stops_the_handoff(self):
        for error in (core.Refusal("The installation folder changed since consent"), OSError("device not ready")):
            for reports in ((CLEAR,), (EDITOR, CLEAR)):
                with self.subTest(error=str(error), reports=len(reports)):
                    self.review()
                    self.detect(*reports)
                    self.destination.side_effect = error
                    self.click("Update / Reinstall")
                    self.tick()
                    self.tick()
                    self.assertEqual(self.title(), "Review the installation again")
                    self.assertIn(str(error), self.setup.details)
                    self.assertNotIn("Try Again", labels(self.window))
                    self.assert_disarmed()

    def test_results_that_arrive_after_the_request_ended_are_ignored(self):
        for end in (lambda: self.click("Cancel"), lambda: setattr(self.setup, "request", None),
                    lambda: self.setup.page("Other page", "text", [])):
            for late in (CLEAR, EDITOR, UNKNOWN):
                with self.subTest(late=late[0]):
                    self.review()
                    self.start_waiting(EDITOR, CLEAR)
                    self.tick()

                    def answer():
                        end()
                        return late
                    with mock.patch.object(core, "process_status", answer), \
                            mock.patch.object(self.setup, "waiting") as waiting:
                        self.tick()
                    waiting.assert_not_called()
                    self.assertNotEqual(self.title(), "Could not check Source Filmmaker")
                    self.assert_disarmed(ticks=3)

    def test_changed_source_destination_or_consent_invalidates_the_request(self):
        def edit_file_map(setup):
            setup.prepared.files[core.MASTER] = "different"

        def edit_snapshot(setup):
            setup.snapshot[core.MASTER] = "different"
        for name, change in (
                ("destination", lambda s: setattr(s, "game", Path("other game"))),
                ("package object", lambda s: setattr(s, "prepared", mock.Mock(package="p" * 64, files={core.MASTER: "new"}))),
                ("package identity", lambda s: setattr(s.prepared, "package", "q" * 64)),
                ("file map", edit_file_map), ("reviewed files", edit_snapshot),
                ("new review", lambda s: setattr(s, "snapshot", dict(self.snapshot)))):
            with self.subTest(changed=name):
                self.setup.game = Path("game")
                self.setup.prepared = mock.Mock(package="p" * 64, files={core.MASTER: "new"})
                self.snapshot = {core.MASTER: "old"}
                self.review()
                self.start_waiting(EDITOR, CLEAR)
                self.tick()
                change(self.setup)
                self.tick()
                self.assertEqual(self.title(), "Review the installation again")
                self.assertIn("did not start and nothing was changed", self.text())
                self.assert_disarmed()

    def test_every_other_page_and_operation_disarms(self):
        for name, navigate in (("page", lambda: self.setup.page("Other", "text", [])),
                               ("quiet operation", lambda: self.setup.start(None, lambda: None, lambda _: None))):
            with self.subTest(navigation=name):
                self.review()
                self.start_waiting(EDITOR, CLEAR)
                navigate()
                self.finish()
                self.assert_disarmed()

    def test_recovery_and_removal_never_wait_or_resume(self):
        self.detect(CLEAR)
        running = core.ProcessRefusal("RUNNING", EDITOR[1], EDITOR.blockers)
        for name, action, op in (("recover", self.setup.retry, {"kind": "install", "backup": None}),
                                 ("uninstall", self.setup.finish_remove, {"kind": "uninstall"}),
                                 ("uninstall", self.setup.finish_remove, None)):
            with self.subTest(operation=name, recorded=bool(op)), \
                    mock.patch.object(core, name, side_effect=running) as call, \
                    mock.patch.object(core, "_operation", return_value=op):
                self.setup.start("reset", lambda: None, lambda _: None)
                self.finish()
                action()
                self.finish()
                self.assertEqual(self.title(), "Close Source Filmmaker to continue")
                self.assertIsNone(self.setup.request)
                for _ in range(8):
                    self.tick()
                call.assert_called_once()
                self.assertEqual("still needs to be completed" in self.text(), bool(op))
        self.assert_disarmed()


class PageTests(WaitingCase):
    def test_waiting_page_names_only_detected_programs_and_keeps_the_request_visible(self):
        for report, title, verb in ((EDITOR, "Source Filmmaker", "is"), (LAUNCHER, "the SDK Launcher", "is"),
                                    (BOTH, "Source Filmmaker and the SDK Launcher", "are")):
            with self.subTest(report=report[1]):
                self.review()
                self.start_waiting(report)
                self.assertEqual(self.title(), "Waiting for %s to close" % title)
                text = self.text()
                self.assertTrue(text.startswith("%s %s still running. Installation has not started, and nothing has been "
                                                "changed." % (app.sentence(title), verb)), text)
                self.assertIn("Close %s normally. Installation will then continue automatically." % title, text)
                self.assertIn(app.STEAM, text)
                self.assertNotIn("already closed", text)
                metadata = caption(self.window.children[1])
                self.assertIn("Requested: Update / Reinstall, version 1.1.0", metadata)
                self.assertIn("Installation folder: ", metadata)
                self.assertEqual(labels(self.window), {"Cancel", "Details"})
                self.assertIn(report[1], self.setup.details)
                self.assertFalse(self.window.busy)

    def test_guidance_appears_after_about_ten_seconds_and_does_not_diagnose_a_hang(self):
        self.start_waiting(EDITOR)
        self.tick(app.GUIDANCE_SECONDS - .1)
        self.assertNotIn("already closed", self.text())
        self.tick()
        self.assertIn("If you've already closed it, it may need more time to finish closing.", self.text())
        for word in (" hang", "hung", "frozen", "not responding", "Task Manager"):
            self.assertNotIn(word, self.text())

    def test_page_is_rebuilt_only_when_something_changes(self):
        with mock.patch.object(self.window, "page", wraps=self.window.page) as page:
            self.start_waiting(EDITOR)
            for _ in range(10):
                self.tick()
            self.assertEqual(page.call_count, 1)
            self.detector.reports = [CLEAR, EDITOR]
            self.tick()
            self.tick()
            self.assertEqual(page.call_count, 1)  # a momentary CLEAR does not make the window flicker
            self.detector.reports = [BOTH]
            self.tick()
            self.assertEqual(page.call_count, 2)

    def test_effects_of_a_stopped_installation_are_reported_exactly(self):
        backup = {"name": "Animation Groups - 2026-12-27T00-00-00Z - 0123abcd.txt", "sha256": "a" * 64}
        saved = "backed up to:\nusermod/%s/%s" % (core.BACKUP_REL, backup["name"])
        record = {"kind": "install", "backup": backup}
        for name, failure, op, title, present, absent in (
                ("refused first", core.ProcessRefusal("RUNNING", "x", [SFM]), None, "Close Source Filmmaker to continue",
                 ["Nothing was changed."], ["backed up"]),
                ("refused after the record", core.ProcessRefusal("RUNNING", "x", [SFM, SDK]), record,
                 "Close Source Filmmaker and the SDK Launcher to continue",
                 ["No files were replaced in this attempt.", "interrupted installation still needs to be completed", saved],
                 ["Nothing was changed"]),
                ("unknown after the record", core.ProcessRefusal("UNKNOWN", "x"), record, "Could not check Source Filmmaker",
                 ["No files were replaced in this attempt.", saved], ["Nothing was changed", "is running"]),
                ("stopped between backup and record", core.Refusal("changed"), None, "Installation did not start",
                 ["No installed files were changed.", saved], ["Nothing was changed"]),
                ("stopped while replacing", OSError("disk"), record, "Installation incomplete",
                 ["Some files may already have been replaced.", saved], ["Nothing was changed", "did not start"])):
            with self.subTest(case=name):
                if name.startswith("stopped between"):
                    failure.saved_backup = backup
                self.setup.attempt = "installation"
                with mock.patch.object(core, "_operation", return_value=op), \
                        mock.patch.object(core, "backup_status", return_value="available"):
                    self.setup.error(self.setup.failure(failure))
                self.assertEqual(self.title(), title)
                for text in present:
                    self.assertIn(text, self.text())
                for text in absent:
                    self.assertNotIn(text, self.text())
                self.assertEqual("Open Backup Folder" in labels(self.window), saved in present)

    def test_a_backup_is_called_saved_only_when_it_was_verified(self):
        backup = {"name": "Animation Groups - 2026-12-27T00-00-00Z - 0123abcd.txt", "sha256": "a" * 64}
        record = {"kind": "install", "backup": backup}
        for status, text in (("available", "was backed up to:"), ("missing", "is missing:"),
                             ("changed", "has changed since it was saved:"), ("unverifiable", "could not be checked:"),
                             (None, "could not be checked:")):
            for failure in (core.Refusal("backup"), OSError("disk"), core.ProcessRefusal("UNKNOWN", "x"),
                            core.RecoveryConflict("cfg/x")):
                with self.subTest(status=status, failure=type(failure).__name__), \
                        mock.patch.object(core, "_operation", return_value=record), \
                        mock.patch.object(core, "backup_status", return_value=status):
                    self.setup.error(self.setup.failure(failure))
                    self.assertIn(text, self.text())
                    self.assertIn(backup["name"], self.text())
                    good = status == "available"
                    self.assertEqual("was backed up to" in self.text(), good)
                    self.assertEqual("Open Backup Folder" in labels(self.window), good)
                    self.assertEqual("cannot finish it without the original backup" in self.text(), not good)

    def test_success_reports_the_backup_and_the_restart_instruction(self):
        self.setup.success({"backup": {"name": "Animation Groups - x.txt", "sha256": "a" * 64}})
        self.assertIn("usermod/%s/Animation Groups - x.txt" % core.BACKUP_REL, self.text())
        self.assertIn("Close Setup before starting Source Filmmaker again.", self.text())
        self.assertEqual(labels(self.window), {"Open Backup Folder", "Close"})
        self.setup.success({"backup": None})
        self.assertNotIn("backed up", self.text())

    def test_long_pages_fit_their_controls_and_buttons(self):
        self.setup.game = Path("a long library folder " * 9)
        self.detect(BOTH)
        self.click("Update / Reinstall")
        self.tick(app.GUIDANCE_SECONDS + 1)
        failure = core.ProcessRefusal("UNKNOWN", "x")
        op = {"kind": "install", "backup": {"name": "Animation Groups - 2026-12-27T00-00-00Z - 0123abcd.txt"}}
        for show in (lambda: None, lambda: self.setup.unconfirmed(ProcessStatus("UNKNOWN", "x", [SFM, SDK])),
                     lambda: self.setup.error({"failure": failure, "operation": op, "record_unreadable": False,
                                               "detail": "x", "backup": op["backup"]})):
            show()
            bottom, client = 0, wt.RECT()
            user32.GetClientRect(self.window.hwnd, ctypes.byref(client))
            left = client.right
            for handle in self.window.children:
                rect = wt.RECT()
                user32.GetWindowRect(handle, ctypes.byref(rect))
                user32.MapWindowPoints(None, self.window.hwnd, ctypes.byref(rect), 2)
                self.assertGreaterEqual(rect.top, bottom if handle not in self.window.buttons else 0)
                self.assertLessEqual(rect.bottom, client.bottom)
                self.assertGreaterEqual(rect.left, 0)
                if handle in self.window.buttons:
                    self.assertGreaterEqual(rect.top, bottom)
                    self.assertLessEqual(rect.right, left)
                    left = rect.left
                else:
                    bottom = rect.bottom


class RealLoopTests(unittest.TestCase):
    """The real message loop, timer, clock and detector. Only core.install is replaced, and the blocker is a
    renamed copy of Windows' sort.exe that waits for input until the test closes it."""

    def test_closing_the_program_continues_once_without_blocking_the_window(self):
        if core.process_status()[0] != "CLEAR":
            self.skipTest("SFM or its SDK Launcher is open; the stand-in was not started")
        folder = tempfile.TemporaryDirectory(prefix="sct_wait_test_")
        self.addCleanup(folder.cleanup)
        stand_in = os.path.join(folder.name, "sfm.exe")
        shutil.copyfile(os.path.join(os.environ["SystemRoot"], "System32", "sort.exe"), stand_in)
        child = subprocess.Popen([stand_in], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                 creationflags=subprocess.CREATE_NO_WINDOW)

        def stop():
            if child.poll() is None:
                child.stdin.close()
                child.wait(10)
        self.addCleanup(stop)
        setup = app.SetupWindow(Path("game"), None, Path("SCT_Setup.exe"))
        setup.prepared = mock.Mock(package="p" * 64, files={}, root=Path("temporary package"))
        ticks, events, real_poll, real_show = [], {}, setup.poll, user32.ShowWindow
        user32.SetWindowPos(setup.window.hwnd, None, -6000, -6000, 0, 0, 0x15)  # off screen, never activated

        def install(*args):
            events.setdefault("installs", []).append(time.monotonic())
            return {"backup": None}

        def shown():
            events["start"] = time.monotonic()
            setup.busy = False
            setup.window.set_busy(False)
            setup.review({"operation": None, "existing": False, "installed_version": None,
                          "summary": {"snapshot": {}, "existing": False, "version": "1.1.0"}})
            setup.install()
            events["title"] = caption(setup.window.children[0])

        def poll():
            now = time.monotonic()
            ticks.append(now)
            real_poll()
            if "closed" not in events and now - events["start"] > 1.2:
                events["early"] = list(events.get("installs", []))
                stop()
                events["closed"] = time.monotonic()
            done = setup.worker is None and "installs" in events and now - events["installs"][0] > 1.0
            if done or now - events["start"] > 20:
                events.setdefault("end", caption(setup.window.children[0]))
                setup.prepared = None
                setup.window.close()
        setup.window.on_tick = poll
        leftover = wt.MSG()  # Windows disposed of by earlier tests leave WM_QUIT on this thread.
        while user32.PeekMessageW(ctypes.byref(leftover), None, 0, 0, 1):
            pass
        with mock.patch.object(core, "install", install), mock.patch.object(core, "check_destination"), \
                mock.patch.object(user32, "ShowWindow", lambda handle, how: real_show(handle, 4)):
            setup.window.run(shown)
        self.assertEqual((events["title"], events["end"]), ("Waiting for Source Filmmaker to close", "Installation complete"))
        self.assertEqual((events["early"], len(events["installs"])), ([], 1))
        delay = events["installs"][0] - events["closed"]
        self.assertGreater(delay, app.POLL_SECONDS)  # two separate CLEAR results
        self.assertLess(delay, 5)
        self.assertLess(max(b - a for a, b in zip(ticks, ticks[1:])), 0.75)  # the window kept answering


if __name__ == "__main__":
    unittest.main()
