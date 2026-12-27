"""One responsive native Setup window and one finite worker at a time."""
import argparse
import ctypes
import json
import os
import queue
import sys
import threading
import time
from pathlib import Path

from . import core
from .window import Window

FRESH = ("Setup will install SFM Character Tools version {version}.\n\n"
         "If an Animation Groups file already exists, Setup will back it up before replacing it.")
UPDATE = ("Setup will {verb} SFM Character Tools version {version}.\n\n"
          "Your current Animation Groups file will be backed up before replacement.")
# Approved guidance (Installation Process Detection and Waiting Amendment, revision 2, section 5).
CLOSE_SFM = ("Save your work. Close Source Filmmaker and the SDK Launcher normally. "
             "Keep Setup open and leave both closed until Setup finishes.")
STEAM = "Steam may still show Running. Do not click Stop in Steam. It may close Setup too."
AUTOMATIC = "You can click {action} now. Setup will wait for both to close, then start the installation."
MANUAL = "Setup does not wait for this step. Click {action} after both are closed."
REMOVE = ("Setup will remove the Character Tools programs, scripts, toolbar button, and support files."
          "\n\nYour Animation Groups file and backups will remain.")
TOOLBAR = ("Optional CPM toolbar button\n"
           "Requires Autoinit Manager. Enable ChadChan3D_CPM_ASE_Button under "
           "Scripts → kiwifruit → Autoinit Manager, then restart SFM.")

# One armed wait: amendment section 4, engineering defaults.
POLL_SECONDS = 0.75      # between process checks
CLEAR_SAMPLES = 2        # consecutive CLEAR results needed after a blocker was seen
GUIDANCE_SECONDS = 10    # then explain that a closed program may still be finishing
WAIT_SECONDS = 300       # from entering the wait; never extended
NAMES = {core.EDITOR: "Source Filmmaker", core.LAUNCHER: "the SDK Launcher"}


def running(blockers):
    """Name only what was detected, once each: 'Source Filmmaker', 'the SDK Launcher' or both."""
    found = {name for name, pid in blockers}
    return " and ".join(NAMES[name] for name in (core.EDITOR, core.LAUNCHER) if name in found)


def sentence(text):
    return text[:1].upper() + text[1:]


class InstallRequest:
    """One explicitly requested installation, bound to what the user reviewed. Held in memory only.

    `deadline` is set when the first blocker is seen; until then a CLEAR result may proceed at once."""

    def __init__(self, setup):
        self.game, self.prepared, self.snapshot = setup.game, setup.prepared, setup.snapshot
        self.reviewed = self.content()
        self.deadline = self.guidance = None
        self.next_check = 0
        self.clear = 0
        self.shown = None

    def content(self):
        return (self.prepared.package, dict(self.prepared.files), dict(self.snapshot),
                dict(getattr(self.snapshot, "directories", {})))

    def current(self, setup):
        return (setup.game == self.game and setup.prepared is self.prepared and
                setup.snapshot is self.snapshot and self.content() == self.reviewed)


def timing(stage):
    """Opt-in local qualification markers containing no paths or environment."""
    target = os.environ.get("SCT_SETUP_TIMING_FILE")
    if target:
        try:
            with open(target, "a", encoding="utf-8") as out:
                out.write(json.dumps({"stage": stage, "time": time.time(),
                                      "monotonic": time.perf_counter()}) + "\n")
        except OSError:
            pass


def show_setup_file(path):
    """Select one exact file without Explorer command-line parsing; run on the worker."""
    path = Path(path).absolute()
    if not path.is_file():
        raise FileNotFoundError("The remaining Setup file was not found: " + str(path))
    ole = ctypes.WinDLL("ole32")
    shell = ctypes.WinDLL("shell32")
    ole.CoInitializeEx.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
    ole.CoInitializeEx.restype = ctypes.c_long
    ole.CoUninitialize.argtypes = []
    ole.CoUninitialize.restype = None
    ole.CoTaskMemFree.argtypes = [ctypes.c_void_p]
    ole.CoTaskMemFree.restype = None
    shell.SHParseDisplayName.argtypes = [ctypes.c_wchar_p, ctypes.c_void_p,
                                        ctypes.POINTER(ctypes.c_void_p), ctypes.c_ulong,
                                        ctypes.POINTER(ctypes.c_ulong)]
    shell.SHParseDisplayName.restype = ctypes.c_long
    shell.SHOpenFolderAndSelectItems.argtypes = [ctypes.c_void_p, ctypes.c_uint,
                                               ctypes.c_void_p, ctypes.c_ulong]
    shell.SHOpenFolderAndSelectItems.restype = ctypes.c_long

    def checked(hr, action):
        if hr < 0:
            raise OSError("%s failed (HRESULT 0x%08X)." % (action, hr & 0xFFFFFFFF))

    checked(ole.CoInitializeEx(None, 2), "Windows Shell initialization")
    item = ctypes.c_void_p()
    try:
        checked(shell.SHParseDisplayName(str(path), None, ctypes.byref(item), 0, None),
                "Windows Shell path resolution")
        if not item.value:
            raise OSError("Windows Shell did not return the Setup file identity.")
        checked(shell.SHOpenFolderAndSelectItems(item, 0, None, 0), "Windows file selection")
    finally:
        if item.value:
            ole.CoTaskMemFree(item)
        ole.CoUninitialize()


class SetupWindow:
    def __init__(self, game, package, helper):
        self.game, self.package, self.helper = game, package, helper
        self.prepared = None
        self.busy = False
        self.details = ""
        self.worker = None
        self.results = queue.Queue()
        self.completion = None
        self.failure_handler = None
        self.installed_version = None
        self.completed_action = None
        self.clock = time.monotonic
        self.request = None    # The only armed installation. Everything except its own wait clears it.
        self.attempt = None    # "installation" or "removal" while and after one was dispatched.
        self.snapshot = self.action = self.package_version = None
        self.window = Window("SFM Character Tools Setup")
        self.window.on_tick = self.poll
        self.window.on_close = self.close
        self.page("Preparing Setup", "Checking the installation package and your installed files. Please wait.", [])
        self.busy = True
        self.window.set_busy(True)

    def page(self, title, message, buttons, metadata="", destination=False, details="", request=None):
        self.request = request  # Showing any page other than the request's own wait disarms it.
        self.details = details
        if details:
            buttons = list(buttons)
            buttons.insert(max(0, len(buttons) - 1), ("Details", self.show_details))
        if destination:
            metadata += ("\n" if metadata else "") + "Installation folder: " + str(self.game / "usermod")
        self.window.page(title, metadata, message, buttons)

    def capture(self):
        if self.prepared is None:
            if not self.package or not self.package.is_file():
                raise core.Refusal("Restore the Workshop download to update or reinstall Character Tools.")
            self.prepared = core.prepare(self.package, self.helper)
        return self.prepared

    def start(self, title, work, completion, message=None, on_error=None, attempt=None):
        if self.worker is not None or self.busy:
            return
        self.request = None
        self.attempt = attempt
        self.busy = True
        if title is not None:
            self.page(title, message or "Please wait. Keep Source Filmmaker and the SDK Launcher closed "
                      "until Setup finishes.", [])
        self.window.set_busy(True)
        self.completion = completion
        self.failure_handler = on_error

        def run():
            try:
                value = work()
            except Exception as exc:
                value = self.failure(exc)
            self.results.put(value)

        self.worker = threading.Thread(target=run, name="Setup operation", daemon=False)
        try:
            self.worker.start()
        except Exception:
            self.worker = None
            self.completion = self.failure_handler = None
            self.busy = False
            self.window.set_busy(False)
            raise

    def poll(self):
        if self.worker is None:
            if self.request is not None:
                self.check_request()
            return
        if self.worker.is_alive():
            return
        self.worker.join()
        value = self.results.get_nowait()
        done = self.completion
        failed = self.failure_handler or self.error
        self.worker = self.completion = self.failure_handler = None
        self.busy = False
        self.window.set_busy(False)
        if isinstance(value, dict) and "failure" in value:
            failed(value)
        else:
            done(value)

    def failure(self, exc):
        # Error diagnosis also runs on the worker, never on the window thread.
        try:
            operation = core._operation(self.game)
            unreadable = False
        except Exception as record_error:
            operation, unreadable = None, True
            detail = str(exc) + "\n\nOperation record: " + str(record_error)
        else:
            detail = str(exc)
        backup = getattr(exc, "saved_backup", None) or (operation or {}).get("backup")
        return {"failure": exc, "operation": operation, "record_unreadable": unreadable,
                "detail": detail, "backup": backup,
                "backup_status": core.backup_status(self.game, backup) if backup else None}

    def inspect(self):
        core._legacy_record_clear(self.game)
        operation = core._operation(self.game)
        if operation:
            core._resume_states(self.game, operation)
            available, detail = False, ""
            if operation["kind"] == "install":
                try:
                    p = self.capture()
                    available = p.package == operation["package"] and p.files == operation["files"]
                except Exception as exc:
                    detail = str(exc)
                if not available:
                    detail += "\nRequired package SHA-256: " + operation["package"]
            backup = operation.get("backup")
            return {"operation": operation, "available": available, "detail": detail.strip(),
                    "backup_status": core.backup_status(self.game, backup) if backup else None}
        removal = core.removal_preview(self.game)
        record = core._current_record(self.game)
        existing = bool(record or any(h is not None for p, h in removal.items() if core._program_path(p)))
        state = {"operation": None, "existing": existing,
                 "installed_version": record["version"] if record else None}
        if not self.package or not self.package.is_file():
            state["package_missing"] = True
            return state
        try:
            prepared = self.capture()
        except Exception as exc:
            state["package_error"] = str(exc)
            return state
        try:
            state["summary"] = core.preview(self.game, prepared)
        except Exception as exc:
            state["preview_error"] = str(exc)
        return state

    def refresh(self):
        self.start("Preparing Setup", self.inspect, self.review,
                   "Checking the installation package and your installed files. Please wait.")

    def review(self, state):
        timing("preparation_complete")
        op = state.get("operation")
        if op:
            install = op["kind"] == "install"
            buttons = []
            if not install or state["available"]:
                buttons.append(("Finish Installation" if install else "Finish Uninstall",
                                self.retry if install else self.finish_remove))
            buttons.append(("Close", self.close))
            message = "%s\n\n%s\n\nThen choose %s to complete the interrupted %s." % (
                CLOSE_SFM, STEAM, "Finish Installation" if install else "Finish Uninstall",
                "installation" if install else "removal")
            if install and not state["available"]:
                message = "Restore the exact Workshop package used for this unfinished installation, then reopen Setup."
            if state.get("backup_status") not in (None, "available"):
                message = self.backup_unavailable(op["backup"], state["backup_status"], True)
            self.page("Installation incomplete" if install else "Removal incomplete", message,
                      buttons, destination=True, details=state["detail"])
            return
        installed = state["installed_version"]
        self.installed_version = installed
        metadata = "Installed version: " + installed if installed else ""
        buttons = [("Uninstall", self.confirm_remove)] if state["existing"] else []
        buttons.append(("Close", self.close))
        if state.get("package_missing"):
            message = ("Character Tools is installed." if installed else "Character Tools files were found." if state["existing"]
                       else "No Character Tools installation was found.")
            message += " The Workshop package is unavailable, so updating or reinstalling is unavailable."
            if state["existing"]:
                message += "\n\nYou can still uninstall Character Tools."
            message += "\n\nTo install, update or reinstall, restore the Workshop download and open Install or Update from SFM."
            self.page("Manage SFM Character Tools" if state["existing"] else "Workshop package unavailable",
                      message, buttons, metadata=metadata)
            return
        problem = state.get("package_error") or state.get("preview_error")
        if problem:
            self.page("Installation package could not be verified" if state.get("package_error") else "Setup needs attention",
                      "Restore the Workshop package before installing." if state.get("package_error") else problem,
                      buttons, metadata=metadata, details=problem if state.get("package_error") else "")
            return
        summary = state["summary"]
        self.snapshot = summary["snapshot"]
        self.action = action = "Update / Reinstall" if summary["existing"] else "Install"
        self.package_version = summary["version"]
        buttons.insert(0, (action, self.install))
        metadata += ("\n" if metadata else "") + "Package version: " + summary["version"]
        description = UPDATE if summary["existing"] else FRESH
        self.page("Update or reinstall SFM Character Tools" if summary["existing"] else "Install SFM Character Tools",
                  description.format(version=summary["version"],
                                     verb="reinstall" if installed == summary["version"] else "install") +
                  "\n\n" + CLOSE_SFM + "\n\n" + AUTOMATIC.format(action=action) + "\n\n" + STEAM,
                  buttons, metadata=metadata, destination=True)

    def error(self, failure):
        exc, op = failure["failure"], failure["operation"]
        buttons = [("Back to Setup", self.refresh), ("Close", self.close)]
        detail = failure["detail"]
        backup, status = failure.get("backup"), failure.get("backup_status")
        if failure["record_unreadable"]:
            title = "Setup cannot determine whether installation is complete"
            message = "The operation record could not be read. Keep SFM closed and preserve the installation records. Open Details for the error."
            buttons = [("Close", self.close)]
        elif isinstance(exc, core.RecoveryConflict):
            title, message = "Recovery blocked", str(exc)
            buttons = [("Close", self.close)]
            detail = ""
        elif isinstance(exc, core.ProcessRefusal):
            # Every refusal here comes from a check inside the protected operation. It is final:
            # Setup never repeats a dispatched operation on its own.
            if exc.status == "RUNNING":
                names = running(exc.blockers)
                title = "Close %s to continue" % names
                message = "Setup stopped because %s %s running." % (names, "are" if " and " in names else "is")
                detail = ""
            else:
                title = "Could not check Source Filmmaker"
                message = ("Setup couldn't confirm that Source Filmmaker and the SDK Launcher are closed because "
                           "the Windows process check failed.\n\n"
                           "Setup stopped to avoid changing files while either might be open.")
                detail = exc.detail + ("\n\n" + detail if detail != exc.detail else "")
            if op:
                removal = op["kind"] == "uninstall"
                message += (" No files were %s in this attempt.\n\nThe interrupted %s still needs to be completed." %
                            (("removed", "removal") if removal else ("replaced", "installation")))
            else:
                message += " Nothing was changed."
            message += "\n\n%s\n\n%s\n\nThen click Back to Setup to try again." % (CLOSE_SFM, STEAM)
        elif op:
            title = "Removal incomplete" if op["kind"] == "uninstall" else "Installation incomplete"
            message = ("Some files may already have been %s. Keep Source Filmmaker and the SDK Launcher closed." %
                       ("removed" if op["kind"] == "uninstall" else "replaced"))
            if not backup or status == "available":
                message += " Return to Setup to review and finish the recorded operation."
        elif self.attempt == "installation":
            title = "Installation did not start"
            message = ("No installed files were changed. Open Details for the error. "
                       "Return to Setup to review the installation before trying again.")
        else:
            title = "Setup could not complete this action"
            message = "Open Details for the error. Return to Setup to review the installation before trying again."
        if backup and status == "available":
            message += "\n\n" + self.backup_saved(backup)
            buttons.insert(0, ("Open Backup Folder", self.open_backups))
        elif backup:
            message += "\n\n" + self.backup_unavailable(backup, status, bool(op))
        self.page(title, message, buttons, details=detail)

    def show_details(self):
        if self.details:
            self.window.details(self.details)

    def backup_saved(self, backup):
        return "Your previous Animation Groups file was backed up to:\nusermod/%s/%s" % (core.BACKUP_REL, backup["name"])

    def backup_unavailable(self, backup, status, unfinished):
        """Never call a backup saved unless it was verified just now."""
        problem = {"missing": "is missing", "changed": "has changed since it was saved"}.get(
            status, "could not be checked")
        text = "The backup recorded for your previous Animation Groups file %s:\nusermod/%s/%s" % (
            problem, core.BACKUP_REL, backup["name"])
        if unfinished:
            text += ("\n\nThe installation is still unfinished, and Setup cannot finish it without the original backup. "
                     "Do not delete anything. Restore the original backup file to that location if you have a copy, "
                     "or seek recovery assistance.")
        return text

    def open_backups(self):
        os.startfile(str(core._state_path(self.game, "backups")))

    def install(self):
        """One click is one request. It ends in one handoff or in an explicit stop, and is never re-armed.

        The wait runs entirely on the window's thread, so a cancellation, a close and the handoff
        cannot overlap. Until the handoff nothing is locked, backed up, recorded or written."""
        if self.busy or self.worker is not None or self.prepared is None:
            return
        self.request = InstallRequest(self)
        self.check_request()

    def check_request(self):
        request = self.request
        if request.deadline is not None and self.clock() >= request.deadline:
            self.expired(request)
            return
        if self.clock() < request.next_check:
            return
        report = core.process_status()
        if self.request is not request:
            return  # The request ended while Windows was answering; its result means nothing now.
        if request.deadline is not None and self.clock() >= request.deadline:
            self.expired(request)  # An answer that arrives too late is not used, whatever it says.
            return
        if report[0] == "CLEAR":
            request.clear += 1
            if request.deadline is None or request.clear >= CLEAR_SAMPLES:
                self.dispatch(request)
                return
        elif report[0] == "RUNNING":
            request.clear = 0
            if request.deadline is None:
                request.deadline = self.clock() + WAIT_SECONDS
                request.guidance = self.clock() + GUIDANCE_SECONDS
            self.waiting(request, report)
        else:
            self.unconfirmed(report)
            return
        request.next_check = self.clock() + POLL_SECONDS

    def dispatch(self, request):
        self.request = None  # Used up before anything else happens.
        changed = "" if request.current(self) else "The request no longer matches what was reviewed."
        if not changed:
            try:
                core.check_destination(request.game, request.snapshot)
            except Exception as exc:
                changed = str(exc)
        if changed:
            self.page("Review the installation again",
                      "The installation Setup was asked to perform has changed. It did not start and nothing was changed.",
                      [("Back to Setup", self.refresh), ("Close", self.close)], details=changed)
            return
        if request.deadline is not None and self.clock() >= request.deadline:
            self.expired(request)
            return
        try:
            # The operation itself repeats the process, source, consent and destination checks.
            self.start("Installing SFM Character Tools…",
                       lambda: core.install(request.game, request.prepared, request.snapshot),
                       self.success, attempt="installation")
        except Exception as exc:
            self.error(self.failure(exc))

    def requested(self):
        return "Requested: %s, version %s" % (self.action, self.package_version)

    def waiting(self, request, report):
        late = self.clock() >= request.guidance
        shown = (report.blockers, late)
        if shown == request.shown:
            return  # Rebuild the page only when it has something new to say.
        request.shown = shown
        names = running(report.blockers)
        both = " and " in names
        message = "%s %s still running. Installation has not started, and nothing has been changed.\n\n" % (
            sentence(names), "are" if both else "is")
        message += "Save your work. Close %s normally. Installation will then continue automatically.\n\n" % names
        if late:
            message += ("If you've already closed %s, %s may need more time to finish closing.\n\n" %
                        (("them", "they") if both else ("it", "it")))
        message += ("Keep Setup open and leave Source Filmmaker and the SDK Launcher closed until Setup finishes. " + STEAM)
        self.page("Waiting for %s to close" % names, message, [("Cancel", self.cancel)],
                  metadata=self.requested(), destination=True, details="Detected: " + report[1], request=request)

    def cancel(self):
        self.page("Installation cancelled", "The installation did not start. Nothing was changed.",
                  [("Back to Setup", self.refresh), ("Close", self.close)])

    def expired(self, request):
        names = running(request.shown[0])
        self.page("Setup stopped waiting",
                  "Setup waited five minutes for %s to close. The installation did not start. "
                  "Nothing was changed.\n\n%s\n\n%s\n\nWhen you are ready, click Back to Setup and choose %s again." %
                  (names, CLOSE_SFM, STEAM, self.action),
                  [("Back to Setup", self.refresh), ("Close", self.close)])

    def unconfirmed(self, report):
        message = ("Windows couldn't confirm whether Source Filmmaker and the SDK Launcher are closed. "
                   "The installation did not start. Nothing was changed.\n\n")
        if report.blockers:
            message += "The incomplete check did show that %s %s running.\n\n" % (
                running(report.blockers), "are" if " and " in running(report.blockers) else "is")
        self.page("Could not check Source Filmmaker",
                  message + CLOSE_SFM + "\n\n" + STEAM + "\n\nClick Try Again to request the installation again.",
                  [("Try Again", self.install), ("Back to Setup", self.refresh), ("Close", self.close)],
                  metadata=self.requested(), destination=True, details=report[1])

    def retry(self):
        self.start("Finishing the interrupted installation…",
                   lambda: core.recover(self.game, self.capture()), self.success, attempt="installation")

    def success(self, result):
        self.completed_action = "installation"
        buttons = []
        message = "Close Setup before starting Source Filmmaker again. Then choose Scripts → SFM Character Tools.\n\n"
        if result["backup"]:
            message += self.backup_saved(result["backup"]) + "\n\n"
            buttons.append(("Open Backup Folder", self.open_backups))
        buttons.append(("Close", self.close))
        self.page("Installation complete", message + TOOLBAR, buttons)

    def confirm_remove(self):
        self.start("Preparing removal", lambda: core.removal_preview(self.game), self.removal_consent)

    def removal_consent(self, snapshot):
        self.remove_snapshot = snapshot
        metadata = "Installed version: " + self.installed_version if self.installed_version else ""
        self.page("Uninstall SFM Character Tools?", REMOVE + "\n\n" + CLOSE_SFM + "\n\n" +
                  MANUAL.format(action="Uninstall") + "\n\n" + STEAM,
                  [("Uninstall", self.finish_remove), ("Back", self.refresh)],
                  metadata=metadata, destination=True)

    def finish_remove(self):
        self.start("Removing SFM Character Tools…",
                   lambda: core.uninstall(self.game, getattr(self, "remove_snapshot", None)), self.removed,
                   attempt="removal")

    def removed(self, result):
        self.completed_action = "removal"
        message = "Your Animation Groups file and backups remain."
        buttons = []
        if result["remaining_helper"]:
            message += ("\n\nSetup cannot remove its own running file. To remove it, choose Show Setup File, "
                        "close Setup, then delete SCT_Setup.exe.")
            buttons.append(("Show Setup File", self.reveal_setup))
        message += "\n\nUnsubscribe from the Workshop item to remove its installer menu entry."
        details = []
        if result["authority_remaining"]:
            details.append("Files retained in the sidecar folder:\n" + "\n".join(result["authority_remaining"]))
        buttons.append(("Close", self.close))
        self.page("Character Tools removed", message, buttons, details="\n\n".join(details))

    def reveal_setup(self):
        path = core._target(self.game, core.HELPER)
        def failed(failure):
            self.page("Could not show the Setup file",
                      "File Explorer could not select the remaining Setup file. "
                      "Its location is shown below. Close Setup before deleting it.\n\n" + str(path),
                      [("Show Setup File", self.reveal_setup), ("Close", self.close)],
                      details=failure["detail"])
        self.start(None, lambda: show_setup_file(path), lambda _: None, on_error=failed)

    def close(self):
        if self.busy:
            return
        self.request = None
        if self.prepared is not None:
            def cleanup():
                self.prepared.close()
                self.prepared = None
            self.start(None, cleanup, lambda _: self.window.close(), on_error=self.cleanup_failed)
        else:
            self.window.close()

    def cleanup_failed(self, failure):
        detail = failure["detail"] + "\n\nTemporary package folder: " + str(self.prepared.root)
        # A failed temporary cleanup must not prevent exit or be retried by run's finally.
        self.prepared = None
        message = "Setup could not remove its temporary package files. You can close Setup; temporary files may remain."
        if self.completed_action:
            message += "\n\nThe completed %s is unaffected." % self.completed_action
        self.page("Could not remove temporary Setup files", message, [("Close", self.window.close)], details=detail)

    def shown(self):
        timing("first_visible_window")
        self.busy = False
        self.refresh()

    def run(self):
        try:
            self.window.run(self.shown)
        finally:
            if self.worker is not None:
                self.worker.join()
            if self.prepared is not None:
                self.prepared.close()


class _SetupParser(argparse.ArgumentParser):
    def _print_message(self, message, file=None):
        output = file or sys.stderr or sys.stdout
        if message and output is not None:
            output.write(message)


def main(argv=None):
    timing("helper_main")
    parser = _SetupParser()
    parser.add_argument("--game", required=True)
    parser.add_argument("--manage", action="store_true")
    args = parser.parse_args(argv)
    try:
        game = core._validate_game(args.game)
    except Exception as exc:
        window = Window("SFM Character Tools Setup")
        window.page("Setup needs attention", "", "Setup could not use this SFM location.\n\n" + str(exc),
                    [("Close", window.close)])
        window.run()
        return 1
    executable = Path(sys.executable)
    candidates = [executable.parent / core.release.ARCHIVE,
                  game / "workshop" / "scripts" / "sfm" / "mainmenu" /
                  "SFM Character Tools" / "_workshop_installer" / core.release.ARCHIVE]
    package = next((p for p in candidates if p.is_file()), None)
    SetupWindow(game, package, executable).run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
