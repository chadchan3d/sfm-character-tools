# -*- coding: utf-8 -*-
"""Shared process decision: CLEAR / RUNNING / UNKNOWN (A3, as amended by the Installation Process
Detection and Waiting Amendment, revision 2, section 2). Used by the updater and by Workshop Setup.

One Windows Tool Help process snapshot is read in this process through ctypes: no child process and
no localized text. SFM's editor (sfm.exe) and SDK Launcher (qsdklauncher.exe) block by exact,
case-insensitive executable name, machine-wide, with or without a visible window. Nothing is
inferred from similar names, parent processes, window titles or Steam.

Below Windows' medium integrity level, where ordinary programs run, Windows can leave other programs
out of that snapshot without any error. A program below it, or one whose level can't be read, therefore
always gets UNKNOWN. Administrator rights are never needed, asked for or checked, and other token
restrictions are not judged. Medium integrity alone does not prove that every process is visible.

CLEAR needs positive evidence: an enumeration that Windows itself ended normally, in which every
entry has a name, this process is present and neither blocker is. Anything else that is not a
complete enumeration containing a blocker is UNKNOWN. Only CLEAR lets an installation, a removal or
a recovery proceed, and it cannot exclude a later launch (Offline v1 Amendment section 5, L-F).
"""
import ctypes
import ntpath
import os
from ctypes import wintypes as wt

from . import hooks, w32
from .messages import Stop

EDITOR = "sfm.exe"
LAUNCHER = "qsdklauncher.exe"
BLOCKERS = (EDITOR, LAUNCHER)

TH32CS_SNAPPROCESS = 0x00000002
ERROR_NO_MORE_FILES = 18
TOKEN_QUERY = 0x0008
TokenIntegrityLevel = 25
SECURITY_MANDATORY_LABEL_AUTHORITY = bytes((0, 0, 0, 0, 0, 16))
SECURITY_MANDATORY_MEDIUM_RID = 0x2000
MAX_ENTRIES = 1 << 16  # far above any real process count: an enumeration that never ends is not evidence


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [("dwSize", wt.DWORD), ("cntUsage", wt.DWORD), ("th32ProcessID", wt.DWORD),
                ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wt.DWORD), ("cntThreads", wt.DWORD),
                ("th32ParentProcessID", wt.DWORD), ("pcPriClassBase", wt.LONG), ("dwFlags", wt.DWORD),
                ("szExeFile", wt.WCHAR * 260)]


_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_k32.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]
_k32.CreateToolhelp32Snapshot.restype = wt.HANDLE
_k32.Process32FirstW.argtypes = [wt.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
_k32.Process32FirstW.restype = wt.BOOL
_k32.Process32NextW.argtypes = [wt.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
_k32.Process32NextW.restype = wt.BOOL
_k32.CloseHandle.argtypes = [wt.HANDLE]
_k32.CloseHandle.restype = wt.BOOL


class TOKEN_MANDATORY_LABEL(ctypes.Structure):
    _fields_ = [("Sid", ctypes.c_void_p), ("Attributes", wt.DWORD)]


_token_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_token_k32.GetCurrentProcess.argtypes = []
_token_k32.GetCurrentProcess.restype = wt.HANDLE
_token_k32.CloseHandle.argtypes = [wt.HANDLE]
_token_k32.CloseHandle.restype = wt.BOOL
_a32 = ctypes.WinDLL("advapi32", use_last_error=True)
_a32.OpenProcessToken.argtypes = [wt.HANDLE, wt.DWORD, ctypes.POINTER(wt.HANDLE)]
_a32.OpenProcessToken.restype = wt.BOOL
_a32.GetTokenInformation.argtypes = [wt.HANDLE, ctypes.c_int, ctypes.c_void_p, wt.DWORD, ctypes.POINTER(wt.DWORD)]
_a32.GetTokenInformation.restype = wt.BOOL
_a32.IsValidSid.argtypes = [ctypes.c_void_p]
_a32.IsValidSid.restype = wt.BOOL


class ProcessStatus(tuple):
    """(status, reason), which is how every caller unpacks and records it, plus `blockers`: the
    matched processes as (EDITOR or LAUNCHER, process ID). With UNKNOWN, `blockers` holds what an
    incomplete enumeration did show; it never implies that everything was visible."""

    def __new__(cls, status, reason, blockers=()):
        self = tuple.__new__(cls, (status, reason))
        self.blockers = tuple(blockers)
        return self


def _integrity_level():
    """This process's own Windows integrity level (0x2000 is medium), read from its token. Raises OSError
    unless Windows gives one well-formed level. It only reads: nothing is requested or changed."""
    token = wt.HANDLE()
    if not _a32.OpenProcessToken(_token_k32.GetCurrentProcess(), TOKEN_QUERY, ctypes.byref(token)):
        raise OSError("OpenProcessToken failed: %s" % w32.ename(ctypes.get_last_error()))
    try:
        data, size = (ctypes.c_uint64 * 32)(), wt.DWORD()
        if not _a32.GetTokenInformation(token, TokenIntegrityLevel, data, ctypes.sizeof(data), ctypes.byref(size)):
            raise OSError("GetTokenInformation failed: %s" % w32.ename(ctypes.get_last_error()))
        sid = TOKEN_MANDATORY_LABEL.from_buffer(data).Sid
        if not sid or not _a32.IsValidSid(sid):
            raise OSError("no valid integrity level")
        # A SID: revision, number of values, 6-byte authority, then the values. A level has exactly one.
        head = ctypes.string_at(sid, 8)
        if head[1] != 1 or head[2:8] != SECURITY_MANDATORY_LABEL_AUTHORITY:
            raise OSError("not an integrity level: %s" % head.hex())
        return wt.DWORD.from_address(sid + 8).value
    finally:
        _token_k32.CloseHandle(token)


def _snapshot():
    """One process snapshot: [(process ID, executable name), ...] and what ended it, which is the Win32
    code of the last read or, after any other failure, its description. Entries read before a failure
    are kept as diagnostic evidence; a description can never mean a complete list."""
    snap = _k32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if snap is None or snap == w32.INVALID_HANDLE_VALUE:
        raise OSError("CreateToolhelp32Snapshot failed: %s" % w32.ename(ctypes.get_last_error()))
    entries = []
    try:
        end = _read(snap, entries)
    except Exception as e:
        end = "query exception after %d entries: %s" % (len(entries), e)
    finally:
        try:
            closed = _k32.CloseHandle(snap)
            failure = w32.ename(ctypes.get_last_error())
        except Exception as e:
            closed, failure = False, str(e)
    if not closed:
        end = "%sCloseHandle failed: %s" % (end + "; " if isinstance(end, str) else "", failure)
    return entries, end


def _read(snap, entries):
    entry = PROCESSENTRY32W()
    read = _k32.Process32FirstW
    while True:
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        ctypes.set_last_error(0)
        if not read(snap, ctypes.byref(entry)):
            return ctypes.get_last_error()
        entries.append((entry.th32ProcessID, entry.szExeFile))
        if len(entries) > MAX_ENTRIES:
            raise OSError("the process list did not end after %d entries" % MAX_ENTRIES)
        read = _k32.Process32NextW


def _decide(entries, end):
    blockers = []
    for pid, name in entries:
        base = ntpath.basename(name).lower() if name else ""
        if base in BLOCKERS:
            blockers.append((base, pid))
    blockers.sort(key=lambda b: (BLOCKERS.index(b[0]), b[1]))
    found = ", ".join("%s (process %d)" % b for b in blockers)
    problem = None
    if isinstance(end, str):
        problem = end
    elif end != ERROR_NO_MORE_FILES:
        problem = "the process list ended unexpectedly after %d entries: %s" % (len(entries), w32.ename(end))
    elif not entries:
        problem = "the process list was empty"
    elif not all(name for pid, name in entries):
        problem = "the process list contained an entry without a name"
    elif os.getpid() not in [pid for pid, name in entries]:
        problem = "the process list did not contain this process"
    if problem:
        return ProcessStatus("UNKNOWN", problem + ("; it did show " + found if found else ""), blockers)
    if blockers:
        return ProcessStatus("RUNNING", found, blockers)
    return ProcessStatus("CLEAR", "complete process list (%d entries) without %s" % (
        len(entries), " or ".join(BLOCKERS)))


def process_status(no_window=False):
    """The current ProcessStatus. Never raises. `no_window` is accepted for existing callers and
    has no effect: no child process is started."""
    try:
        level = _integrity_level()
    except Exception as e:
        return ProcessStatus("UNKNOWN", "this program's integrity level could not be read: %s" % e)
    if level < SECURITY_MANDATORY_MEDIUM_RID:
        return ProcessStatus("UNKNOWN", "this program runs below medium integrity (0x%04x), where Windows can hide "
                             "other programs from it" % level)
    try:
        return _decide(*(hooks.process_snapshot or _snapshot)())
    except Exception as e:
        return ProcessStatus("UNKNOWN", "query exception: %s" % e)


def close_key(status):
    """The message key that says exactly what was found: the editor, the SDK Launcher, both, or only
    that Windows could not confirm that they are closed."""
    if status[0] != "RUNNING":
        return "PROCESS_UNKNOWN"
    names = {name for name, pid in status.blockers}
    return "CLOSE_BOTH" if len(names) > 1 else "CLOSE_LAUNCHER" if LAUNCHER in names else "CLOSE_SFM"


def gate(name, journal=None):
    """Only CLEAR proceeds. RUNNING and UNKNOWN refuse before any protection or move.

    Without a journal nothing has been created yet: REFUSED. With the transaction's journal
    the refusal is recorded and the transaction is ABANDONED (P1 C7.6 behavior)."""
    found = process_status()
    st, why = found
    if st != "CLEAR":
        w32.trace_event("process_gate", gate=name, decision="REFUSE", status=st, why=why)
        if journal is not None:
            journal.append({"t": "ABANDONED", "reason": "process status %s" % st, "why": why})
        raise Stop("ABANDONED" if journal is not None else "REFUSED", close_key(found),
                   reason="SFM process status %s" % st, why=why, gate=name, status=st,
                   blockers=[list(b) for b in found.blockers])
    w32.trace_event("process_gate", gate=name, decision="PROCEED", status=st, why=why)
    return st, why
