"""The Setup wait in front of the real protected installer. Every destination is a disposable directory;
the detector is scripted, everything else (window, consent, locks, backup, records, recovery) is real."""
import hashlib
import unittest
from pathlib import Path
from unittest import mock

import test_disposable
from test_waiting import BOTH, CLEAR, EDITOR, LAUNCHER, UNKNOWN, Detector
from test_window import caption, labels, message
from workshop_installer import app, core
from workshop_installer.window import user32

STATE = Path(core.STATE_REL)


class WaitingInstallTests(test_disposable.DisposableCase):
    def setUp(self):
        super().setUp()
        self.now = 1000.0
        self.user = {rel: self.write(rel, data) for rel, data in (
            ("cfg/config.cfg", b"bind x y"), ("scripts/sfm/mainmenu/Other Addon/tool.py", b"unrelated add-on"),
            ("scripts/ChadChan3D_CPM/artist_notes.txt", b"keep"),
            ("cfg/sfm_character_tools_backups/earlier.txt", b"updater backup"))}
        self.write(core.MASTER, b"artist custom TXT\n")
        self.ui = app.SetupWindow(self.game, Path(__file__), Path("SCT_Setup.exe"))
        self.addCleanup(self.ui.window.dispose)
        self.addCleanup(lambda: setattr(self.ui, "prepared", None))
        self.ui.clock = lambda: self.now
        self.ui.prepared = self.prepared
        self.detect(CLEAR)
        self.ui.shown()
        self.finish()

    def detect(self, *reports):
        self.detector = Detector(*reports)
        patcher = mock.patch.object(core, "process_status", self.detector)
        patcher.start()
        self.addCleanup(patcher.stop)

    def click(self, label):
        handle = next(h for h in self.ui.window.buttons if caption(h) == label)
        self.ui.window._message(self.ui.window.hwnd, 0x111, user32.GetDlgCtrlID(handle), 0)

    def tick(self):
        self.now += app.POLL_SECONDS
        self.ui.poll()

    def finish(self):
        self.ui.worker.join(120)
        self.ui.poll()

    def title(self):
        return caption(self.ui.window.children[0])

    def text(self):
        return message(self.ui.window)

    def files(self):
        return {p.relative_to(self.game).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in sorted(self.game.rglob("*")) if p.is_file()}

    def installed(self):
        """Everything except Setup's own state folder and the empty shared lock file."""
        return {p: h for p, h in self.files().items() if not p.startswith("usermod/" + core.STATE_REL + "/")
                and p != "usermod/cfg/sfm_character_tools_updater/installation.lock"}

    def everything(self):
        return sorted(p.relative_to(self.game).as_posix() for p in self.game.rglob("*")), self.files()

    def assert_user_files_kept(self):
        for rel, data in (("cfg/config.cfg", b"bind x y"), ("scripts/sfm/mainmenu/Other Addon/tool.py", b"unrelated add-on"),
                          ("scripts/ChadChan3D_CPM/artist_notes.txt", b"keep"),
                          ("cfg/sfm_character_tools_backups/earlier.txt", b"updater backup")):
            self.assertEqual(self.target(rel).read_bytes(), data)

    def wait_then_dispatch(self, *late):
        """Install is clicked with SFM open; two CLEAR results follow; `late` answers the backend's own gates."""
        self.detect(EDITOR, CLEAR, CLEAR, *late)
        self.click("Install")
        self.assertIn("Waiting for", self.title())
        self.tick()
        self.tick()
        self.finish()

    def test_waiting_writes_nothing_and_closure_installs_exactly_once(self):
        before = self.everything()
        self.detect(BOTH, EDITOR, CLEAR, LAUNCHER, CLEAR)
        with mock.patch.object(core, "install", wraps=core.install) as install:
            self.click("Install")
            for _ in range(4):
                self.tick()
                self.assertEqual(self.everything(), before)  # no lock, backup, record, folder or file
            install.assert_not_called()
            self.tick()
            self.finish()
            for _ in range(5):
                self.tick()
            install.assert_called_once()
        self.assertEqual(self.title(), "Installation complete")
        for rel, wanted in self.prepared.files.items():
            self.assertEqual(core.digest_file(self.target(rel)), wanted, rel)
        self.assertEqual([p.read_bytes() for p in self.backups()], [b"artist custom TXT\n"])
        self.assertIn(self.backups()[0].name, self.text())
        self.assertIsNone(core._operation(self.game))
        self.assertIn(self.prepared.files[core.HELPER].encode("ascii"), self.target(core.MANAGER).read_bytes())
        self.assert_user_files_kept()

    def test_cancelled_expired_and_unconfirmed_waits_leave_no_trace(self):
        before = self.everything()
        for name in ("cancel", "expire", "unknown", "close"):
            with self.subTest(end=name):
                self.detect(EDITOR, UNKNOWN if name == "unknown" else CLEAR)
                self.click("Install")
                if name == "expire":
                    self.now += app.WAIT_SECONDS
                if name == "close":
                    self.ui.prepared = None  # shared by the other tests; its cleanup is covered in test_waiting
                    self.ui.window._message(self.ui.window.hwnd, 0x10, 0, 0)
                elif name == "cancel":
                    self.tick()
                    self.click("Cancel")
                else:
                    self.tick()
                self.detector.reports = [CLEAR]
                for _ in range(5):
                    self.tick()
                self.assertIsNone(self.ui.worker)
                self.assertEqual(self.everything(), before)
                if name != "close":
                    self.click("Back to Setup")
                    self.finish()

    def test_changes_during_the_wait_are_refused_before_any_backup(self):
        source = self.prepared.root / "data" / Path(*core.MASTER.split("/"))
        original = source.read_bytes()
        self.addCleanup(source.write_bytes, original)
        for name, change, undo, reason in (
                ("active TXT", lambda: self.write(core.MASTER, b"edited while waiting\n"),
                 lambda: self.write(core.MASTER, b"artist custom TXT\n"), "since consent"),
                ("new program file", lambda: self.write(core.BUTTON, b"someone else's copy"),
                 lambda: self.target(core.BUTTON).unlink(), "since consent"),
                ("captured package", lambda: source.write_bytes(original + b"x"),
                 lambda: source.write_bytes(original), "captured installation package changed")):
            with self.subTest(changed=name):
                self.detect(EDITOR, CLEAR)
                self.click("Install")
                change()
                before = self.installed()
                self.tick()
                self.tick()
                self.finish()
                self.assertEqual(self.title(), "Installation did not start")
                self.assertIn("No installed files were changed.", self.text())
                self.assertIn(reason, self.ui.details)
                self.assertEqual((self.installed(), self.backups(), core._operation(self.game)), (before, [], None))
                undo()
                self.click("Back to Setup")
                self.finish()

    def test_process_returning_at_each_backend_gate(self):
        """Gates in core.install: before the lock, under the lock, and before the first replacement."""
        before = self.installed()
        for gate, late in ((1, EDITOR), (1, UNKNOWN), (2, LAUNCHER), (2, UNKNOWN)):
            with self.subTest(gate=gate, status=late[0]):
                self.wait_then_dispatch(*[CLEAR] * (gate - 1) + [late])
                self.assertIn("Nothing was changed.", self.text())
                self.assertEqual((self.installed(), self.backups(), core._operation(self.game)), (before, [], None))
                checks = self.detector.checks
                self.assertEqual(checks, 3 + gate)
                for _ in range(5):
                    self.tick()
                self.assertEqual(self.detector.checks, checks)
                self.detect(CLEAR)
                self.click("Back to Setup")
                self.finish()

    def test_late_refusal_after_backup_is_reported_and_recovered_only_by_hand(self):
        before = self.installed()
        self.wait_then_dispatch(CLEAR, CLEAR, BOTH)
        backup, record = self.backups()[0], core._operation(self.game)
        self.assertEqual((record["kind"], record["backup"]["name"]), ("install", backup.name))
        self.assertEqual(backup.read_bytes(), b"artist custom TXT\n")
        self.assertEqual(self.installed(), before)
        self.assertEqual(self.title(), "Close Source Filmmaker and the SDK Launcher to continue")
        self.assertIn("No files were replaced in this attempt.", self.text())
        self.assertIn("interrupted installation still needs to be completed", self.text())
        self.assertIn(backup.name, self.text())
        self.assertNotIn("Nothing was changed", self.text())
        self.detect(CLEAR)
        for _ in range(8):  # closing the programs resumes nothing
            self.tick()
        self.assertEqual((self.detector.checks, self.installed()), (0, before))
        self.click("Back to Setup")
        self.finish()
        self.assertEqual(self.title(), "Installation incomplete")
        self.assertIn("Finish Installation", labels(self.ui.window))
        self.detect(LAUNCHER)
        self.click("Finish Installation")
        self.finish()
        self.assertEqual(self.title(), "Close the SDK Launcher to continue")
        self.detect(CLEAR)
        for _ in range(8):
            self.tick()
        self.assertEqual((self.detector.checks, self.installed()), (0, before))
        self.click("Back to Setup")
        self.finish()
        self.click("Finish Installation")
        self.finish()
        self.assertEqual(self.title(), "Installation complete")
        for rel, wanted in self.prepared.files.items():
            self.assertEqual(core.digest_file(self.target(rel)), wanted, rel)
        self.assertEqual((self.backups(), backup.read_bytes()), ([backup], b"artist custom TXT\n"))
        self.assert_user_files_kept()
        with self.assertRaisesRegex(core.Refusal, "no unfinished installation"):
            core.recover(self.game, self.prepared)

    def test_change_after_the_backup_reports_the_saved_backup(self):
        real = core._backup_master

        def backup_then_change(game, expected):
            result = real(game, expected)
            self.write(core.BUTTON, b"appeared after the backup")
            return result
        with mock.patch.object(core, "_backup_master", backup_then_change):
            self.wait_then_dispatch(CLEAR)
        self.assertEqual(self.title(), "Installation did not start")
        self.assertIn(self.backups()[0].name, self.text())
        self.assertEqual(self.backups()[0].read_bytes(), b"artist custom TXT\n")
        self.assertIsNone(core._operation(self.game))
        self.assertEqual(self.target(core.MASTER).read_bytes(), b"artist custom TXT\n")
        self.assertFalse(self.target(core.HELPER).exists())

    def test_failed_backup_claims_no_backup(self):
        with mock.patch.object(core, "_backup_master", side_effect=OSError("backup disk full")):
            self.wait_then_dispatch(CLEAR)
        self.assertEqual(self.title(), "Installation did not start")
        self.assertNotIn("backed up", self.text())
        self.assertNotIn("Open Backup Folder", labels(self.ui.window))
        self.assertIn("backup disk full", self.ui.details)

    def test_recovery_needs_the_exact_helper_and_generated_manager(self):
        self.wait_then_dispatch(CLEAR, CLEAR, EDITOR)
        self.detect(CLEAR)
        before = self.installed()
        for rel in (core.HELPER, core.MANAGER):
            with self.subTest(different=rel):
                other = core.Prepared(self.prepared.root, dict(self.prepared.files, **{rel: "d" * 64}), self.prepared.sidecar)
                with self.assertRaisesRegex(core.Refusal, "exact package"):
                    core.recover(self.game, other)
                self.ui.prepared = other
                self.ui.refresh()
                self.finish()
                self.assertEqual(self.title(), "Installation incomplete")
                self.assertNotIn("Finish Installation", labels(self.ui.window))
                self.assertEqual(self.installed(), before)

    def test_uninstall_is_manual_and_blocked_by_the_launcher(self):
        self.install()
        self.ui.refresh()
        self.finish()
        before = self.installed()
        for gate in (1, 2, 3):
            with self.subTest(gate=gate):
                self.detect(CLEAR)
                self.click("Uninstall" if core._operation(self.game) is None else "Finish Uninstall")
                self.finish()
                self.detect(*[CLEAR] * (gate - 1) + [LAUNCHER])
                self.click("Uninstall")
                self.finish()
                self.assertEqual(self.title(), "Close the SDK Launcher to continue")
                self.assertEqual("No files were removed in this attempt." in self.text(), gate == 3)
                self.assertEqual("Nothing was changed." in self.text(), gate < 3)
                self.assertEqual(self.installed(), before)
                checks = self.detector.checks
                self.detector.reports = [CLEAR]
                for _ in range(8):
                    self.tick()
                self.assertEqual((self.detector.checks, self.installed()), (checks, before))
                self.click("Back to Setup")
                self.finish()
        self.assertEqual(self.title(), "Removal incomplete")
        self.detect(CLEAR)
        self.click("Finish Uninstall")
        self.finish()
        self.assertEqual(self.title(), "Character Tools removed")
        self.assertFalse(self.target(core.BUTTON).exists())
        self.assertTrue(self.target(core.MASTER).exists())
        self.assertEqual([p.read_bytes() for p in self.backups()], [b"artist custom TXT\n"])
        self.assert_user_files_kept()


if __name__ == "__main__":
    unittest.main()
