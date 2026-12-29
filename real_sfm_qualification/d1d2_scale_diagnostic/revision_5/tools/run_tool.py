# -*- coding: ascii -*-
"""Phase 0 D1/D2 run folder and file-safety evidence (Python 3, run with -I while SFM is closed).

usage: python -I run_tool.py CONFIG.json check | pre | ready | during [reviewed] | post [reviewed]

  check  read-only, writes nothing: paths, model pin, observer pin, SFM closed, free space, folder sizes
  pre    creates the run folder (it must not exist): marker, sessions, observations, evidence; a baseline of every
         protected root; verified backup copies of the roots marked "backup" and of the files SFM is known to
         rewrite; the SFM registry key as text
  ready  immediately before starting SFM: SFM closed, run folder unused, every protected file still equal to the
         baseline, housekeeping copies verified, no recovery marker. Writes only pre_run/ready_N.json
  during checkpoints 1, 2 and 3, while SFM is open. CONTINUE writes evidence/checkpoint_N.json. REVIEW pauses: a
         probable SFM write or a new recovery marker needs the Owner's review, then "during reviewed". STOP writes
         STOP.json and is permanent for this run
  post   once, after SFM is closed; the same comparison and the three-checkpoint gate; writes evidence/post.json

A failed command, query, listing or read is never permission to continue: before SFM starts it refuses, afterwards it
is a STOP. It writes only inside the run folder. It NEVER restores, deletes or overwrites a protected file: differences are
reported for the Owner's decision. Modes: "hash" = SHA-256 of every file; "meta" = SHA-256 of files up to 1 MiB; for
larger files size and modification time, plus SHA-256 of the first and last 64 KiB of session-type files. The listed
housekeeping files are always hashed in full, whatever their size or folder mode. A root with
"recursive": false covers only the files directly inside it.
"""
from __future__ import print_function

import concurrent.futures
import csv
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
OBSERVER = os.path.join(os.path.dirname(HERE), "observer", "D1D2_Observe.py")
MARKER = "D1D2_RUN.json"
EDGE = 65536
SMALL = 1 << 20
SESSION_EXT = (".dmx", ".autosave", ".bak")
ABSENT = "absent"                                    # the starter file's state when SFM has not written one
READ_TRIES = 5                                       # SFM may hold a file for a moment; then it counts as unreadable
WORKERS = 4                                          # modest: the disk, not the CPU, is the limit


class Failed(Exception):
    """A safety check that could not be carried out."""


def sha(path):
    d = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            d.update(block)
    return d.hexdigest()


def edges(path, size):
    d = hashlib.sha256()
    with open(path, "rb") as f:
        d.update(f.read(EDGE))
        if size > EDGE:
            f.seek(max(EDGE, size - EDGE))
            d.update(f.read(EDGE))
    return d.hexdigest()


def load(path):
    with open(path, "rb") as f:
        c = json.loads(f.read().decode("utf-8"))
    if c.get("format") != "D1D2-config-v1":
        raise SystemExit("REFUSED: not a D1/D2 configuration")
    expand = lambda s: os.path.normpath(os.path.expandvars(s))  # noqa: E731
    c["run"], c["model"]["path"] = expand(c["run"]), expand(c["model"]["path"])
    c["sfm_exe"] = expand(c["sfm_exe"])
    for r in c["protected"]:
        r["path"] = expand(r["path"])
    for k in ("incidental_proven", "incidental_probable", "autosave_marker_folders"):
        c[k] = [expand(x) for x in c[k]]
    if "<" in json.dumps(c):
        raise SystemExit("REFUSED: the configuration still holds placeholders")
    return c


def files(root, recursive=True):
    stack = [root]
    while stack:
        with os.scandir(stack.pop()) as it:
            for e in it:
                if e.is_dir(follow_symlinks=False):
                    if recursive:
                        stack.append(e.path)
                else:
                    yield e.path, e.stat(follow_symlinks=False)


def monitored(c):
    """The explicitly listed housekeeping files, as compared by path."""
    return set(os.path.normcase(x) for x in c["incidental_proven"] + c["incidental_probable"])


def inventory(root, always=()):
    """{relative path: identity}. always = files hashed in full whatever the mode or size. A file that cannot be read is recorded as such, never skipped."""
    base, mode, rows = root["path"], root["mode"], {}
    if not os.path.isdir(base):
        return {"exists": False, "files": rows}
    listed = [(p, s) for p, s in files(base, root.get("recursive", True))]

    def one(item):
        for left in reversed(range(READ_TRIES)):
            row = attempt(item)
            if not row[1].startswith("unreadable") or not left:
                return row
            time.sleep(0.5)

    def attempt(item):
        path, st = item
        try:
            if mode == "hash" or st.st_size <= SMALL or os.path.normcase(path) in always:
                return path, "sha256:" + sha(path)
            row = "meta:%d:%d" % (st.st_size, st.st_mtime_ns)
            return path, row + (":" + edges(path, st.st_size) if path.lower().endswith(SESSION_EXT) else "")
        except OSError as exc:
            return path, "unreadable:%s" % exc.__class__.__name__
    with concurrent.futures.ThreadPoolExecutor(WORKERS) as pool:
        for path, row in pool.map(one, listed):
            rows[os.path.relpath(path, base).replace("\\", "/")] = row
    return {"exists": True, "files": rows}


def registry(key):
    r = subprocess.run(["reg", "query", key, "/s"], capture_output=True, timeout=30)
    if r.returncode != 0:
        raise Failed("the registry query failed (%d)" % r.returncode)
    return r.stdout.decode("mbcs" if os.name == "nt" else "utf-8", "replace")


def sfm_running():
    """True or False from a process list that provably works: it must contain this very process."""
    r = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True, errors="replace", timeout=30)
    rows = [x for x in csv.reader(r.stdout.splitlines()) if len(x) >= 2]
    if r.returncode != 0 or str(os.getpid()) not in [x[1] for x in rows]:
        raise Failed("the process list is unusable (exit %d, %d rows)" % (r.returncode, len(rows)))
    return any(x[0].lower() == "sfm.exe" for x in rows)


def inside(path, root):
    a, b = os.path.normcase(os.path.abspath(path)), os.path.normcase(os.path.abspath(root))
    return a == b or a.startswith(b + os.sep)


def session_name_clashes(c):
    """Files elsewhere that a wrongly placed File > New could overwrite."""
    name = c["session_name"].lower()
    return [p for r in c["protected"] if os.path.isdir(r["path"]) for p, _ in files(r["path"], r.get("recursive", True))
            if os.path.splitext(os.path.basename(p))[0].lower() == name]


def recovery_markers(c):
    """SFM's autosave location files. One left by an unclean exit makes SFM offer a recovery at the next start. An
    expected folder that cannot be listed is a failed check. A clean scan cannot prove that none exists elsewhere."""
    out = []
    for d in c["autosave_marker_folders"]:
        try:
            out += [os.path.join(d, n) for n in os.listdir(d) if n.lower().endswith(".sfm_autosave.loc")]
        except OSError as exc:
            raise Failed("expected recovery location not accessible: %s (%s)" % (d, exc.__class__.__name__))
    return out


def compare(c, base):
    """Every difference from the baseline, by path AND event. Only a readable rewrite of an existing listed file is
    incidental; removal, creation, unreadability or a missing root is always unexpected."""
    kinds = dict((os.path.normcase(x), k) for k in ("incidental_probable", "incidental_proven") for x in c[k])
    out = {"incidental_proven": [], "incidental_probable": [], "unexpected": []}
    for r in c["protected"]:
        old, now = base["roots"][r["path"]]["files"], inventory(r, monitored(c))
        new = now["files"]
        if not now["exists"]:
            out["unexpected"].append({"path": r["path"], "change": "protected folder missing"})
        for rel in sorted(set(old) | set(new)):
            unreadable = str(new.get(rel)).startswith("unreadable")
            if old.get(rel) == new.get(rel) and not unreadable:
                continue
            path = os.path.normpath(os.path.join(r["path"], rel))
            change = "added" if rel not in old else "removed" if rel not in new else "unreadable" if unreadable \
                else "changed"
            kind = kinds.get(os.path.normcase(path), "unexpected") if change == "changed" else "unexpected"
            out[kind].append({"path": path, "change": change, "before": old.get(rel), "after": new.get(rel)})
    return out


def show(diff):
    for kind in ("incidental_proven", "incidental_probable", "unexpected"):
        for row in diff[kind]:
            print("%s %s: %s" % (kind.upper() if kind == "unexpected" else kind, row["change"], row["path"]))


def read_json(path):
    with open(path, "rb") as f:
        return json.loads(f.read().decode("utf-8"))


def baseline(c):
    base = read_json(os.path.join(c["run"], "pre_run", "baseline.json"))
    if base["config"] != c:
        raise Failed("the configuration changed after pre")
    return base


def document(c):
    return os.path.join(c["run"], "sessions", c["session_name"] + ".dmx")


def redirected(path):
    return os.path.normcase(os.path.realpath(path)) != os.path.normcase(os.path.abspath(path))


def scratch(c, starter):
    """The scratch folder's files and what is wrong with them. starter: None = no session may exist yet; "" = exactly
    the new starter file, or none; a SHA-256 or ABSENT = exactly as recorded at checkpoint 2, so a file that appears,
    changes or disappears later is a STOP. Only its matching autosaves may stand beside it or alone."""
    folder, name, bad, rows = os.path.join(c["run"], "sessions"), c["session_name"].lower(), [], []
    if redirected(folder):
        bad.append("the scratch folder is redirected to %s" % os.path.realpath(folder))
    for entry in sorted(os.listdir(folder)):
        path = os.path.join(folder, entry)
        if not os.path.isfile(path) or redirected(path):
            bad.append("not an ordinary file: %s" % entry)
            continue
        with open(path, "rb") as f:
            data = f.read()
        rows.append({"name": entry, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()})
        if starter is not None and entry.lower() == name + ".dmx":
            if not data.startswith(b"<!-- dmx"):
                bad.append("the starter is not a DMX file")
            if b"DmeGameModel" in data or b"DmeAnimationSet" in data:
                bad.append("the scratch session was saved: its file holds a character")      # a heuristic
            if starter and rows[-1]["sha256"] != starter:
                bad.append("the starter file appeared or changed since checkpoint 2")
        elif starter is None or entry.lower() not in (name + ".autosave", name + ".dmx.autosave"):
            bad.append("unexpected file in the scratch folder: %s" % entry)
    if starter is not None and name + ".dmx" not in [r["name"].lower() for r in rows]:
        if starter in ("", ABSENT):
            print("note: SFM has written no starter file; the observer checks the open document's name and folder")
        else:
            bad.append("the scratch session file %s.dmx is missing" % c["session_name"])
    return rows, bad


def problems(c):
    out = ["sfm.exe is running"] if sfm_running() else []
    out += ["an autosave recovery is pending: %s" % p for p in recovery_markers(c)]
    out += ["a protected file has the scratch session's name: %s" % p for p in session_name_clashes(c)]
    registry(c["registry_key"])
    drive = os.path.splitdrive(c["run"])[0] + os.sep
    if shutil.disk_usage(drive).free < c["min_free_gb"] * 1e9:
        out.append("less than %s GB free on %s" % (c["min_free_gb"], drive))
    if sha(OBSERVER) != c["observer_sha256"]:
        out.append("the observer is not the reviewed %s" % c["observer_sha256"])
    if not os.path.isfile(c["sfm_exe"]):
        out.append("SFM not found: %s" % c["sfm_exe"])
    if not os.path.isfile(c["model"]["path"]) or sha(c["model"]["path"]) != c["model"]["sha256"]:
        out.append("the model file is missing or not the pinned one")
    for r in c["protected"]:
        if r["mode"] not in ("hash", "meta"):
            out.append("unknown mode for %s" % r["path"])
        if not os.path.isdir(r["path"]):
            out.append("protected folder not found: %s" % r["path"])
        if (r.get("recursive", True) and inside(c["run"], r["path"])) or inside(r["path"], c["run"]):
            out.append("the run folder and a protected folder overlap: %s" % r["path"])
    if redirected(c["run"]):
        out.append("the run folder is redirected to %s" % os.path.realpath(c["run"]))
    if os.path.lexists(c["run"]):
        out.append("the run folder already exists: %s" % c["run"])
    return out


def write_new(path, data):
    with open(path, "xb") as f:
        f.write(data if isinstance(data, bytes) else json.dumps(data, indent=1, sort_keys=True).encode("utf-8"))


def cmd_check(c):
    bad = problems(c)
    for r in c["protected"]:
        t, n, size = time.time(), 0, 0
        for _, st in files(r["path"], r.get("recursive", True)) if os.path.isdir(r["path"]) else []:
            n, size = n + 1, size + st.st_size
        print("%-6s %8d files %9.2f GB  %5.1f s  %s" % (r["mode"], n, size / 1e9, time.time() - t, r["path"]))
    drive = os.path.splitdrive(c["run"])[0] + os.sep
    print("free on %s %.1f GB" % (drive, shutil.disk_usage(drive).free / 1e9))
    print("\n".join("PROBLEM: %s" % b for b in bad) or "CHECK PASS (nothing was written)")
    return 1 if bad else 0


def housekeeping_problems(c, base):
    """Each copy must still hash to its baseline, and the baseline must be what the inventory saw."""
    seen = {}
    for r in c["protected"]:
        for rel, row in base["roots"][r["path"]]["files"].items():
            seen[os.path.normcase(os.path.normpath(os.path.join(r["path"], rel)))] = row
    out = []
    for path, h in base["housekeeping"].items():
        copy = os.path.join(c["run"], "pre_run", "housekeeping", h["copy"])
        if not os.path.isfile(copy) or sha(copy) != h["sha256"]:
            out.append("the housekeeping copy of %s does not verify" % path)
        row = seen.get(os.path.normcase(path))
        if row != "sha256:" + h["sha256"]:
            out.append("%s is not covered by, or differs from, the baseline" % path)
    return out


def cmd_pre(c):
    bad = problems(c)
    if bad:
        raise SystemExit("PRE NOT PERFORMED (nothing was written):\n" + "\n".join(bad))
    for d in ("sessions", "observations", "evidence", os.path.join("pre_run", "housekeeping")):
        os.makedirs(os.path.join(c["run"], d))
    pre = os.path.join(c["run"], "pre_run")
    base = {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "config": c, "sfm_exe_sha256": sha(c["sfm_exe"]),
            "registry": registry(c["registry_key"]), "roots": {}, "housekeeping": {}}
    for i, path in enumerate(c["incidental_proven"] + c["incidental_probable"]):
        if os.path.isfile(path):
            copy = "%02d_%s" % (i, os.path.basename(path))
            digest = sha(path)
            shutil.copy2(path, os.path.join(pre, "housekeeping", copy))
            base["housekeeping"][path] = {"sha256": digest, "copy": copy}
        else:
            print("note: %s does not exist; its creation would be a STOP" % path)
    for r in c["protected"]:
        base["roots"][r["path"]] = inventory(r, monitored(c))
        rows = base["roots"][r["path"]]["files"]
        if not base["roots"][r["path"]]["exists"]:
            raise SystemExit("PRE FAILED: protected folder missing: %s" % r["path"])
        lost = [k for k in rows if rows[k].startswith("unreadable")]
        if lost:
            raise SystemExit("PRE FAILED: unreadable protected file %s in %s" % (lost[0], r["path"]))
        if r.get("backup"):
            dst = os.path.join(pre, "backup", "%02d_%s" % (len(base["roots"]), os.path.basename(r["path"])))
            shutil.copytree(r["path"], dst)
            if inventory({"path": dst, "mode": "hash"})["files"] != rows:
                raise SystemExit("PRE FAILED: the backup of %s does not verify" % r["path"])
        print("baseline: %d files in %s%s" % (len(rows), r["path"], " (backed up)" if r.get("backup") else ""))
    bad = housekeeping_problems(c, base)
    if bad:
        raise SystemExit("PRE FAILED: %s" % bad[0])
    write_new(os.path.join(pre, "baseline.json"), base)
    write_new(os.path.join(c["run"], MARKER), {"format": "D1D2-run-v1", "run_id": uuid.uuid4().hex,
                                               "observer_sha256": c["observer_sha256"], "created": base["at"],
                                               "document": document(c), "model_name": c["model"]["name"],
                                               "model_checksum": c["model"]["checksum"]})
    print("PRE PASS: %s" % c["run"])
    return 0


def numbered(c, folder, stem):
    n = 1
    while os.path.lexists(os.path.join(c["run"], folder, "%s_%d.json" % (stem, n))):
        n += 1
    return n


def cmd_ready(c):
    base = baseline(c)
    bad = [p for p in problems(c) if not p.startswith("the run folder already exists")]
    bad += housekeeping_problems(c, base) + scratch(c, None)[1]
    for d in ("observations", "evidence"):
        if os.listdir(os.path.join(c["run"], d)):
            bad.append("%s is not empty: this run was already used" % d)
    if os.path.lexists(stop_path(c)):
        bad.append("this run was stopped")
    diff = compare(c, base)
    show(diff)
    if any(diff.values()):
        bad.append("protected files changed since pre")
    if registry(c["registry_key"]) != base["registry"]:
        print("note: the SFM registry key changed since pre")
    if bad:
        print("\n".join("PROBLEM: %s" % b for b in bad))
        return 1
    write_new(os.path.join(c["run"], "pre_run", "ready_%d.json" % numbered(c, "pre_run", "ready")), {"at": now()})
    print("READY: SFM may be started now")
    return 0


def now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def stop_path(c):
    return os.path.join(c["run"], "STOP.json")


def checkpoint(c, n):
    return os.path.join(c["run"], "evidence", "checkpoint_%d.json" % n)


def examine(c, base, starter):
    """One full comparison: what stops the run, and what needs the Owner's review."""
    diff = compare(c, base)
    rows, bad = scratch(c, starter)
    show(diff)
    print("scratch session files: %s" % ([x["name"] for x in rows] or "none"))
    bad += ["%s: %s" % (d["change"], d["path"]) for d in diff["unexpected"]]
    review = [[d["path"], d["after"]] for d in diff["incidental_probable"]] + [
        [p, "sha256:" + sha(p)] for p in recovery_markers(c)]
    changed = registry(c["registry_key"]) != base["registry"]
    print("SFM registry key changed: %s (reported only)" % changed)
    return {"at": now(), "differences": diff, "scratch_sessions": rows, "problems": bad, "review": review,
            "registry_changed": changed}


def pending(c, stage, result, reviewed):
    """Review items not yet accepted. "reviewed" accepts exactly what the latest record of this stage showed."""
    n = numbered(c, "evidence", "review") - 1
    last = read_json(os.path.join(c["run"], "evidence", "review_%d.json" % n)) if n else {}
    if reviewed and last.get("stage") == stage and last.get("review") == result["review"]:
        result["reviewed_by_owner"] = result["review"]
        return []
    accepted = []
    for k in (1, 2, 3):
        if os.path.lexists(checkpoint(c, k)):
            accepted += read_json(checkpoint(c, k)).get("reviewed_by_owner", [])
    left = [x for x in result["review"] if x not in accepted]
    if left:
        write_new(os.path.join(c["run"], "evidence", "review_%d.json" % (n + 1)), dict(result, stage=stage))
        print("\n".join("REVIEW: %s" % x[0] for x in left))
        print("REVIEW: pause here. The Owner looks at each item; then \"%s reviewed\", or exit SFM without saving"
              % stage.split()[0])
    return left


def cmd_during(c, reviewed=False):
    """Any failure inside a checkpoint, of whatever kind, is a permanent STOP."""
    if os.path.lexists(stop_path(c)):
        print("STOP: this run was already stopped; no later check can clear it")
        return 1
    n, result = numbered(c, "evidence", "checkpoint"), {"at": now(), "problems": []}
    try:
        base = baseline(c)
        if not os.path.lexists(os.path.join(c["run"], "pre_run", "ready_1.json")):
            raise Failed("ready was never passed")
        if n > 3:
            raise Failed("the three checkpoints are already complete")
        if not sfm_running():
            raise Failed("SFM is not running")
        starter = None if n == 1 else "" if n == 2 else read_json(checkpoint(c, 2))["starter_sha256"]
        result = examine(c, base, starter)
        result["checkpoint"] = n
        taken = len(os.listdir(os.path.join(c["run"], "observations")))
        if taken != (24 if n == 3 else 0):
            result["problems"].append("%d observations at checkpoint %d" % (taken, n))
        if not result["problems"]:
            if pending(c, "during %d" % n, result, reviewed):
                return 1
            if n == 2:
                result["starter_sha256"] = ([r["sha256"] for r in result["scratch_sessions"]
                                             if r["name"].lower() == c["session_name"].lower() + ".dmx"] or [ABSENT])[0]
            write_new(checkpoint(c, n), dict(result, result="CONTINUE"))
            print("CONTINUE (checkpoint %d of 3)" % n)
            return 0
    except (Exception, SystemExit) as exc:
        result["problems"].append("the check could not be completed: %s: %s" % (exc.__class__.__name__, exc))
    print("\n".join("PROBLEM: %s" % p for p in result["problems"]))
    print("STOP: permanent for this run. Exit SFM without saving, then run post")
    write_new(stop_path(c), dict(result, checkpoint=n, result="STOP"))
    return 1


def cmd_post(c, reviewed=False):
    if sfm_running():
        raise Failed("sfm.exe is running. Close SFM without saving first")
    out = os.path.join(c["run"], "evidence", "post.json")
    if os.path.lexists(out):
        raise Failed("post was already recorded")
    base = baseline(c)
    done = [k for k in (1, 2, 3) if os.path.lexists(checkpoint(c, k))
            and read_json(checkpoint(c, k)).get("result") == "CONTINUE"]
    starter = read_json(checkpoint(c, 2))["starter_sha256"] if 2 in done else ""
    result = examine(c, base, starter)
    if done != [1, 2, 3]:
        result["problems"].append("checkpoints passed: %s of [1, 2, 3]" % done)
    if os.path.lexists(stop_path(c)):
        result["problems"].append("the run was stopped; nothing after a STOP can clear it")
    if sha(OBSERVER) != c["observer_sha256"]:
        result["problems"].append("the observer changed")
    if sha(c["model"]["path"]) != c["model"]["sha256"]:
        result["problems"].append("the model file changed")
    if sha(c["sfm_exe"]) != base["sfm_exe_sha256"]:
        result["problems"].append("sfm.exe changed")
    if not result["problems"] and pending(c, "post", result, reviewed):
        return 1
    result.update({"pass": not result["problems"], "run_id": read_json(os.path.join(c["run"], MARKER))["run_id"]})
    write_new(out, result)
    print("\n".join("PROBLEM: %s" % p for p in result["problems"]))
    print("POST PASS" if result["pass"] else "POST NOT PASSED: nothing was restored; the Owner decides")
    return 0 if result["pass"] else 1


def main(argv):
    commands = {"check": cmd_check, "pre": cmd_pre, "ready": cmd_ready, "during": cmd_during, "post": cmd_post}
    extra = argv[3:]
    if len(argv) < 3 or argv[2] not in commands or (extra and (extra != ["reviewed"] or argv[2] not in ("during",
                                                                                                       "post"))):
        print(__doc__)
        return 2
    try:
        return commands[argv[2]](load(argv[1]), *([True] if extra else []))
    except (Failed, OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        print("FAILED, do not continue: %s: %s" % (exc.__class__.__name__, exc))
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
