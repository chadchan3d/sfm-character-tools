# -*- coding: utf-8 -*-
"""TEST-ONLY: starts the packaged program so that it cannot find or change a real SFM installation. Never shipped.

The program runs with a restricted copy of the tester's own token:
  - the tester's account is "deny only" in it, so the account's registry (where Steam records its folder) can't be
    opened: Steam discovery sees only %ProgramFiles(x86)%\\Steam, which points at a disposable folder here;
  - it has low integrity, so Windows refuses every write outside folders that were labelled for it (allow()).
Its workers inherit both. The product has no option for any of this and is not changed in any way.
"""
import ctypes as C
import os
import subprocess
from ctypes import wintypes as W

adv, k32 = C.WinDLL("advapi32", use_last_error=True), C.WinDLL("kernel32", use_last_error=True)
u32 = C.WinDLL("user32", use_last_error=True)
P = C.c_void_p
k32.GetCurrentProcess.restype = W.HANDLE
adv.OpenProcessToken.argtypes = [W.HANDLE, W.DWORD, C.POINTER(W.HANDLE)]
adv.GetTokenInformation.argtypes = [W.HANDLE, C.c_int, P, W.DWORD, C.POINTER(W.DWORD)]
adv.SetTokenInformation.argtypes = [W.HANDLE, C.c_int, P, W.DWORD]
adv.CreateRestrictedToken.argtypes = [W.HANDLE, W.DWORD, W.DWORD, P, W.DWORD, P, W.DWORD, P, C.POINTER(W.HANDLE)]
adv.ConvertStringSidToSidW.argtypes = [W.LPCWSTR, C.POINTER(P)]
adv.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [W.LPCWSTR, W.DWORD, C.POINTER(P), P]
adv.GetSecurityDescriptorSacl.argtypes = [P, C.POINTER(W.BOOL), C.POINTER(P), C.POINTER(W.BOOL)]
adv.GetSecurityDescriptorDacl.argtypes = adv.GetSecurityDescriptorSacl.argtypes
adv.SetSecurityInfo.argtypes = [W.HANDLE, C.c_int, W.DWORD, P, P, P, P]
u32.CreateDesktopW.restype = P
u32.CreateDesktopW.argtypes = [W.LPCWSTR, P, P, W.DWORD, W.DWORD, P]


class SidAttr(C.Structure):
    _fields_ = [("sid", P), ("attributes", W.DWORD)]


class Startup(C.Structure):
    _fields_ = [("cb", W.DWORD), ("r", W.LPWSTR), ("desktop", W.LPWSTR), ("title", W.LPWSTR)] + [
        (n, W.DWORD) for n in "x y xs ys xc yc fill flags".split()] + [
        ("show", W.WORD), ("r2", W.WORD), ("r3", P), ("i", W.HANDLE), ("o", W.HANDLE), ("e", W.HANDLE)]


class Started(C.Structure):
    _fields_ = [("process", W.HANDLE), ("thread", W.HANDLE), ("pid", W.DWORD), ("tid", W.DWORD)]


adv.CreateProcessAsUserW.argtypes = [W.HANDLE, W.LPCWSTR, W.LPWSTR, P, P, W.BOOL, W.DWORD, P, W.LPCWSTR,
                                     C.POINTER(Startup), C.POINTER(Started)]


def _ok(value, what):
    if not value:
        raise C.WinError(C.get_last_error(), what)


def token():
    own, new, need = W.HANDLE(), W.HANDLE(), W.DWORD()
    _ok(adv.OpenProcessToken(k32.GetCurrentProcess(), 0x00AF, C.byref(own)), "OpenProcessToken")
    adv.GetTokenInformation(own, 1, None, 0, C.byref(need))
    user = C.create_string_buffer(need.value)
    _ok(adv.GetTokenInformation(own, 1, user, need, C.byref(need)), "TokenUser")
    _ok(adv.CreateRestrictedToken(own, 0x1, 1, user, 0, None, 0, None, C.byref(new)), "CreateRestrictedToken")
    low = P()
    _ok(adv.ConvertStringSidToSidW("S-1-16-4096", C.byref(low)), "low integrity")
    label = SidAttr(low, 0x20)
    _ok(adv.SetTokenInformation(new, 25, C.byref(label), C.sizeof(label)), "TokenIntegrityLevel")
    # What the program creates (also itself) is otherwise open only to the account that is now deny only.
    sd, dacl, there, dflt = P(), P(), W.BOOL(), W.BOOL()
    _ok(adv.ConvertStringSecurityDescriptorToSecurityDescriptorW("D:(A;;GA;;;AU)(A;;GA;;;SY)", 1, C.byref(sd), None), "dacl")
    _ok(adv.GetSecurityDescriptorDacl(sd, C.byref(there), C.byref(dacl), C.byref(dflt)), "dacl")
    _ok(adv.SetTokenInformation(new, 6, C.byref(dacl), C.sizeof(dacl)), "TokenDefaultDacl")
    k32.CloseHandle(own)
    return new


def allow(folder):
    """Let the isolated program write in this disposable folder (and only in such folders)."""
    # Its owner may change the permissions but needs full control to change the label.
    for change in (["/grant", os.environ["USERNAME"] + ":(OI)(CI)F"], ["/setintegritylevel", "(OI)(CI)L"]):
        subprocess.run(["icacls", folder] + change, check=True, stdout=subprocess.DEVNULL)


def desktop(name):
    """A private desktop that a low-integrity program may use."""
    h = u32.CreateDesktopW(name, None, None, 0, 0x10000000, None)
    _ok(h, "CreateDesktop")
    sd, sacl, there, dflt = P(), P(), W.BOOL(), W.BOOL()
    _ok(adv.ConvertStringSecurityDescriptorToSecurityDescriptorW("S:(ML;;NW;;;LW)", 1, C.byref(sd), None), "label")
    _ok(adv.GetSecurityDescriptorSacl(sd, C.byref(there), C.byref(sacl), C.byref(dflt)), "label")
    err = adv.SetSecurityInfo(h, 7, 0x10, None, None, None, sacl)
    _ok(err == 0, "label the desktop: %d" % err)
    return h


def environment(home, extra=None):
    """Only Windows itself and disposable folders. `home` stands in for every personal folder and for Program Files (x86)."""
    windir = os.environ.get("SystemRoot", r"C:\Windows")
    tmp = os.path.join(home, "tmp")
    os.makedirs(tmp, exist_ok=True)
    env = {"SystemRoot": windir, "WINDIR": windir, "SystemDrive": os.environ.get("SystemDrive", "C:"),
           "PATH": os.path.join(windir, "System32") + ";" + windir, "TEMP": tmp, "TMP": tmp, "USERPROFILE": home,
           "LOCALAPPDATA": home, "APPDATA": home, "ProgramData": os.environ.get("ProgramData", ""),
           "ProgramFiles(x86)": home, "USERNAME": "isolated-test"}
    env.update(extra or {})
    return env


def start(command, env, cwd, desk=None, flags=0):
    """Popen-like: (pid, process handle) of the isolated program."""
    t, si, pi = token(), Startup(), Started()
    si.cb, si.desktop = C.sizeof(si), desk
    block = C.create_unicode_buffer("".join("%s=%s\0" % kv for kv in sorted(env.items(), key=lambda x: x[0].upper())) + "\0")
    line = C.create_unicode_buffer(subprocess.list2cmdline(command))
    _ok(adv.CreateProcessAsUserW(t, None, line, None, None, False, 0x400 | flags, block, cwd, C.byref(si), C.byref(pi)),
        "CreateProcessAsUser")
    k32.CloseHandle(pi.thread)
    k32.CloseHandle(t)
    return pi.pid, pi.process


def steam(home, libraries):
    """A Steam folder that lists only these disposable libraries."""
    root = os.path.join(home, "Steam", "steamapps")
    os.makedirs(root, exist_ok=True)
    with open(os.path.join(root, "libraryfolders.vdf"), "w", encoding="utf-8") as f:
        f.write('"libraryfolders"\n{\n' + "".join('"%d"\n{\n"path"\t\t"%s"\n}\n' % (i, p.replace("\\", "\\\\"))
                                                  for i, p in enumerate(libraries)) + "}\n")


class Program(object):
    """What the tests use of subprocess.Popen, for an isolated program."""

    def __init__(self, command, env, cwd):
        self.pid, self.handle = start(command, env, cwd)
        self.returncode = None

    def wait(self, timeout):
        k32.WaitForSingleObject.argtypes = [W.HANDLE, W.DWORD]
        if k32.WaitForSingleObject(self.handle, int(timeout * 1000)):
            raise subprocess.TimeoutExpired("isolated program", timeout)
        code = W.DWORD()
        k32.GetExitCodeProcess(W.HANDLE(self.handle), C.byref(code))
        self.returncode = code.value

    def kill(self):
        k32.TerminateProcess(W.HANDLE(self.handle), 1)
