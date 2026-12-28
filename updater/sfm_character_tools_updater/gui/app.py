# -*- coding: utf-8 -*-
"""SFM Control Group Updater -- the Tkinter GUI of the SFM Character Tools updater (L-4, with the
owner-approved usability refinement and final polish of 2026-10-18).

The updater builds and installs Character Tools data that corresponds to SFM's animation-group TXT;
it never edits the contents of a TXT. Three equally prominent primary actions -- Get Published
Version, Update Using SFM's TXT, Choose Another TXT File -- an SFM folder selector, one clear
confirmation where the installed TXT is replaced, a recovery mode and an About window. Every
operation runs the unchanged backend worker command in a bounded worker process
(supervisor.WorkerRun); the GUI never touches installed files itself and never reports success unless
the worker's result confirms the verified installed state.

Waiting (Installation Process Detection and Waiting Amendment, revision 2): once the user has
authorized an installation, one InstallRequest may wait, visibly and for at most five minutes, for
Source Filmmaker and the SDK Launcher to close. The window then only reads: the shared process
detector, and (on a background thread, with a size and time limit) the files the request is bound to.
It hands the request to the worker at most once, and the worker repeats every check itself.

Ownership: one worker at a time belongs to the window, from its start until its result has been used.
No callback and no Close may use, or start anything over, a result that belongs to another operation.

    python -m sfm_character_tools_updater.gui
"""
import hashlib
import json
import os
import re
import subprocess
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .. import VERSION, process_gate, supervisor, w32
from ..layout import Layout
from ..messages import MESSAGES
from ..official import MAX_MANIFEST_BYTES, MAX_SIDECAR_BYTES, MAX_SOURCE_BYTES, RELEASE_LOG

TITLE = "SFM Control Group Updater"
SFM_CFG = os.path.join("steamapps", "common", "SourceFilmmaker", "game", "usermod", "cfg")
MASTER = "sfm_defaultanimationgroups.txt"
BACKUP_DIR = "sfm_character_tools_backups"
# The amendment's guidance (section 5) with this program's name; always visible.
REMINDER = ("Save your work. Close Source Filmmaker and the SDK Launcher normally. Keep the Updater open and leave both "
            "closed until the Updater finishes. Steam may still show Running. Do not click Stop in Steam. It may close "
            "the Updater too.")
FOLDER_PICKER_TITLE = "Select your SourceFilmmaker folder"
STATUS_MATCH = "Installed animation-group TXT and Character Tools data match."
UPDATING = "Updating Character Tools data…"
ABOUT_TITLE = "About SFM Control Group Updater"
ABOUT = ("SFM uses an animation-group TXT file to organize flex and bone controls.\n\n"
         "ChadChan3D publishes an expanded version of this TXT for SFM Character Tools. If your models have flex or "
         "bone names missing from the published TXT, you can add them by editing your own copy.\n\n"
         "This updater builds matching Character Tools data from whichever animation-group TXT you choose.")

ACTIONS = (
    ("official", "Get Published Version", "Download the flex and bone organization maintained by ChadChan3D."),
    ("rebuild", "Update Using SFM's TXT",
     "Build Character Tools data from the animation-group TXT already in your SFM folder."),
    ("import", "Choose Another TXT File", "Select a different animation-group TXT to use in SFM."),
)
# One armed wait: amendment section 4, engineering defaults.
POLL_SECONDS = 0.75      # between process checks
CLEAR_SAMPLES = 2        # consecutive CLEAR results needed after a blocker was seen
GUIDANCE_SECONDS = 10    # then explain that a closed program may still be finishing
WAIT_SECONDS = 300       # from entering the wait; never extended
VALIDATE_SECONDS = 30    # for the final file check before the handoff
CHECKING_SECONDS = 0.3   # a longer file check gets its own page
BACKUP_SECONDS = 10      # for checking a backup before it is reported
MAX_RECORD_BYTES = 16 * 1024 * 1024  # the preparation record and the release record
NAMES = {process_gate.EDITOR: "Source Filmmaker", process_gate.LAUNCHER: "the SDK Launcher"}
COLORS = {"success": "#1b6e20", "info": "#1f4e8c", "warning": "#8a5a00", "error": "#a11818", "recovery": "#a11818"}
SUBTLE = "#666666"
WORKER_OUTCOMES = ("WORKER_MEMORY_LIMIT", "WORKER_FAILED", "WORKER_STOPPED")
# Install / recovery outcomes after which the installation must be re-examined for unfinished work.
UNSETTLED = WORKER_OUTCOMES + ("STOPPED", "CONFLICT", "ERROR", "ABANDONED", "ROLLED_BACK", "UNVERIFIED")
MESSAGE_KEYS = {v: k for k, v in MESSAGES.items()}

# User-facing (heading, text) for worker outcomes and message keys. Technical detail stays in the
# worker results kept by the window (App.diagnostics, Ctrl+Shift+D copies them for support).
TEXT = {
    "WORKER_MEMORY_LIMIT": ("The update was stopped", "It needed more memory than this program allows. Nothing was "
                                                      "installed."),
    "WORKER_FAILED": ("The update stopped unexpectedly", "Nothing was installed."),
    "WORKER_STOPPED": ("The update was stopped", "Nothing was installed."),
    "SOURCE_INVALID": ("This file can't be used", "Choose an SFM animation-group TXT that contains usable flex and "
                                                  "bone group definitions. Nothing was changed."),
    "SOURCE_UNREADABLE": ("This file couldn't be read", "Check that it still exists and isn't open in another "
                                                        "program. Nothing was changed."),
    "SOURCE_TOO_LARGE": ("This file can't be used", "It is too large to be an animation-group TXT. Nothing was "
                                                    "changed."),
    "SOURCE_CHANGED": ("The file you chose changed", "It changed after it was checked, so nothing was replaced. "
                                                     "Choose the file again."),
    "REBUILD_INVALID": ("SFM's TXT has errors", "Character Tools data can't be built from the animation-group TXT "
                                                "in SFM because it has errors. Nothing was changed. Fix the TXT, or "
                                                "choose another TXT file."),
    "DESTINATION_CHANGED": ("Your animation groups changed", "SFM's animation-group TXT changed after it was "
                                                             "checked, so nothing was replaced. Try again to review "
                                                             "the change."),
    "PREPARE_AGAIN": ("Your data changed", "Something changed after it was checked. Nothing was changed. Try "
                                          "again."),
    "BACKUP_FAILED": ("Nothing was replaced", "Your current animation-group TXT couldn't be saved to the Backups "
                                              "folder, so it was not replaced."),
    "MISSING": ("Animation-group TXT not found", "This SFM folder has no animation-group TXT, or it can't be read. "
                                                 "Nothing was changed."),
    "PATH_TOO_LONG": ("SFM folder path too long", "This SFM folder's path is too long for Character Tools to read. "
                                                  "Nothing was changed."),
    "FOLDER_CHANGED": ("Unexpected files found", "The data folder contains something unexpected, so nothing was "
                                                 "changed."),
    "RELEASE_RECORD_BUSY": ("Another window is busy", "Another updater window is using this SFM folder. Close it, "
                                                      "then try again."),
    "RELEASE_RECORD_CHANGED": ("Published version needs checking again", "The record of published versions in this SFM "
                               "folder changed after this version was checked. Nothing was changed. Choose Get "
                               "Published Version again."),
    "UNVERIFIED": ("The update couldn't be verified", "The update finished, but the result couldn't be verified. "
                                                      "Choose Update Using SFM's TXT before using Character Tools."),
    # Get Published Version
    "NONE_PUBLISHED": ("Nothing published yet", "ChadChan3D hasn't published a version yet. Nothing was changed."),
    "CHECK_FAILED": ("Couldn't check for a published version", "Check your internet connection and try again. "
                                                              "Nothing was changed."),
    "NEEDS_NEWER_UPDATER": ("This program needs an update", "A newer published version needs a newer version of "
                                                            "this program. Nothing was changed."),
    "OFFICIAL_INCOMPATIBLE": ("Published version not compatible", "The published version found isn't compatible "
                                                                  "with the Character Tools installed here. Nothing "
                                                                  "was changed."),
    "OFFICIAL_UNVERIFIED": ("Published version rejected", "A published version was found, but it couldn't be "
                                                          "verified as coming from ChadChan3D, so it wasn't used. "
                                                          "Nothing was changed."),
    "RELEASE_CONFLICT": ("Published version rejected", "The published versions found don't match each other or "
                                                       "versions seen before, so they weren't used. Nothing was "
                                                       "changed."),
    "DOWNLOAD_FAILED": ("Download failed", "Check your internet connection and try again. Nothing was changed."),
    "RELEASE_CHANGED": ("The published version changed", "It changed after it was checked. Nothing was changed. "
                                                         "Choose Get Published Version again."),
    "PACKAGE_UNTRUSTED": ("Published version rejected", "It couldn't be verified as coming from ChadChan3D, so it "
                                                        "wasn't used. Nothing was changed."),
    "PACKAGE_DAMAGED": ("Published version rejected", "The download was damaged or altered, so it wasn't used. "
                                                      "Nothing was changed. Try again."),
    "PACKAGE_INVALID": ("Published version rejected", "The download was incomplete, so it wasn't used. Nothing was "
                                                      "changed. Try again."),
    "PACKAGE_NEEDS_NEWER": ("This program needs an update", "This published version needs a newer version of this "
                                                            "program. Nothing was changed."),
    "PACKAGE_INCOMPATIBLE": ("Published version not compatible", "It isn't compatible with the Character Tools "
                                                                 "installed here. Nothing was changed."),
    "PACKAGE_OLDER": ("No newer published version", "This published version is older than one already used here. "
                                                    "Nothing was changed."),
    "PACKAGE_CONFLICT": ("Published version rejected", "It doesn't match a published version seen before, so it "
                                                       "wasn't used. Nothing was changed."),
}


# ---------------------------------------------------------------- SFM folders
def _steam_roots():
    roots = []
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
            roots.append(winreg.QueryValueEx(k, "SteamPath")[0])
    except OSError:
        pass
    pf = os.environ.get("ProgramFiles(x86)")
    if pf:
        roots.append(os.path.join(pf, "Steam"))
    return roots


def detect_installations():
    """Read-only: SFM `usermod\\cfg` folders in the Steam libraries listed by Steam."""
    libs = []
    for root in _steam_roots():
        libs.append(root)
        try:
            vdf = open(os.path.join(root, "steamapps", "libraryfolders.vdf"), encoding="utf-8", errors="replace").read()
            libs += [p.replace("\\\\", "\\") for p in re.findall(r'"path"\s+"([^"]+)"', vdf)]
        except OSError:
            pass
    found = []
    for lib in libs:
        cfg = os.path.normpath(os.path.join(lib, SFM_CFG))
        if os.path.isdir(cfg) and os.path.normcase(cfg) not in [os.path.normcase(f) for f in found]:
            found.append(cfg)
    return found


def normalize_choice(folder):
    """A chosen folder -> its usermod\\cfg folder, or None if it isn't part of an SFM installation."""
    folder = os.path.normpath(folder)
    for cand in (folder, os.path.join(folder, "cfg"), os.path.join(folder, "usermod", "cfg"),
                 os.path.join(folder, "game", "usermod", "cfg")):
        if os.path.basename(cand).lower() == "cfg" and os.path.isfile(os.path.join(cand, MASTER)):
            return cand
    return None


def sfm_folder(cfg):
    """The SFM folder a user recognizes (…\\SourceFilmmaker) for a `game\\usermod\\cfg` folder."""
    parts = os.path.normpath(cfg).split(os.sep)
    if len(parts) > 3 and [p.lower() for p in parts[-3:]] == ["game", "usermod", "cfg"]:
        return os.sep.join(parts[:-3])
    return os.path.normpath(cfg)


def center_over(win, parent):
    """Place `win` centered over `parent`."""
    win.update_idletasks()
    parent.update_idletasks()
    w, h = win.winfo_reqwidth(), win.winfo_reqheight()
    x = parent.winfo_rootx() + (parent.winfo_width() - w) // 2
    y = parent.winfo_rooty() + (parent.winfo_height() - h) // 2
    win.geometry("+%d+%d" % (max(x, 0), max(y, 0)))


# ---------------------------------------------------------------- the pending installation request
def running(blockers):
    """Name only what was detected, once each: 'Source Filmmaker', 'the SDK Launcher' or both."""
    found = {b[0] for b in blockers}
    return " and ".join(NAMES[n] for n in process_gate.BLOCKERS if n in found)


def sentence(text):
    return text[:1].upper() + text[1:]


def digest(path, limit, size=None, stopped=lambda: False):
    """SHA-256 of a file as it is now. "" if it is larger than `limit` or not `size` bytes long, without
    reading it; None if it cannot be read or the work was stopped."""
    h, total = hashlib.sha256(), 0
    try:
        with open(path, "rb") as f:
            have = os.fstat(f.fileno()).st_size
            if have > limit or (size is not None and have != size):
                return ""
            while True:
                if stopped():
                    return None
                block = f.read(1 << 20)
                if not block:
                    return h.hexdigest()
                total += len(block)
                if total > limit:
                    return ""
                h.update(block)
    except OSError:
        return None


class Background(object):
    """`work(stopped)` on its own thread, so that reading files never blocks the window. The window's
    thread polls `done`; `stop` tells the work that nobody will use its answer."""

    def __init__(self, work, failed):
        self.value = failed  # also the answer if the work itself fails
        self.done = threading.Event()
        self._stop = threading.Event()

        def run():
            try:
                self.value = work(self._stop.is_set)
            except Exception:
                pass
            self.done.set()
        threading.Thread(target=run, daemon=True).start()

    def stop(self):
        self._stop.set()


def evidence_changed(cfg, p, stopped):
    """None while the files that the preparation `p` rests on are still what was reviewed, else the
    message key. Read-only. The worker repeats these checks, and more, before it changes anything."""
    layout = Layout(cfg)
    for name, path in (("cfg", layout.cfg), ("auth", layout.auth)):
        now = (w32.path_identity(path, True) or {}).get("file_id")
        if now is None or now != p["destination"]["folders"][name]:
            return "PREPARE_AGAIN"
    if digest(layout.master, MAX_SOURCE_BYTES, stopped=stopped) != p["confirm_sha"]:
        return "DESTINATION_CHANGED" if p["kind"] == "replace" else "PREPARE_AGAIN"
    source, c = p["source"], p["candidate"]
    if p["workflow"] == "import" and \
            digest(source["path"], MAX_SOURCE_BYTES, source["bytes"], stopped) != source["sha256"]:
        return "SOURCE_CHANGED"
    staged = [("prepared.json", MAX_RECORD_BYTES, p["prepared_sha256"]), (c["sidecar"], MAX_SIDECAR_BYTES,
                                                                       c["sidecar_sha256"]),
              ("manifest.json", MAX_MANIFEST_BYTES, c["manifest_sha256"])]
    if p["workflow"] != "rebuild":
        staged.append(("master.txt", MAX_SOURCE_BYTES, source["sha256"]))
    folder = layout.prepdir(p["prepid"])
    if any(digest(os.path.join(folder, name), limit, stopped=stopped) != sha for name, limit, sha in staged):
        return "PREPARE_AGAIN"
    if p["workflow"] == "official" and digest(os.path.join(layout.upd, RELEASE_LOG), MAX_RECORD_BYTES,
                                              stopped=stopped) != p["official"]["release_record_sha256"]:
        return "RELEASE_RECORD_CHANGED"
    return None


def backup_status(backup, stopped):
    """What a recorded backup is now: available (its bytes verified) | missing | changed | unchecked."""
    path = os.path.join(backup["folder"], backup["name"])
    if not os.path.lexists(path):
        return "missing"
    found = digest(path, MAX_SOURCE_BYTES, stopped=stopped)
    return "unchecked" if found is None else "available" if found == backup["sha256"] else "changed"


def evidence(res):
    """The backend's own result: also when the supervisor reported the worker's end instead of it."""
    return (res.get("worker") or {}).get("worker_result") or res


class InstallRequest(object):
    """One explicitly authorized installation, bound to the preparation the user reviewed. Held in
    memory only and used at most once.

    `deadline` is set when the first blocker is seen; until then a CLEAR result may proceed at once."""

    def __init__(self, cfg, prepared, replace):
        self.cfg, self.prepared, self.replace = cfg, prepared, replace
        self.reviewed = json.dumps(prepared, sort_keys=True)
        self.deadline = self.guidance = self.shown = None
        self.clear = 0
        self.check = None  # the final file check, once started

    def altered(self, app):
        """Whether the window no longer holds exactly what the user authorized."""
        p = self.prepared
        return (app.cfg != self.cfg or app.prepared is not p or json.dumps(p, sort_keys=True) != self.reviewed
                or (p["consent_required"] and not self.replace))


# ---------------------------------------------------------------- the application
class App(object):
    """The view and its controller. Construction arguments other than `root` exist for the
    qualification harness; the shipping entry point (main) passes none of them."""

    def __init__(self, root, installations=None, worker_argv=None, memory_limit=None, env=None, pick_file=None,
                 pick_folder=None, confirm_close=None, open_folder=None, process_status=None, clock=None):
        self.root = root
        self.worker_argv = worker_argv
        self.memory_limit = memory_limit
        self.env = env
        self.pick_file = pick_file or (lambda: filedialog.askopenfilename(
            parent=root, title="Choose an animation-group TXT",
            filetypes=[("Animation-group TXT", "*.txt"), ("All files", "*.*")]))
        self.pick_folder = pick_folder or (lambda: filedialog.askdirectory(
            parent=root, title=FOLDER_PICKER_TITLE, mustexist=True,
            initialdir=sfm_folder(self.cfg) if self.cfg else None))
        self.confirm_close = confirm_close or (lambda text: messagebox.askyesno(TITLE, text, parent=root,
                                                                                icon="warning"))
        self.open_folder = open_folder or (lambda path: subprocess.Popen(["explorer", "/select," + path]))
        self.process_status = process_status or process_gate.process_status
        self.clock = clock or time.monotonic
        self.request = None        # the one armed InstallRequest; every other page or operation ends it
        self.timer = None          # its next process check
        self.run = None            # the active WorkerRun, until its result has been used
        self.owner = None          # (label, phase, then) of that run
        self.report = None         # (Background, show): a result page waiting for its backup to be checked
        self.phase = None          # what the active worker does: status | check | prepare | install | recover |
                                   # recheck (status after an install or recovery) | discard
        self.prepared = None       # the result of the last successful preparation
        self.recovery_needed = False
        self.screen = None         # home | busy | checking | confirm | wait | stopped | result | recovery
        self.history = []          # every worker result of this session (App.diagnostics)
        self.closed = False
        self.cfg = None
        self.folders = {}          # displayed SFM folder -> its usermod\cfg folder
        self.about = None
        self.status = ("", "")     # the installed-data status: ("ok" | "alert" | "", text)
        self._build()
        self.set_installations(installations if installations is not None else [])

    # ------------------------------------------------------------ layout
    def _build(self):
        r = self.root
        r.title(TITLE)
        r.minsize(760, 620)  # the tallest page, with its buttons, fits
        r.protocol("WM_DELETE_WINDOW", self.on_close)
        r.bind("<Control-Shift-D>", lambda e: self.copy_diagnostics())
        style = ttk.Style(r)
        style.configure("Primary.TButton", font=("Segoe UI", 11, "bold"), padding=(10, 8))
        style.configure("Title.TLabel", font=("Segoe UI", 16, "bold"))
        style.configure("Heading.TLabel", font=("Segoe UI", 12, "bold"))
        outer = ttk.Frame(r, padding=16)
        outer.pack(fill="both", expand=True)
        ttk.Label(outer, text=TITLE, style="Title.TLabel").pack(anchor="w")

        row = ttk.Frame(outer)
        row.pack(fill="x", pady=(12, 0))
        ttk.Label(row, text="SFM folder:").pack(side="left")
        self.inst_var = tk.StringVar(master=r)
        self.inst_box = ttk.Combobox(row, textvariable=self.inst_var, state="readonly")
        self.inst_box.pack(side="left", fill="x", expand=True, padx=8)
        self.inst_box.bind("<<ComboboxSelected>>",
                           lambda e: self.select_installation(self.folders.get(self.inst_var.get())))
        self.folder_btn = ttk.Button(row, text="Change Folder", command=self.on_choose_folder)
        self.folder_btn.pack(side="left")
        # Prominent only for a genuine mismatch, error or required recovery; empty otherwise.
        self.alert_label = ttk.Label(outer, text="", wraplength=720, justify="left")
        self.alert_label.pack(anchor="w", pady=(6, 0))

        grid = ttk.Frame(outer)
        grid.pack(fill="x", pady=(10, 0))
        self.buttons = {}
        for col, (key, label, text) in enumerate(ACTIONS):
            grid.columnconfigure(col, weight=1, uniform="actions")
            b = ttk.Button(grid, text=label, style="Primary.TButton",
                           command={"official": self.on_official, "rebuild": self.on_rebuild,
                                    "import": self.on_import}[key])
            b.grid(row=0, column=col, sticky="ew", padx=6)
            ttk.Label(grid, text=text, wraplength=220, justify="left").grid(row=1, column=col, sticky="nw",
                                                                              padx=8, pady=(6, 0))
            self.buttons[key] = b
        ttk.Label(outer, text=REMINDER, wraplength=700, justify="left").pack(anchor="w", padx=8, pady=(12, 0))

        self.panel = ttk.Frame(outer, padding=(0, 12, 0, 0))
        self.panel.pack(fill="both", expand=True)

        bottom = ttk.Frame(outer)
        bottom.pack(fill="x", side="bottom", pady=(10, 0))
        ttk.Button(bottom, text="About", command=self.show_about).pack(side="left")
        ttk.Button(bottom, text="Close", command=self.on_close).pack(side="right")
        self.state_label = ttk.Label(bottom, text="", foreground=SUBTLE, font=("Segoe UI", 9))
        self.state_label.pack(side="left", padx=(12, 0))

    # ------------------------------------------------------------ installed-data status
    def set_status(self, kind, text, color=None):
        """kind "ok": subtle text at the bottom; "alert": prominent text under the folder; "" clears."""
        self.status = (kind, text)
        self._show_status()
        if kind == "alert":
            self.alert_label.configure(foreground=color or COLORS["warning"])

    def _show_status(self, hidden=False):
        kind, text = self.status
        self.state_label.configure(text="" if hidden or kind != "ok" else text)
        self.alert_label.configure(text=text if kind == "alert" else "")

    # ------------------------------------------------------------ About and diagnostics
    def diagnostics(self):
        """Technical detail for developer troubleshooting (Ctrl+Shift+D copies it); never shown."""
        return json.dumps({"program": TITLE, "version": VERSION, "cfg": self.cfg, "screen": self.screen,
                           "results": self.history}, indent=1, sort_keys=True, default=str)

    def copy_diagnostics(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(self.diagnostics())

    def show_about(self):
        if self.about is not None:
            self.about.lift()
            return
        w = self.about = tk.Toplevel(self.root)
        w.title(ABOUT_TITLE)
        w.resizable(False, False)
        w.transient(self.root)
        w.protocol("WM_DELETE_WINDOW", self.close_about)
        f = ttk.Frame(w, padding=16)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text=ABOUT_TITLE, style="Heading.TLabel").pack(anchor="w")
        ttk.Label(f, text=ABOUT, wraplength=460, justify="left").pack(anchor="w", pady=(8, 12))
        for label, value in (("Version:", VERSION), ("Author:", "ChadChan3D")):
            line = ttk.Frame(f)
            line.pack(anchor="w")
            ttk.Label(line, text=label, font=("Segoe UI", 9, "bold")).pack(side="left")
            ttk.Label(line, text=value).pack(side="left", padx=(4, 0))
        ttk.Button(f, text="Close", command=self.close_about).pack(side="right", pady=(12, 0))
        center_over(w, self.root)

    def close_about(self):
        if self.about is not None:
            self.about.destroy()
            self.about = None

    def _record(self, label, res):
        res = dict(res)
        res.pop("trace", None)
        self.history.append({"step": label, "result": res})

    # ------------------------------------------------------------ screens
    def _clear_panel(self):
        for w in self.panel.winfo_children():
            w.destroy()
        self.panel_text = ""
        self.panel_heading = ""
        self.panel_buttons = {}

    def _enable_actions(self, on):
        st = "normal" if on and self.cfg else "disabled"
        for b in self.buttons.values():
            b.configure(state=st)
        # A pending confirmation or request belongs to one SFM folder: it must be cancelled before another
        # folder can be chosen.
        pending = self.screen in ("confirm", "wait", "stopped")
        busy = pending or self.screen in ("busy", "checking")
        self.inst_box.configure(state="disabled" if busy else "readonly")
        self.folder_btn.configure(state="disabled" if busy else "normal")
        self._show_status(hidden=busy)

    def _disarm(self):
        """End the armed request, if any: its timer is cancelled and its callbacks mean nothing."""
        if self.request is not None and self.request.check is not None:
            self.request.check.stop()
        self.request = None
        if self.timer is not None:
            self.root.after_cancel(self.timer)
            self.timer = None

    def _message(self, kind, heading, text, request=None):
        if request is None or request is not self.request:
            self._disarm()  # Only the request's own waiting page keeps it armed.
        self._clear_panel()
        self.panel_kind = kind
        self.panel_heading = heading
        self.panel_text = text
        if heading:
            ttk.Label(self.panel, text=heading, style="Heading.TLabel", foreground=COLORS[kind]).pack(anchor="w")
        if text:
            ttk.Label(self.panel, text=text, wraplength=720, justify="left").pack(anchor="w", pady=(4, 10))

    def _button(self, key, text, command, primary=False):
        if "row" not in self.panel_buttons:
            self.panel_buttons["row"] = ttk.Frame(self.panel)
            self.panel_buttons["row"].pack(anchor="w")
        b = ttk.Button(self.panel_buttons["row"], text=text, command=command,
                       style="Primary.TButton" if primary else "TButton")
        b.pack(side="left", padx=(0, 8))
        self.panel_buttons[key] = b
        return b

    def show_home(self):
        self.screen = "home"
        self._message("info", "", "")
        self.panel_kind = "home"
        self._enable_actions(True)

    def show_busy(self, text):
        # One stable message per operation: a following step with the same text keeps the same
        # progress bar instead of rebuilding it.
        if not (self.screen == "busy" and getattr(self, "panel_heading", None) == text):
            self._message("info", text, "")
            self.panel_kind = "busy"
            bar = ttk.Progressbar(self.panel, mode="indeterminate", length=420)
            bar.pack(anchor="w", pady=10)
            bar.start(12)
            self.busy_bar = bar
        self.screen = "busy"
        self._enable_actions(False)

    def show_result(self, kind, heading, text, buttons=()):
        self.screen = "result"
        self._message(kind, heading, text)
        for key, label, command in buttons:
            self._button(key, label, command, primary=key != "cancel")
        self._enable_actions(True)

    def show_recovery(self, text):
        self.screen = "recovery"
        self.recovery_needed = True
        self._message("recovery", "Recovery needed", text)
        self._button("recover", "Recover", self.on_recover, primary=True)
        self._enable_actions(False)

    # ------------------------------------------------------------ SFM folders
    def set_installations(self, paths):
        self.folders = {sfm_folder(p): p for p in paths}
        self.inst_box.configure(values=list(self.folders))
        if paths:
            self.inst_var.set(sfm_folder(paths[0]))
            self.select_installation(paths[0])
        else:
            self.set_status("alert", "No SFM folder was found. Choose Change Folder and select your SourceFilmmaker "
                                     "folder.")
            self.show_home()

    def on_choose_folder(self):
        folder = self.pick_folder()
        if not folder:
            return
        cfg = normalize_choice(folder)
        if not cfg:
            self.show_result("warning", "This isn't an SFM folder", "Choose the SourceFilmmaker folder that contains "
                                                                    "game\\usermod\\cfg.")
            return
        self.folders[sfm_folder(cfg)] = cfg
        self.inst_box.configure(values=list(self.folders))
        self.inst_var.set(sfm_folder(cfg))
        self.select_installation(cfg)

    def select_installation(self, cfg):
        if not cfg:
            return
        self.cfg = cfg
        self.prepared = None
        self.recovery_needed = False
        self._start("status", ["status"], None, self._after_status)

    def _after_status(self, res, note=None):
        if res.get("outcome") != "STATUS":
            self.set_status("alert", "This SFM folder couldn't be checked.", COLORS["error"])
            self.show_result("error", *self._text(res))
            return
        if res.get("recovery_needed"):
            self.set_status("alert", "The last update was interrupted.", COLORS["error"])
            lead = note + ("\n\n" if "\n" in note else " ") if isinstance(note, str) else ""
            self.show_recovery(lead + "The last update was interrupted. Close Source Filmmaker and the SDK Launcher, "
                                      "then choose Recover. Recovery starts only when you choose it. Other actions are "
                                      "unavailable until then.")
            return
        self._show_correspondence(res)
        if note:
            self.show_result(*(note(res) if callable(note) else note))
        else:
            self.show_home()

    def _show_correspondence(self, res):
        self.recovery_needed = False
        if (res.get("correspondence") or {}).get("ok"):
            self.set_status("ok", STATUS_MATCH)
        else:
            self.set_status("alert", "Character Tools data doesn't match the animation-group TXT in SFM. Choose "
                                     "Update Using SFM's TXT to fix this.")

    # ------------------------------------------------------------ worker
    def _start(self, phase, args, busy_text, then):
        if self.run is not None or self.closed:
            return  # A worker still owns the window. Its result is never overwritten.
        self._disarm()
        self.phase = phase
        if busy_text is None:
            # A quick read-only check: a short line of text, not a flashing progress bar.
            self.screen = "checking"
            self.status = ("ok", "Checking animation-group data…")
            self._enable_actions(False)
            self.state_label.configure(text=self.status[1])
        else:
            self.show_busy(busy_text)
        try:
            self.run = supervisor.WorkerRun(args + ["--installation", self.cfg], worker_argv=self.worker_argv,
                                            memory_limit=self.memory_limit, env=self.env).start()
        except Exception as e:
            self.run = None
            res = {"outcome": "WORKER_FAILED", "replacement": "not_started",
                   "details": {"start_error": "%s: %s" % (type(e).__name__, e)}}
            self._record(args[0], res)
            self._finish_worker(phase, res, then)
            return
        self.owner = (args[0], phase, then)
        self.root.after(100, self._poll, self.run)

    def _poll(self, run):
        if self.closed or self.run is not run:
            return  # This run's result has been used already.
        if not run.done.is_set():
            self.root.after(100, self._poll, run)
            return
        self._consume()

    def _consume(self):
        """Use the finished worker's result, once, for the operation that started it."""
        run, (label, phase, then) = self.run, self.owner
        self.run = self.owner = None
        self._record(label, run.result)
        self._finish_worker(phase, run.result, then)

    def _finish_worker(self, phase, res, then):
        self.phase = None
        if res["outcome"] in WORKER_OUTCOMES and phase == "recover":
            # The worker ended without a verified result while it may have been changing files:
            # never report success; look at the installation again.
            self._recheck(res, phase)
            return
        then(res)

    @staticmethod
    def _describe(res, phase):
        """(heading, text) for an operation that did not end in a verified result, saying about the files
        only what its evidence shows."""
        o, facts = res["outcome"], evidence(res)
        name = "Recovery" if phase == "recover" else "The update"
        if o == "UNVERIFIED":
            return TEXT[o]
        if o in WORKER_OUTCOMES:
            heading = TEXT[o][0].replace("The update", name)
            text = ("It needed more memory than this program allows, so it stopped before it could report a result."
                    if o == "WORKER_MEMORY_LIMIT" else "It stopped before it could report a result.")
        else:
            heading, text = name + " was not completed", ""
        if phase == "recover":
            return heading, text or (res.get("message") if o != "ERROR" else "") or "It ended with an unexpected error."
        state = facts.get("replacement")
        if state == "restored":
            effect = MESSAGES["RESTORED"]
        elif state == "complete":
            effect = "The files were replaced, but the update ended before the result was checked."
        elif state == "uncertain":
            effect = "It stopped while files were being replaced. " + (
                "Your animation-group TXT or Character Tools data may already have changed." if facts.get("kind") ==
                "replace" else "Character Tools data may already have changed. Your animation-group TXT was not replaced.")
        elif state == "not_started":
            key = App._key(res)
            if not text and key in TEXT:
                return TEXT[key]
            effect = ("It stopped before it replaced anything." if text or o in ("ERROR", "STOPPED") else
                      facts.get("message") or MESSAGES["NOTHING"])
        else:
            effect = "It isn't known whether files were changed."
        return heading, (text + " " + effect).strip()

    def _recheck(self, res, phase="install"):
        """After an operation that may have left something behind: look at the installation again before
        saying what happened and before offering any action."""
        facts = evidence(res)
        heading, text = self._describe(res, phase)
        unknown = phase == "install" and "replacement" not in facts and (self.prepared or {}).get("kind") == "replace"

        def note():
            return ("\n\nIf a backup of your animation-group TXT was saved first, it is in the Backups folder. This "
                    "wasn't confirmed.\n" + self._backup_folder()) if unknown else self._backup_note(facts)

        def show(st):
            if st.get("outcome") != "STATUS":
                self.prepared = None
                self.set_status("alert", "This SFM folder couldn't be checked.", COLORS["error"])
                self.show_result("error", heading, text + "\n\nThis SFM folder couldn't be checked afterwards, so its "
                                                          "current state isn't known." + note())
            elif st.get("recovery_needed"):
                self.prepared = None
                self._after_status(st, note=heading + ". " + text + note().replace("\n\n", " "))
            elif (res.get("details") or {}).get("gate") and phase == "install" and self.prepared:
                self._show_correspondence(st)
                self._show_refused(res)
            else:
                self.prepared = None
                self._show_correspondence(st)
                state = "" if res["outcome"] == "UNVERIFIED" else "\n\nNo unfinished update was found."
                if state and (st.get("correspondence") or {}).get("ok"):
                    state += " " + STATUS_MATCH
                self.show_result("error", heading, text + state + note())
        self._start("recheck", ["status"], None, lambda st: self._with_backup(facts, lambda: show(st)))

    # ------------------------------------------------------------ the user's backup
    def _with_backup(self, facts, show):
        """Call `show` once the backup named in a result, if any, has been checked as it is now."""
        backup = facts.get("user_backup")
        if not backup:
            show()
            return
        backup["status"] = "unchecked"
        job = Background(lambda stopped: backup_status(backup, stopped), "unchecked")
        limit = self.clock() + BACKUP_SECONDS

        def finish():
            self.report = None
            job.stop()
            if job.done.is_set():
                backup["status"] = job.value
            show()

        def poll():
            if self.closed or self.report != (job, finish):
                return
            if job.done.is_set() or self.clock() >= limit:
                finish()
            else:
                self.root.after(25, poll)
        self.report = (job, finish)
        poll()

    @staticmethod
    def _backup_note(facts):
        """What is known about the user's backup ("" if none was made): only a backup verified just now is
        called saved, and the installed TXT is called unreplaced only when that is known. The user may have
        edited the TXT since, so the backup is described by when it was made, never as the current TXT."""
        backup = facts.get("user_backup")
        if not backup:
            return ""
        kept = backup.get("previous_txt_replaced") is False and facts.get("replacement") == "not_started"
        whose = "animation-group TXT from before this update" if kept else "previous animation-group TXT"
        text = {"missing": "The backup of your %s is no longer in the Backups folder." % whose,
                "changed": "The backup of your %s was changed after it was saved. Don't rely on it." % whose,
                "available": "A backup of your %s %s in the Backups folder." % (
                    whose, "was already" if backup["reused"] else "was saved")}.get(
                        backup.get("status"),
                        "The backup of your %s couldn't be checked. Check it before you rely on it." % whose)
        if kept:
            if backup.get("status") == "available" and not backup["reused"]:
                text = "A backup of your animation-group TXT was saved in the Backups folder before this update."
            text += " The Updater did not replace your TXT."
        return "\n\n%s\n%s" % (text, os.path.join(backup["folder"], backup["name"]))

    @staticmethod
    def _key(res):
        o = res.get("outcome")
        if o in WORKER_OUTCOMES or o in TEXT:
            return o
        return MESSAGE_KEYS.get(res.get("message"))

    def _text(self, res):
        key = self._key(res)
        if key in TEXT:
            return TEXT[key]
        return "Not completed", res.get("message") or MESSAGES["ERROR"]

    # ------------------------------------------------------------ Get Published Version
    def on_official(self):
        self._start("check", ["check-official"], "Checking for a published version…", self._after_check)

    def _after_check(self, res):
        o = res.get("outcome")
        note = (" A newer published version needs a newer version of this program."
                if res.get("newer_needs_newer_updater") else "")
        if o == "AVAILABLE":
            offer = res["offer"]
            self.screen = "confirm"
            self._message("info", "Published version available",
                          "A published animation-group TXT and matching Character Tools data are available to "
                          "install. If your current animation-group TXT is replaced, it is saved in the Backups folder "
                          "first." + note)
            self._button("download", "Download and Install", lambda: self._start(
                "prepare", ["download-official", "--release-tag", offer["release_tag"], "--descriptor-sha",
                            offer["descriptor_sha256"]], "Downloading the published version…",
                self._after_prepare), primary=True)
            self._button("cancel", "Cancel", self.show_home)
            self._enable_actions(False)
        elif o == "INSTALLED_CURRENT":
            v = res["installed_release"]["data_version"]
            self.show_result("info", "Published version already installed",
                             "Published animation-group version %s is already installed. Nothing was changed.%s"
                             % (v, note))
        elif o == "OLDER_ONLY":
            self.show_result("info", "No newer published version",
                             "The published version found (%s) is older than one already used here, so it wasn't "
                             "offered. Nothing was changed." % res["older_release"]["data_version"])
        else:
            heading, text = self._text(res)
            self.show_result("info" if o == "NONE_PUBLISHED" else "warning", heading, text + note)

    # ------------------------------------------------------------ Update Using SFM's TXT
    def on_rebuild(self):
        self._start("prepare", ["prepare-rebuild"], UPDATING, self._after_prepare)

    # ------------------------------------------------------------ Choose Another TXT File
    def on_import(self):
        path = self.pick_file()
        if not path:
            return
        self.chosen = os.path.abspath(path)
        self._start("prepare", ["prepare-import", "--source", self.chosen], "Checking the file you chose…",
                    self._after_prepare)

    # ------------------------------------------------------------ preparation -> installation
    def _after_prepare(self, res):
        if res.get("outcome") != "PREPARED":
            self.prepared = None
            self.show_result("warning", *self._text(res))
            return
        self.prepared = res
        if res.get("consent_required"):
            self.show_replace_confirmation()
        else:
            self.on_install()

    def _backup_folder(self):
        return os.path.join(self.cfg, BACKUP_DIR)

    def show_replace_confirmation(self):
        p = self.prepared
        self.screen = "confirm"
        if p["workflow"] == "official":
            # Proposed wording (not owner-approved verbatim): a published version replacing a TXT that
            # doesn't match any published version.
            lead = ("This will replace SFM's animation-group TXT with published version %s and build matching "
                    "Character Tools data." % p["official"]["data_version"])
        else:
            lead = ("This will replace SFM's animation-group TXT with your chosen file and build matching Character "
                    "Tools data.")
        text = "%s\n\nYour current animation-group TXT will be saved in the Backups folder.\n%s" % (
            lead, self._backup_folder())
        self._message("info", "Replace your animation groups?", text)
        self._button("replace", "Replace Groups", lambda: self.on_install(replace=True), primary=True)
        self._button("cancel", "Cancel", self.cancel_prepared)
        self._enable_actions(False)

    def on_install(self, replace=False):
        """The user's authorization of one installation. It ends in one handoff to the worker or in an
        explicit stop, and never arms itself again.

        The request lives on the window's thread, so a cancellation, a close and the handoff cannot
        overlap. Until the handoff nothing is locked, backed up, recorded or installed."""
        p = self.prepared
        if not p or self.run is not None or self.request is not None or (p.get("consent_required") and not replace):
            return
        self.request = InstallRequest(self.cfg, p, replace)
        self._check_request(self.request)

    def _check_request(self, request):
        if self.closed or self.request is not request:
            return  # A callback of a request that has ended.
        self.timer = None
        if self._expired(request):
            return
        found = self.process_status()
        if self.request is not request or self._expired(request):
            return  # An answer that arrives too late is not used, whatever it says.
        if found[0] == "CLEAR":
            request.clear += 1
            if request.deadline is None or request.clear >= CLEAR_SAMPLES:
                self._dispatch(request)
                return
        elif found[0] == "RUNNING":
            request.clear = 0
            if request.deadline is None:
                request.deadline = self.clock() + WAIT_SECONDS
                request.guidance = self.clock() + GUIDANCE_SECONDS
            self.show_waiting(request, found)
        else:
            self._record("process-check", {"outcome": found[0], "details": {"why": found[1]}})
            self.show_unconfirmed(found.blockers, "The update did not start. Nothing was changed.")
            return
        self.timer = self.root.after(int(POLL_SECONDS * 1000), self._check_request, request)

    def _dispatch(self, request):
        """Before the single handoff, check the reviewed evidence again: in memory here, the files on a
        background thread. Cancel, Close and expiry stay effective meanwhile."""
        if request.altered(self):
            self._changed("PREPARE_AGAIN")
            return
        reviewed = json.loads(request.reviewed)
        request.check = Background(lambda stopped: evidence_changed(request.cfg, reviewed, stopped), "PREPARE_AGAIN")
        now = self.clock()
        self._poll_check(request, now + CHECKING_SECONDS, now + VALIDATE_SECONDS)

    def _poll_check(self, request, page, limit):
        if self.closed or self.request is not request:
            return  # The request has ended: a late answer means nothing.
        self.timer = None
        if self._expired(request):
            return
        if self.clock() >= limit:  # Before any answer is used: one that is only read now is too late as well.
            self.show_stopped("Couldn't check the files", "Checking the files for this update took too long. The "
                              "update did not start. Nothing was changed.\n\nCheck that the files can be opened.")
            return
        if not request.check.done.is_set():
            if page is not None and self.clock() >= page:
                page = None
                self.show_checking(request)
            self.timer = self.root.after(25, self._poll_check, request, page, limit)
            return
        changed = "PREPARE_AGAIN" if request.altered(self) else request.check.value
        self._disarm()  # Used up before anything else happens.
        if changed:
            self._changed(changed)
            return
        p = request.prepared
        args = ["install", "--prepared", p["prepid"], "--prepared-sha", p["prepared_sha256"], "--confirm-sha",
                p["confirm_sha"]]
        if p["consent_required"]:
            args.append("--accept-replacement")
        self._start("install", args, UPDATING, self._after_install)

    def _changed(self, key):
        self._disarm()
        self._discard(lambda left: self.show_result("warning", TEXT[key][0], TEXT[key][1] + left))

    def show_checking(self, request):
        self.screen = "wait"
        self._message("info", "Checking the files for this update", "The update has not started, and nothing has been "
                      "changed.\n\n" + self._requested(), request=request)
        self._button("cancel", "Cancel", self.cancel_prepared)
        self._enable_actions(False)

    def _requested(self):
        p = self.prepared
        label = {k: name for k, name, text in ACTIONS}[p["workflow"]]
        if p["workflow"] == "official":
            label += " (%s)" % p["official"]["data_version"]
        elif p["workflow"] == "import":
            label += " (%s)" % os.path.basename(p["source"]["path"])
        return "Requested: %s\nSFM folder: %s" % (label, sfm_folder(self.cfg))

    def show_waiting(self, request, found):
        late = self.clock() >= request.guidance
        shown = (running(found.blockers), late)
        if shown == request.shown:
            return  # Rebuild the page only when it has something new to say.
        request.shown = shown
        names = shown[0]
        both = " and " in names
        text = ("%s %s still running. The update has not started, and nothing has been changed.\n\n"
                "Save your work. Close %s normally. The update will then continue automatically." %
                (sentence(names), "are" if both else "is", names))
        if late:
            text += ("\n\nIf you've already closed %s, %s may need more time to finish closing." %
                     (("them", "they") if both else ("it", "it")))
        self.screen = "wait"
        self._message("warning", "Waiting for %s to close" % names, text + "\n\n" + self._requested(), request=request)
        self._button("cancel", "Cancel", self.cancel_prepared)
        self._enable_actions(False)

    def _expired(self, request):
        if request.deadline is None or self.clock() < request.deadline:
            return False
        self.show_stopped("The update stopped waiting",
                          "It waited five minutes for %s to close. The update did not start. Nothing was changed.\n\n"
                          "Save your work and close %s normally." % (request.shown[0], request.shown[0]))
        return True

    def show_unconfirmed(self, blockers, effect):
        """Windows gave no usable answer. That is never presented as an open program."""
        text = "Windows couldn't confirm whether Source Filmmaker and the SDK Launcher are closed. " + effect
        if blockers:
            names = running(blockers)
            text += "\n\nThe incomplete check did show that %s %s running." % (
                names, "are" if " and " in names else "is")
        self.show_stopped("Couldn't check Source Filmmaker", text + "\n\nSave your work and close both normally.",
                          details=True)

    def show_stopped(self, heading, text, details=False):
        """The request has ended. Only a new, explicit choice requests the installation again."""
        replace = bool(self.prepared.get("consent_required"))
        label = "Replace Groups" if replace else "Try Again"
        text += (" Then choose Replace Groups to replace SFM's animation-group TXT. Your current TXT is saved in the "
                 "Backups folder first." if replace else " Then choose Try Again to request the update again.")
        self.screen = "stopped"
        self._message("warning", heading, text + "\n\n" + self._requested())
        self._button("retry", label, lambda: self.on_install(replace=replace), primary=True)
        if details:
            self._button("details", "Copy Details", self.copy_diagnostics)
        self._button("cancel", "Cancel", self.cancel_prepared)
        self._enable_actions(False)

    def _show_refused(self, res):
        """The worker's own process check refused. Nothing was replaced; a backup may already exist."""
        d = res["details"]
        effect = ("The update did not start. Nothing was changed." if res["outcome"] == "REFUSED" else
                  "The update stopped before it replaced anything.")
        backup = self._backup_note(evidence(res))
        if d.get("status") == "RUNNING":
            names = running(d["blockers"])
            self.show_stopped("The update was stopped", "%s %s running when the update checked again. %s%s\n\nSave your "
                              "work and close %s normally." % (sentence(names), "were" if " and " in names else "was",
                                                               effect, backup, names))
        else:
            self.show_unconfirmed(d.get("blockers") or (), effect + backup)

    def _discard(self, then):
        """Remove the prepared data, then call `then` with what to tell the user if some was left ("")."""
        p, self.prepared = self.prepared, None
        if not p:
            then("")
            return
        left = ("\n\nTemporary files prepared for this update couldn't be removed. SFM doesn't use them.\n%s" %
                Layout(self.cfg).prepdir(p["prepid"]))
        self._start("discard", ["discard-prepared", "--prepared", p["prepid"]], "Cancelling…",
                    lambda res: then("" if res.get("outcome") == "DISCARDED" else left))

    def cancel_prepared(self):
        self._disarm()
        self._discard(lambda left: self.show_result("info", "Nothing was changed", "The update was cancelled." + left))

    def _after_install(self, res):
        o, facts = res.get("outcome"), evidence(res)
        if o not in ("COMPLETE", "NOOP") and (o in UNSETTLED or facts.get("txid")):
            self._recheck(res)  # A transaction may exist, whatever the outcome is called.
        else:
            self._with_backup(facts, lambda: self._show_installed(res))

    def _show_installed(self, res):
        """The page for a verified result, or for a refusal before any transaction existed."""
        o = res.get("outcome")
        p = self.prepared or {}
        if o == "COMPLETE":
            self.prepared = None
            self.set_status("ok", STATUS_MATCH)
            wf = res.get("workflow")
            backup = res.get("user_backup") or {}
            replaced = backup.get("previous_txt_replaced") is True
            saved = replaced and backup.get("status") == "available"
            if wf == "rebuild":
                heading = "Character Tools data updated"
                text = "Character Tools data now matches the animation-group TXT in SFM."
            elif wf == "import":
                heading = "Animation groups updated"
                text = "Your chosen animation-group TXT and matching Character Tools data are installed."
            else:
                v = (p.get("official") or {}).get("data_version", "")
                heading = "Published version %s installed" % v
                text = ("Published animation-group version %s and matching Character Tools data are installed." % v)
            if saved:
                text += "\n\n%s\n%s" % (
                    "Your previous animation-group TXT was already saved in the Backups folder." if backup["reused"]
                    else "Your previous animation-group TXT was saved in the Backups folder.",
                    os.path.join(backup["folder"], backup["name"]))
            elif replaced:
                text += self._backup_note(res)
            else:
                text += " The TXT itself was not replaced, so it needed no backup."
            text += self._restart_note(res)
            buttons = [("open_backup", "Open Backup Folder",
                        lambda: self.open_folder(os.path.join(backup["folder"], backup["name"])))] if saved else []
            self.show_result("success", heading, text, buttons)
        elif o == "NOOP":
            self.prepared = None
            self.set_status("ok", STATUS_MATCH)
            self.show_result("success", "Your data already matches",
                             "Character Tools data already matches the animation-group TXT in SFM. Nothing was "
                             "changed." + self._restart_note(res))
        elif (res.get("details") or {}).get("gate"):
            self._show_refused(res)
        else:
            self.prepared = None
            self.show_result("warning", *self._text(res))

    @staticmethod
    def _restart_note(res):
        """The backend's final process check, in its words: detected and uncertain are different."""
        return "\n\n" + MESSAGES[res["restart_notice"]] if res.get("restart_required") else ""

    # ------------------------------------------------------------ recovery
    def on_recover(self):
        self._start("recover", ["recover"], "Recovering. Keep Source Filmmaker and the SDK Launcher closed until "
                                             "this finishes.", self._after_recover)

    def _after_recover(self, res):
        o = res.get("outcome")
        if o == "REFUSED" and (res.get("details") or {}).get("gate"):
            d = res["details"]
            if d.get("status") == "RUNNING":
                names = running(d["blockers"])
                text = "%s %s still running. Recovery did not start, and nothing was changed. Close %s normally" % (
                    sentence(names), "are" if " and " in names else "is", names)
            else:
                text = ("Windows couldn't confirm whether Source Filmmaker and the SDK Launcher are closed. Recovery did "
                        "not start, and nothing was changed. Close both normally")
            self.show_recovery(text + ", then choose Recover. Recovery starts only when you choose it.")
            return
        if o in ("OK", "NOTHING_TO_RECOVER"):
            note = (("success", "Recovered", "Your animation groups and Character Tools data were restored to a "
                                             "working state.") if res.get("installed_state") == "WORKING" else
                    ("warning", "Recovered", "Your previous files were restored. Choose Update Using SFM's TXT to "
                                             "update Character Tools data."))
            self._start("recheck", ["status"], None,
                        lambda st: self._after_status(st, note=note[1] + ". " + note[2]
                                                      if st.get("recovery_needed") else note))
        else:
            self._recheck(res, "recover")

    # ------------------------------------------------------------ closing
    def on_close(self):
        if self.report is not None:
            self.report[1]()  # Show the finished operation's result now; its backup may be unchecked.
            return
        run, phase = self.run, self.phase
        if run is not None and not run.done.is_set():
            text = ("An update is running. If you close now it is stopped, and you will need to choose Recover next "
                    "time. Close anyway?" if phase in ("install", "recover") else
                    "An operation is running. Closing stops it. Close anyway?")
            if not self.confirm_close(text) or self.closed:
                return
            # The question kept the window running: the operation may have finished, and its result may
            # even have been used, before it was answered.
            if self.run is not run:
                if phase not in ("install", "recover", "recheck"):
                    self.on_close()
                return
            if not run.done.is_set():
                run.request_stop()
                run.wait(30)
                own = (evidence(run.result) if run.result else {})
                if phase not in ("install", "recover") or own is run.result or not own:
                    self._close()
                    return
                run.result = own  # It had already reported a result when it was stopped.
        if self.run is not None:
            # Finished, but not used yet. What an update or a recovery did is shown before the window closes.
            if phase in ("install", "recover", "recheck", "discard"):
                self._consume()
                return
            res, self.run = run.result, None
            self._record(self.owner[0], res)
            self.owner = self.phase = None
            if res.get("outcome") == "PREPARED":
                self.prepared = res  # Prepared a moment ago: removed below.
        if self.prepared:
            # Nothing was handed over: end the request, remove what was prepared for it, then close.
            self._disarm()
            self._discard(lambda left: self.show_result("warning", "Nothing was changed", "The update was cancelled." +
                                                        left) if left else self._close())
            return
        self._close()

    def _close(self):
        if self.closed:
            return
        self._disarm()
        self.closed = True
        self.close_about()
        self.root.destroy()


def startup_installations(argv):
    """Detected SFM folders; `--sfm-folder PATH` (as an SFM menu entry passes its own folder, L-6)
    puts that folder first when it is an SFM installation. Nothing else is accepted."""
    found = detect_installations()
    if len(argv) == 2 and argv[0] == "--sfm-folder":
        cfg = normalize_choice(argv[1])
        if cfg:
            found = [cfg] + [f for f in found if os.path.normcase(f) != os.path.normcase(cfg)]
    return found


def main():
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    import sys
    root = tk.Tk()
    App(root, installations=startup_installations(sys.argv[1:]))
    root.mainloop()
