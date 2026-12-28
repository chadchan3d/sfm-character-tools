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
import ctypes
import hashlib
import json
import os
import re
import subprocess
import threading
import time
import tkinter as tk
from ctypes import wintypes as wt
from tkinter import filedialog, messagebox, ttk

from .. import VERSION, process_gate, supervisor, w32
from ..layout import Layout
from ..messages import MESSAGES
from ..official import MAX_MANIFEST_BYTES, MAX_SIDECAR_BYTES, MAX_SOURCE_BYTES, RELEASE_LOG
from . import admission

TITLE = "SFM Control Group Updater"
SFM_CFG = os.path.join("steamapps", "common", "SourceFilmmaker", "game", "usermod", "cfg")
MASTER = "sfm_defaultanimationgroups.txt"
BACKUP_DIR = "sfm_character_tools_backups"
BACKUP_NAME = "sfm_defaultanimationgroups_backup_"  # how the names of the Updater's own backups start
# The Owner's exact wording (2026-12-28); always visible. The warning's first sentence is bold.
REMINDER = "Save your work and close SFM and the SDK Launcher. Keep both closed until the update finishes."
STEAM_WARNING = ("Do not click Stop in Steam.", "It may close the Updater.")
FOLDER_PICKER_TITLE = "Select your SourceFilmmaker folder"
STATUS_MATCH = "Animation-group data matches SFM's TXT."
CHECKING = "Checking installation…"
UPDATING = "Updating Character Tools data…"
RECOVERING = "Recovering…"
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
NAMES = {process_gate.EDITOR: "SFM", process_gate.LAUNCHER: "the SDK Launcher"}
COLORS = {"success": "#1b6e20", "info": "#1f4e8c", "warning": "#8a5a00", "error": "#a11818", "recovery": "#a11818"}
SUBTLE = "#666666"
WORKER_OUTCOMES = ("WORKER_MEMORY_LIMIT", "WORKER_FAILED", "WORKER_STOPPED")
# Install / recovery outcomes after which the installation must be re-examined for unfinished work.
UNSETTLED = WORKER_OUTCOMES + ("STOPPED", "CONFLICT", "ERROR", "ABANDONED", "ROLLED_BACK", "UNVERIFIED")
# What recovery reports for an update that it has just settled (backend and recovery.py).
SETTLED = ("COMPLETE", "ROLLED_BACK", "ABANDONED")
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


def choice(folder):
    """The usermod\\cfg folder that a requested folder means, also when its TXT is missing: whether it may be used
    is decided by looking at it (App._after_status), never by taking another folder instead. None if there is none."""
    if not folder:
        return None
    folder = os.path.normpath(folder)
    found = [c for c in (folder, os.path.join(folder, "cfg"), os.path.join(folder, "usermod", "cfg"),
                         os.path.join(folder, "game", "usermod", "cfg"))
             if os.path.basename(c).lower() == "cfg" and os.path.isdir(c)]
    updated = [c for c in found if os.path.isdir(os.path.join(c, "sfm_character_tools_updater"))]
    return normalize_choice(folder) or (updated + found + [None])[0]


def sfm_folder(cfg):
    """The SFM folder a user recognizes (…\\SourceFilmmaker) for a `game\\usermod\\cfg` folder."""
    parts = os.path.normpath(cfg).split(os.sep)
    if len(parts) > 3 and [p.lower() for p in parts[-3:]] == ["game", "usermod", "cfg"]:
        return os.sep.join(parts[:-3])
    return os.path.normpath(cfg)


class _MonitorInfo(ctypes.Structure):
    _fields_ = [("size", wt.DWORD), ("monitor", wt.RECT), ("work", wt.RECT), ("flags", wt.DWORD)]


def work_area(win):
    """(left, top, right, bottom) of the part of the screen that a window can use: without the taskbar, on the
    monitor that `win` is on, in the same pixels as Tk."""
    try:
        user32 = ctypes.WinDLL("user32")
        user32.MonitorFromWindow.restype = wt.HANDLE
        user32.MonitorFromWindow.argtypes = [wt.HWND, wt.DWORD]
        user32.GetMonitorInfoW.argtypes = [wt.HANDLE, ctypes.POINTER(_MonitorInfo)]
        info = _MonitorInfo()
        info.size = ctypes.sizeof(info)
        if user32.GetMonitorInfoW(user32.MonitorFromWindow(win.winfo_id(), 2), ctypes.byref(info)):
            return info.work.left, info.work.top, info.work.right, info.work.bottom
    except Exception:
        pass
    return 0, 0, win.winfo_screenwidth(), win.winfo_screenheight()


def frame_size():
    """(width, height) that Windows adds around the contents of a resizable window."""
    metric = ctypes.WinDLL("user32").GetSystemMetrics
    return 2 * (metric(32) + metric(92)), metric(4) + 2 * (metric(33) + metric(92))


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
    """Name only what was detected, once each: 'SFM', 'the SDK Launcher' or both."""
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


def interrupted_update(cfg, txid, stopped):
    """Read-only facts about an update that recovery has just settled: {"kind": replace | rebuild, "backup": path},
    each only if known. The backup is a file in the Backups folder that is, now, exactly the TXT the update set out
    to replace."""
    layout = Layout(cfg)
    with open(os.path.join(layout.txdir(txid), "intent.json"), "rb") as f:
        intent = json.loads(f.read(MAX_RECORD_BYTES).decode("utf-8"))
    if intent["txid"] != txid or intent["kind"] not in ("replace", "rebuild"):
        return {}
    facts = {"kind": intent["kind"]}
    if intent["kind"] == "replace":
        folder, previous = os.path.join(layout.cfg, BACKUP_DIR), intent["old"]["master"]["sha256"]
        try:
            names = sorted(os.listdir(folder), reverse=True)
        except OSError:
            names = []
        for name in names:
            path = os.path.join(folder, name)
            if name.startswith(BACKUP_NAME) and os.path.isfile(path) and not os.path.islink(path) and \
                    digest(path, MAX_SOURCE_BYTES, stopped=stopped) == previous:
                facts["backup"] = path
                break
    return facts


def recovery_report(res, st, facts):
    """(kind, heading, text) for a recovery that finished: what the worker verified for the interrupted update, and
    how the installation was found afterwards (`st`). A usable installation alone never means that the update
    completed. `facts` comes from interrupted_update."""
    settled = [t["outcome"] for t in res.get("transactions") or () if t.get("outcome") in SETTLED]
    matches = res.get("installed_state") == "WORKING" and (st.get("correspondence") or {}).get("ok") is True
    path = facts.get("backup")
    saved = "\n\nA verified backup of your previous animation-group TXT is in the Backups folder.\n%s" % path
    if len(settled) > 1 and "COMPLETE" in settled:
        heading = "Recovery result uncertain"
        text = "More than one interrupted update was found, so it isn't known which of them is installed."
        matches_text = " " + STATUS_MATCH
        tail = ""
    elif "COMPLETE" in settled:
        heading = "Update completed"
        text = ""
        matches_text = {
            "replace": " Your new animation-group data is installed.",
            "rebuild": " Character Tools data now matches SFM's TXT. The TXT itself was not replaced."}.get(
                facts.get("kind"), " " + STATUS_MATCH)
        tail = "" if facts.get("kind") == "rebuild" else saved if path else (
            "\n\nA backup of your previous animation-group TXT couldn't be confirmed in the Backups folder.")
    elif settled:
        moved = "ROLLED_BACK" in settled
        heading = "Previous installation " + ("restored" if moved else "kept")
        text = "The update was not completed." if moved else "No files were replaced."
        matches_text = ""
        tail = "\n\nA verified backup of that TXT is also in the Backups folder.\n%s" % path if path else ""
    else:
        heading = "Nothing to recover"
        text = "No unfinished update was found. Recovery changed nothing."
        matches_text = " " + STATUS_MATCH
        tail = ""
    text += matches_text if matches else (" Character Tools data doesn't match the animation-group TXT in SFM. Choose "
                                          "Update Using SFM's TXT to fix this.")
    good = matches and not heading.endswith("uncertain")
    return ("success" if good and settled else "info" if good else "warning"), heading, (text + tail).strip()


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
    """The view and its controller. `installations` are the detected SFM folders and `requested` is the folder the
    program was started for. The other construction arguments exist for the qualification harness; the shipping entry
    point (main) passes none of them."""

    def __init__(self, root, installations=None, worker_argv=None, memory_limit=None, env=None, pick_file=None,
                 pick_folder=None, confirm_close=None, open_folder=None, process_status=None, clock=None,
                 requested=None):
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
        self.refused = False       # the selected folder has not been found usable (yet)
        self.binding = None        # exactly the interrupted update that Recover was offered for
        self.looking = None        # the running look at it (Background)
        self.unshown = None        # shows an operation's result that waits for that look
        self.screen = None         # home | busy | checking | confirm | wait | stopped | result | recovery
        self.history = []          # every worker result of this session (App.diagnostics)
        self.closed = False
        self.cfg = None
        self.folders = {}          # displayed SFM folder -> its usermod\cfg folder
        self.about = None
        self.panel_heading = ""
        self.scale = root.winfo_fpixels("1i") / 96.0  # 1.0 at 100% display scaling, 3.0 at 300%
        self.placed = None         # the window's size when it was last placed on the screen
        self.status = ("", "")     # the installed-data status: ("ok" | "alert" | "", text)
        self._build()
        self.set_installations(installations if installations is not None else [], requested)

    # ------------------------------------------------------------ layout
    def px(self, n):
        """A length designed at 100% display scaling (96 pixels per inch), in pixels of this display."""
        return int(round(n * self.scale))

    def _build(self):
        """The page scrolls when it doesn't fit; its buttons and the bottom row are outside the scrolling
        part, so that they are always within the window."""
        r = self.root
        px = self.px
        r.title(TITLE)
        r.protocol("WM_DELETE_WINDOW", self.on_close)
        r.bind("<Control-Shift-D>", lambda e: self.copy_diagnostics())
        style = ttk.Style(r)
        style.configure("Primary.TButton", font=("Segoe UI", 11, "bold"), padding=(px(10), px(8)))
        style.configure("Title.TLabel", font=("Segoe UI", 16, "bold"))
        style.configure("Heading.TLabel", font=("Segoe UI", 12, "bold"))
        self.outer = ttk.Frame(r, padding=px(16))
        self.outer.pack(fill="both", expand=True)
        self.outer.columnconfigure(0, weight=1)
        self.outer.rowconfigure(0, weight=1)     # the page: gives up height when there isn't enough
        self.outer.rowconfigure(2, weight=1000)  # the empty space under the buttons: takes the rest
        self.canvas = tk.Canvas(self.outer, highlightthickness=0, borderwidth=0, takefocus=0, height=1, width=1)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.scrollbar = ttk.Scrollbar(self.outer, orient="vertical", takefocus=0, command=self._scroll)
        self.canvas.configure(yscrollcommand=self.scrollbar.set, yscrollincrement=px(20))
        outer = self.body = ttk.Frame(self.canvas)
        self.body_item = self.canvas.create_window(0, 0, anchor="nw", window=outer)
        self.wraps = []            # (label, its widest line at 100%, the margin beside it, columns)
        self.follow = True         # keep the message in view until the user scrolls
        self.layout_job = None
        self.wanted = 0            # the height last requested for the page
        ttk.Label(outer, text=TITLE, style="Title.TLabel").pack(anchor="w")

        row = ttk.Frame(outer)
        row.pack(fill="x", pady=(px(12), 0))
        ttk.Label(row, text="SFM folder:").pack(side="left")
        self.inst_var = tk.StringVar(master=r)
        self.inst_box = ttk.Combobox(row, textvariable=self.inst_var, state="readonly")
        self.folder_btn = ttk.Button(row, text="Change Folder", command=self.on_choose_folder)
        self.folder_btn.pack(side="right")
        self.inst_box.pack(side="left", fill="x", expand=True, padx=px(8))
        self.inst_box.bind("<<ComboboxSelected>>",
                           lambda e: self.select_installation(self.folders.get(self.inst_var.get())))
        # Prominent only for a genuine mismatch, error or required recovery; empty otherwise.
        self.alert_label = self._wrapped(ttk.Label(outer, text="", justify="left"), 720)
        self.alert_label.pack(anchor="w", pady=(px(6), 0))

        self.grid = grid = ttk.Frame(outer)
        grid.pack(fill="x", pady=(px(10), 0))
        self.buttons = {}
        for col, (key, label, text) in enumerate(ACTIONS):
            grid.columnconfigure(col, weight=1, uniform="actions")
            b = ttk.Button(grid, text=label, style="Primary.TButton",
                           command={"official": self.on_official, "rebuild": self.on_rebuild,
                                    "import": self.on_import}[key])
            b.grid(row=0, column=col, sticky="ew", padx=px(6))
            self._wrapped(ttk.Label(grid, text=text, justify="left"), 220, 16, len(ACTIONS)).grid(
                row=1, column=col, sticky="nw", padx=px(8), pady=(px(6), 0))
            self.buttons[key] = b
        self._wrapped(ttk.Label(outer, text=REMINDER, justify="left"), 700, 16).pack(anchor="w", padx=px(8),
                                                                                     pady=(px(12), 0))
        warning = ttk.Frame(outer)
        warning.pack(anchor="w", padx=px(8), pady=(px(6), 0))
        ttk.Label(warning, text=STEAM_WARNING[0], font=("Segoe UI", 9, "bold")).pack(side="left")
        ttk.Label(warning, text=STEAM_WARNING[1]).pack(side="left", padx=(px(4), 0))

        self.panel = ttk.Frame(outer, padding=(0, px(12), 0, 0))
        self.panel.pack(fill="x")
        self.page_buttons = ttk.Frame(self.outer)

        bottom = ttk.Frame(self.outer)
        bottom.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(px(10), 0))
        ttk.Button(bottom, text="About", command=self.show_about).pack(side="left")
        ttk.Button(bottom, text="Close", command=self.on_close).pack(side="right")
        self.state_label = ttk.Label(bottom, text="", foreground=SUBTLE, font=("Segoe UI", 9))
        self.state_label.pack(side="left", padx=(px(12), 0))

        for w in (self.canvas, self.body, self.page_buttons):
            w.bind("<Configure>", self._layout_soon)
        r.bind("<MouseWheel>", self._on_wheel)
        r.bind("<Prior>", lambda e: self._scroll("scroll", -1, "pages"))
        r.bind("<Next>", lambda e: self._scroll("scroll", 1, "pages"))
        r.bind("<FocusIn>", self._on_focus)
        self._layout()

    def _wrapped(self, label, widest, margin=0, columns=1):
        """`label`, with lines that never get wider than the page."""
        self.wraps.append((label, widest, margin, columns))
        self._wrap(self.canvas.winfo_width(), self.wraps[-1:])
        return label

    def _wrap(self, width, labels):
        for label, widest, margin, columns in labels:
            fits = width // columns - self.px(margin) if width > 1 else self.px(widest)
            line = max(self.px(60), min(self.px(widest), fits))
            if str(label.cget("wraplength")) != str(line):
                label.configure(wraplength=line)

    def _layout_soon(self, event=None):
        if self.layout_job is None and not self.closed:
            self.layout_job = self.root.after_idle(self._layout)

    def _layout(self):
        """Fit the window to its page and to the screen. A page that is taller than the window scrolls."""
        self.layout_job = None
        if self.closed:
            return
        r, px, canvas = self.root, self.px, self.canvas
        left, top, right, bottom = work_area(r)
        frame_w, frame_h = frame_size()
        most_w, most_h = right - left - frame_w, bottom - top - frame_h
        r.minsize(min(px(760), most_w), min(px(620), most_h))
        others = self.outer.winfo_reqheight() - canvas.winfo_reqheight()
        content = self.body.winfo_reqheight()
        wanted = max(1, min(content, most_h - others))
        grew, self.wanted = wanted > self.wanted, wanted
        bar = self.scrollbar.winfo_reqwidth()
        canvas.configure(height=wanted, width=max(1, min(max(px(728) - bar, self.grid.winfo_reqwidth()),
                                                         most_w - 2 * px(16) - bar)))
        if not r.winfo_ismapped():
            self._wrap(min(px(728), most_w - 2 * px(16)), self.wraps)
            return
        width, height = canvas.winfo_width(), canvas.winfo_height()
        canvas.itemconfigure(self.body_item, width=width)
        canvas.configure(scrollregion=(0, 0, width, max(content, height)))
        self._wrap(width, self.wraps)
        # A page that the window is about to grow for doesn't need the scrollbar.
        if content > height and not (grew and r.winfo_height() < min(content + others, most_h)):
            self.scrollbar.grid(row=0, column=1, sticky="ns")
            if self.follow:
                canvas.yview_moveto(self.panel.winfo_y() / float(content) if self.panel_heading else 0)
        else:
            self.scrollbar.grid_remove()
            canvas.yview_moveto(0)
        if grew:
            self._layout_soon()  # once more, with the size that the window then has
        elif str(r.state()) == "normal":
            self._keep_on_screen(left, top, right - frame_w, bottom - frame_h)

    def _keep_on_screen(self, left, top, right, bottom):
        """After the window opened or grew: move it if a part of it would be outside the usable screen."""
        r = self.root
        size = (r.winfo_width(), r.winfo_height())
        if self.placed and size[0] <= self.placed[0] and size[1] <= self.placed[1]:
            return
        self.placed = size
        x, y = r.winfo_x(), r.winfo_y()
        at = max(left, min(x, right - size[0])), max(top, min(y, bottom - size[1]))
        if at != (x, y):
            r.geometry("+%d+%d" % at)

    def _scroll(self, *args):
        self.follow = False
        if self.scrollbar.winfo_ismapped():
            self.canvas.yview(*args)

    def _on_wheel(self, event):
        if str(event.widget) != str(self.inst_box):  # The folder list uses the wheel itself.
            self._scroll("scroll", int(-3 * event.delta / 120), "units")

    def _on_focus(self, event):
        """Keyboard users: a control that receives the focus is scrolled into view."""
        w, body = event.widget, self.body
        if not str(w).startswith(str(body) + ".") or not self.scrollbar.winfo_ismapped():
            return
        y, high = w.winfo_rooty() - body.winfo_rooty(), self.canvas.winfo_height()
        first = self.canvas.canvasy(0)
        if y < first or y + w.winfo_height() > first + high:
            self.follow = False
            self.canvas.yview_moveto(max(0, y - self.px(10)) / float(body.winfo_height()))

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
        return json.dumps({"program": TITLE, "version": VERSION, "cfg": self.cfg, "folder": self.inst_var.get(),
                           "screen": self.screen, "results": self.history}, indent=1, sort_keys=True, default=str)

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
        px = self.px
        f = ttk.Frame(w, padding=px(16))
        f.pack(fill="both", expand=True)
        ttk.Label(f, text=ABOUT_TITLE, style="Heading.TLabel").pack(anchor="w")
        ttk.Label(f, text=ABOUT, wraplength=px(460), justify="left").pack(anchor="w", pady=(px(8), px(12)))
        for label, value in (("Version:", VERSION), ("Author:", "ChadChan3D")):
            line = ttk.Frame(f)
            line.pack(anchor="w")
            ttk.Label(line, text=label, font=("Segoe UI", 9, "bold")).pack(side="left")
            ttk.Label(line, text=value).pack(side="left", padx=(px(4), 0))
        ttk.Button(f, text="Close", command=self.close_about).pack(side="right", pady=(px(12), 0))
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
        for w in self.panel.winfo_children() + self.page_buttons.winfo_children():
            w.destroy()
        # An emptied frame would keep its old size.
        self.panel.configure(height=1)
        self.page_buttons.grid_remove()
        self.wraps = [x for x in self.wraps if x[0].winfo_exists()]
        self.follow = True
        self._layout_soon()
        self.panel_text = ""
        self.panel_heading = ""
        self.panel_buttons = {}

    def _usable(self):
        """Whether the three update actions may be used at all, whatever page is shown."""
        return bool(self.cfg) and not self.refused and not self.recovery_needed

    def _enable_actions(self, on):
        st = "normal" if on and self._usable() else "disabled"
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
            self._wrapped(ttk.Label(self.panel, text=text, justify="left"), 720).pack(
                anchor="w", pady=(self.px(4), self.px(10)))

    def _button(self, key, text, command, primary=False):
        if "row" not in self.panel_buttons:
            self.panel_buttons["row"] = ttk.Frame(self.page_buttons)
            self.panel_buttons["row"].pack(anchor="w")
            self.page_buttons.grid(row=1, column=0, columnspan=2, sticky="w")
        b = ttk.Button(self.panel_buttons["row"], text=text, command=command,
                       style="Primary.TButton" if primary else "TButton")
        b.pack(side="left", padx=(0, self.px(8)))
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
            bar = ttk.Progressbar(self.panel, mode="indeterminate", length=self.px(420))
            bar.pack(anchor="w", pady=self.px(10))
            bar.start(12)
            self.busy_bar = bar
        self.screen = "busy"
        self._enable_actions(False)

    def show_result(self, kind, heading, text, buttons=()):
        self.screen = "result"
        self._message(kind, heading, text)
        for key, label, command in buttons:
            self._button(key, label, command, primary=key != "cancel")
        if self.cfg and not self._usable():
            self._button("check", "Check Again", lambda: self.select_installation(self.cfg), primary=True)
        self._enable_actions(True)

    def show_recovery(self, text):
        self.screen = "recovery"
        self.recovery_needed = True
        self._message("recovery", "An update was interrupted", text)
        self._button("recover", "Recover", self.on_recover, primary=True)
        self._enable_actions(False)

    # ------------------------------------------------------------ SFM folders
    def set_installations(self, paths, requested=None):
        self.folders = {sfm_folder(p): p for p in paths}
        self.inst_box.configure(values=list(self.folders))
        if requested is not None:
            self.choose_folder(requested)
        elif paths:
            self.inst_var.set(sfm_folder(paths[0]))
            self.select_installation(paths[0])
        else:
            self.set_status("alert", "No SFM folder was found. Choose Change Folder and select your SourceFilmmaker "
                                     "folder.")
            self.show_home()

    def on_choose_folder(self):
        folder = self.pick_folder()
        if folder:
            self.choose_folder(folder)

    def choose_folder(self, folder):
        """The folder the program was started for or the user picked. It stays the selected one whatever is found
        there: another folder is used only if the user chooses it."""
        cfg = choice(folder)
        if cfg:
            same = os.path.normcase(cfg)
            others = [p for p in self.folders.values() if os.path.normcase(p) != same]
            self.folders = {sfm_folder(p): p for p in [cfg] + others}
            self.inst_box.configure(values=list(self.folders))
            self.inst_var.set(sfm_folder(cfg))
            self.select_installation(cfg)
            return
        self._forget()
        self.cfg = None
        self.inst_var.set(folder)
        self.set_status("", "")
        self.show_result("warning", "This isn't an SFM folder", (folder + "\n\n" if folder else "") + "Choose Change "
                         "Folder and select the SourceFilmmaker folder that contains game\\usermod\\cfg.")

    def _forget(self):
        """Nothing is known about the selected folder until it has been looked at."""
        self.prepared = self.binding = self.looking = self.unshown = None
        self.recovery_needed = False
        self.refused = True

    def select_installation(self, cfg):
        if not cfg:
            return
        self._forget()
        self.cfg = cfg
        self._start("status", ["status"], None, self._after_status)

    # ------------------------------------------------------------ an interrupted update
    @staticmethod
    def _txt_missing(st):
        return "master" in st and st["master"] is None

    def _look(self, then, read=None, failed="failed", unshown=None):
        """`then(answer)` once the selected folder's interrupted update has been read. `failed` is the kind of an
        answer that doesn't come in time."""
        self._disarm()
        cfg = self.cfg
        if self.screen != "busy":
            self.screen = "checking"
            self.status = ("ok", CHECKING)
            self._enable_actions(False)
            self.state_label.configure(text=CHECKING)
        read = read or admission.look
        limit = self.clock() + VALIDATE_SECONDS
        job = self.looking = Background(lambda stopped: read(cfg), admission.Answer(kind=failed, why="not read"))
        self.unshown = unshown

        def poll():
            if self.closed or self.looking is not job:
                return
            if self.clock() >= limit:  # Before the answer is used: one that is only read now is too late as well.
                job.stop()
                found = admission.Answer(kind=failed, why="not read in time")
            elif not job.done.is_set():
                self.root.after(25, poll)
                return
            else:
                found = job.value
            self.looking = self.unshown = None
            self._record("recovery-check", {"outcome": found.kind or "ADMITTED", "details": {
                "why": found.why, "binding": found.binding}})
            then(found)
        poll()

    def _show_missing(self, found, note):
        """The page for a folder with an interrupted update or without its TXT: recovery only, or not usable at all."""
        if found.binding is not None:
            self.refused, self.binding = False, found.binding
            self._offer_recovery(note)
            return
        self.refused, self.binding, self.recovery_needed = True, None, False
        text = {"none": "SFM's animation-group TXT is missing, and there is no interrupted update to recover.",
                "conflict": "SFM's animation-group TXT is missing. An interrupted update was found, but its records "
                            "don't match this folder, so Recover isn't available.",
                "unreadable": "SFM's animation-group TXT is missing or can't be read. The file may be open in another "
                              "program.",
                "unchecked": "This SFM folder couldn't be checked.",
                "busy": "Another Updater window may be working in this folder. Wait until it has finished."}.get(
                    found.kind, "SFM's animation-group TXT is missing, and the interrupted update couldn't be read.")
        if found.kind not in ("busy", "unreadable", "unchecked") and os.path.isdir(self._backup_folder()):
            text += "\n\nEarlier copies of your TXT may be in the Backups folder.\n" + self._backup_folder()
        heading = "This SFM folder can't be used now"
        if isinstance(note, str):
            text = note + "\n\n" + text
        elif note:
            heading, text = note[1], note[2] + "\n\n" + text
        self.set_status("", "")
        self.show_result("warning", heading, text)

    def _offer_recovery(self, note):
        self.set_status("", "")
        self.show_recovery((note + "\n\n" if isinstance(note, str) else "") + "Choose Recover to finish it.")

    def _after_status(self, res, note=None):
        if res.get("outcome") != "STATUS":
            self.set_status("alert", "This SFM folder couldn't be checked.", COLORS["error"])
            self.show_result("error", *self._text(res))
            return
        missing = self._txt_missing(res)
        if missing or res.get("recovery_needed"):
            read, failed = (admission.inspect, "failed") if missing else (admission.look, "unchecked")
            self._look(lambda found: self._show_missing(found, note), read, failed, note and (
                lambda: self._show_missing(admission.Answer(kind=failed, why="closed before it was read"), note)))
            return
        self._show_correspondence(res)
        if note:
            self.show_result(*(note(res) if callable(note) else note))
        elif self.refused:
            self.show_result("warning", "This SFM folder can't be used now", "The file may be open in another program.")
        else:
            self.show_home()

    def _show_correspondence(self, res):
        self.recovery_needed, self.binding = False, None
        self.refused = "master" in res and "sha256" not in (res["master"] or {})  # A folder without a usable TXT.
        if self.refused:
            self.set_status("alert", "SFM's animation-group TXT is missing or can't be read.", COLORS["error"])
        elif (res.get("correspondence") or {}).get("ok"):
            self.set_status("ok", STATUS_MATCH)
        else:
            self.set_status("alert", "Character Tools data doesn't match the animation-group TXT in SFM. Choose "
                                     "Update Using SFM's TXT to fix this.")

    # ------------------------------------------------------------ worker
    def _start(self, phase, args, busy_text, then):
        if self.run is not None or self.closed:
            return  # A worker still owns the window. Its result is never overwritten.
        if self.looking is not None or (phase in ("check", "prepare", "install") and not self._usable()) or \
                (phase == "recover" and not self.recovery_needed):
            return  # Not allowed for this folder now, whichever page or callback asks.
        self._disarm()
        self.phase = phase
        if busy_text is None:
            # A quick read-only check: a short line of text, not a flashing progress bar.
            self.screen = "checking"
            self.status = ("ok", CHECKING)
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

        def checked(status):
            backup["status"] = status
            show()
        self._read_first(lambda stopped: backup_status(backup, stopped), "unchecked", checked)

    def _read_first(self, work, failed, then):
        """`then(answer)` once `work(stopped)` has read what a page needs; `failed` if it takes too long."""
        job = Background(work, failed)
        limit = self.clock() + BACKUP_SECONDS

        def finish():
            self.report = None
            job.stop()
            then(job.value if job.done.is_set() else failed)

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
            self.show_unconfirmed(found.blockers, "Nothing was changed.")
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
        self._message("info", "Checking the files for this update", "The update has not started. No changes have been "
                      "made.\n\n" + self._requested(), request=request)
        self._button("cancel", "Cancel", self.cancel_prepared)
        self._enable_actions(False)

    def _requested(self):
        p = self.prepared
        label = {k: name for k, name, text in ACTIONS}[p["workflow"]]
        if p["workflow"] == "official":
            label += " (%s)" % p["official"]["data_version"]
        elif p["workflow"] == "import":
            label += " (%s)" % os.path.basename(p["source"]["path"])
        return "Requested update — %s\nSFM folder — %s" % (label, sfm_folder(self.cfg))

    def show_waiting(self, request, found):
        late = self.clock() >= request.guidance
        shown = (running(found.blockers), late)
        if shown == request.shown:
            return  # Rebuild the page only when it has something new to say.
        request.shown = shown
        names = shown[0]
        text = "The update will continue automatically. No changes have been made."
        if late:
            text += "\n\nThe application%s may still be closing." % ("s" if " and " in names else "")
        self.screen = "wait"
        self._message("warning", "Waiting for %s to close" % names, text + "\n\n" + self._requested(), request=request)
        self._button("cancel", "Cancel", self.cancel_prepared)
        self._enable_actions(False)

    def _expired(self, request):
        if request.deadline is None or self.clock() < request.deadline:
            return False
        self.show_stopped("The update stopped waiting",
                          "The update did not start. Nothing was changed.\n\nClose %s." % request.shown[0])
        return True

    def show_unconfirmed(self, blockers, effect):
        """Windows gave no usable answer. That is never presented as an open program."""
        text = "Windows couldn't confirm that SFM and the SDK Launcher are closed. The update has stopped. " + effect
        if blockers:
            names = running(blockers)
            text += "\n\nThe incomplete check did show that %s %s running." % (
                names, "are" if " and " in names else "is")
        self.show_stopped("Couldn't check SFM", text + "\n\nClose both.",
                          details=True)

    def show_stopped(self, heading, text, details=False):
        """The request has ended. Only a new, explicit choice requests the installation again."""
        replace = bool(self.prepared.get("consent_required"))
        label = "Replace Groups" if replace else "Try Again"
        text += (" Then choose Replace Groups to replace SFM's TXT. Your current TXT is saved in the Backups folder "
                 "first." if replace else " Then choose Try Again.")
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
            self.show_stopped("The update was stopped", "%s %s running when the update checked again. %s%s\n\nClose %s."
                              % (sentence(names), "were" if " and " in names else "was",
                                                               effect, backup, names))
        else:
            self.show_unconfirmed(d.get("blockers") or (), ("Nothing was changed." if res["outcome"] == "REFUSED" else
                                                            "It stopped before it replaced anything.") + backup)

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
                text = "Character Tools data now matches SFM's TXT."
            elif wf == "import":
                text = "Your new animation-group data is installed."
            else:
                v = (p.get("official") or {}).get("data_version", "")
                text = "Published animation-group version %s is installed." % v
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
            self.show_result("success", "Update completed", text, buttons)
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
        """The user's explicit choice; nothing else starts a recovery. The interrupted update is read again first,
        and its recovery starts only if it is still exactly the one that was shown."""
        if self.run is not None or self.looking is not None or not self.recovery_needed:
            return
        bound = self.binding
        self.show_busy(RECOVERING)
        self._look(lambda found: self._recover() if bound is not None and found.binding == bound else
                   self._recovery_changed())

    def _recover(self):
        self._start("recover", ["recover"], RECOVERING, self._after_recover)

    def _recovery_changed(self):
        text = "The interrupted update or its folder changed after it was checked. Recovery did not start."
        page = ("info", "Recovery not started", text)
        self._start("recheck", ["status"], None, lambda st: self._after_status(
            st, note=text if st.get("recovery_needed") or self._txt_missing(st) else page))

    def _after_recover(self, res):
        o = res.get("outcome")
        if o == "REFUSED" and (res.get("details") or {}).get("gate"):
            d = res["details"]
            if d.get("status") == "RUNNING":
                names = running(d["blockers"])
                text = "%s %s still running. Recovery did not start. Nothing was changed.\n\nClose %s" % (
                    sentence(names), "are" if " and " in names else "is", names)
            else:
                text = ("Windows couldn't confirm that SFM and the SDK Launcher are closed. Recovery did not start. "
                        "Nothing was changed.\n\nClose both")
            self.show_recovery(text + ", then choose Recover.")
            return
        if o in ("OK", "NOTHING_TO_RECOVER"):
            settled = [t.get("txid") for t in res.get("transactions") or () if t.get("outcome") in SETTLED]
            self._start("recheck", ["status"], None, lambda st: self._read_first(
                lambda stopped: interrupted_update(self.cfg, settled[0], stopped) if len(settled) == 1 else {}, {},
                lambda facts: self._show_recovered(res, st, facts)))
        else:
            self._recheck(res, "recover")

    def _show_recovered(self, res, st, facts):
        """The page after a recovery that finished, with the installation as it was found afterwards."""
        if st.get("outcome") != "STATUS":
            self.refused = True
            self.set_status("alert", "This SFM folder couldn't be checked.", COLORS["error"])
            self.show_result("error", "Recovery result uncertain", "Recovery finished, but this SFM folder couldn't be "
                             "checked afterwards, so its current state isn't known.")
        elif st.get("recovery_needed"):
            self._after_status(st, note="Recovery finished, but an unfinished update was found afterwards.")
        else:
            self._after_status(st, note=recovery_report(res, st, facts))

    # ------------------------------------------------------------ closing
    def on_close(self):
        if self.report is not None:
            self.report[1]()  # Show the finished operation's result now; its backup may be unchecked.
            return
        if self.looking is not None:
            show, self.looking, self.unshown = self.unshown, None, None
            if show is not None:
                show()  # What an operation did is shown before the window closes.
            else:
                self._close()  # Only reading: nothing has been started.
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


def requested_folder(argv):
    """The folder named by `--sfm-folder PATH` (as an SFM menu entry passes its own folder, L-6), or None if the
    option isn't used. "" if it is used wrongly: that is refused, never answered with a detected folder."""
    if len(argv) == 2 and argv[0] == "--sfm-folder":
        return argv[1]
    return "" if any(a.startswith("--sfm-folder") for a in argv) else None


def main():
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    import sys
    root = tk.Tk()
    App(root, installations=detect_installations(), requested=requested_folder(sys.argv[1:]))
    root.mainloop()
