# -*- coding: utf-8 -*-
"""What the window may offer Recover for, read from the disk: once for the page, and again before a recovery starts.

`inspect` is the recovery-only admission of an SFM folder whose animation-group TXT is missing.

An update moves the installed TXT away before it moves the new one in, so an update interrupted between those
two moves leaves none. Such a folder is not an ordinary installation. It is admitted only for a recovery that
the user starts, and only while everything read here agrees: exactly one unfinished replacement of a supported
kind, its record, its journal, every file it moves, and the physical identity of the folders it was made for.

Read-only: nothing is created, locked or written. The plan and the expected states are the backend's own, and
the worker's recovery repeats its own checks under the installation lock whatever is answered here.

`look` is for every other interrupted update too. While the TXT is there it judges nothing about the update (the
worker does): it only identifies the installation, its TXT and the update's records, so that a recovery starts for
exactly what was shown. What can't be identified with certainty is refused.
"""
import json
import os

from .. import w32
from .. import journal as jr
from ..backend import (LEGACY_LOCK, TERMINAL, allowed_auth_names, auth_inventory, expected_states, folder_ids,
                       make_plan, match_state, observe_path, observe_slots)
from ..layout import TXID_RE, Layout, resolve_installation
from ..messages import Stop

MAX_RECORD_BYTES = 16 * 1024 * 1024
ERROR_SHARING_VIOLATION = 32


class Answer(object):
    """`binding` identifies exactly what was admitted (None: refused). Otherwise `kind` is none (no unfinished
    update) | conflict | busy (another process holds the update) | failed | unreadable (the TXT is there but can't
    be read) | unchecked (the folder couldn't be identified), and `why` is for diagnostics."""

    def __init__(self, binding=None, kind=None, why=None):
        self.binding, self.kind, self.why = binding, kind, why


class _No(Exception):
    def __init__(self, kind, why):
        Exception.__init__(self, why)
        self.kind, self.why = kind, why


def _read(path):
    """The whole file, or a refusal. Sharing excludes writers, so a file that a live update holds is `busy`."""
    h, err = w32.create_file(path, w32.GENERIC_READ, w32.FILE_SHARE_READ, w32.OPEN_EXISTING)
    if h is None:
        raise _No("busy" if err == ERROR_SHARING_VIOLATION else "conflict",
                  "%s: %s" % (os.path.basename(path), w32.ename(err)))
    try:
        info = w32.std_info(h)
        if info is None or info["size"] > MAX_RECORD_BYTES:
            raise _No("conflict", "%s: unusable size" % os.path.basename(path))
        data, err = w32.read_all_handle(h)
    finally:
        w32.close(h)
    if data is None:
        raise _No("failed", "%s: %s" % (os.path.basename(path), w32.ename(err)))
    return data


def allowed_positions(records):
    """How many moves may be done, by the journal alone: up to its last certain record, or one further if a move
    had begun. The same rule as recovery.recover_one."""
    done, begun = 0, None
    for x in records:
        if x.get("t") == "BEGIN":
            begun = x["i"] + 1 if x["dir"] == "forward" else x["i"]
        elif x.get("t") == "DONE":
            done, begun = x["i"] + 1 if x["dir"] == "forward" else x["i"], None
        elif x.get("t") == "RECONCILED":
            done, begun = x["k"], None
    return {done} if begun is None else {done, begun}


def _absent(path):
    try:
        os.lstat(path)
    except FileNotFoundError:
        return True
    return False


def _unfinished(layout):
    """The one unfinished transaction, if every entry of the transactions folder is understood."""
    try:
        entries = sorted(os.listdir(layout.txroot))
    except FileNotFoundError:
        raise _No("none", "no transactions folder")
    found = []
    for name in entries:
        if not TXID_RE.match(name):
            raise _No("conflict", "unfamiliar transaction entry")
        schema, state = jr.intent_schema(layout, name), jr.transaction_status(layout, name, readonly=True)
        if state == "BUSY":
            raise _No("busy", "a transaction is in use")
        if schema != jr.SCHEMA or state in ("MALFORMED", "EMPTY") or state.startswith("UNREADABLE"):
            raise _No("conflict", "transaction %s: schema %s, status %s" % (name, schema, state))
        if state not in TERMINAL:
            found.append(name)
    if not found:
        raise _No("none", "no unfinished transaction")
    if len(found) > 1:
        raise _No("conflict", "more than one unfinished transaction")
    return entries, found[0]


def _inspect(cfg):
    layout = Layout(resolve_installation(cfg))
    if not _absent(layout.master):
        raise _No("conflict", "the TXT is not missing")
    if layout.reparse_in_slots():
        raise _No("conflict", "reparse point inside managed slots")
    entries, txid = _unfinished(layout)
    td = layout.txdir(txid)
    journal_path, intent_path = os.path.join(td, "journal"), os.path.join(td, "intent.json")
    raw, recorded = _read(journal_path), _read(intent_path)
    records, torn = jr.parse_journal(raw)
    intent = json.loads(recorded.decode("utf-8"))
    if intent["txid"] != txid or intent["schema"] != jr.SCHEMA or records[0].get("txid") != txid:
        raise _No("conflict", "the record and the journal name different transactions")
    if intent["kind"] != "replace":
        raise _No("conflict", "this kind of update never moves the TXT")
    ids = folder_ids(layout)
    if None in ids.values() or intent["dirs"] != ids:
        raise _No("conflict", "the update was made for other physical folders")
    if "PROTECTED" not in [x.get("t") for x in records]:
        raise _No("conflict", "files moved without protection record")
    if set(auth_inventory(layout)) - allowed_auth_names(intent):
        raise _No("conflict", "unfamiliar authority content")
    legacy = intent["old"].get("legacy_lock")
    if legacy:
        seen = observe_path(os.path.join(layout.auth, LEGACY_LOCK)) or {}
        if (seen.get("file_id"), seen.get("sha256")) != (legacy["file_id"], legacy["sha256"]):
            raise _No("conflict", "legacy publisher.lock changed")
    states = expected_states(intent, make_plan(intent))
    seen = observe_slots(layout, txid, sorted(states[0]))
    hits = match_state(seen, states)
    if len(hits) != 1 or states[hits[0]][("master", "")] is not None:
        raise _No("conflict", "the files match no step at which the TXT is away")
    if any(o is not None and o.get("links") != 1 for o in seen.values()):
        raise _No("conflict", "a file of the update has hard links")
    if hits[0] not in allowed_positions(records):
        raise _No("conflict", "journal and disk disagree")
    # Nothing may have moved while it was being read.
    if _read(journal_path) != raw or _read(intent_path) != recorded or folder_ids(layout) != ids or \
            not _absent(layout.master) or sorted(os.listdir(layout.txroot)) != entries:
        raise _No("busy", "the update changed while it was read")
    return {"path": layout.cfg, "folders": ids, "txid": txid, "transactions": entries, "k": hits[0],
            "transaction_folder": w32.path_identity(td, True)["file_id"], "intent": jr.sha(recorded),
            "journal": jr.sha(raw)}


def _folder(path):
    if _absent(path):
        return "absent"
    found = (w32.path_identity(path, True) or {}).get("file_id")
    if found is None:
        raise _No("unchecked", "%s can't be identified" % os.path.basename(path))
    return found


def _txt(layout):
    """The active TXT itself: its physical file and its content, read while nobody can be writing to it."""
    if w32.attrs(layout.master) & w32.FILE_ATTRIBUTE_REPARSE_POINT:  # also when there are no attributes to read
        raise _No("unreadable", "the TXT is not a plain file")
    h, err = w32.create_file(layout.master, w32.GENERIC_READ, w32.FILE_SHARE_READ, w32.OPEN_EXISTING)
    if h is None:
        raise _No("unreadable", "the TXT: %s" % w32.ename(err))
    try:
        found = {"file_id": w32.file_id(h), "sha256": w32.sha_handle(h)[0]}
    finally:
        w32.close(h)
    if None in found.values():
        raise _No("unreadable", "the TXT can't be identified")
    return found


def _record(path):
    """The content of an update's record. An update that was interrupted early may have none."""
    if _absent(path):
        return "absent"
    found = (w32.path_identity(path) or {}).get("sha256")
    if found is None:
        raise _No("unchecked", "%s can't be read" % os.path.basename(path))
    return found


def _identify(layout):
    """The physical installation with an unfinished update: its folders, its TXT and every record of an update."""
    names = [] if _absent(layout.txroot) else sorted(os.listdir(layout.txroot))
    record = lambda *parts: _record(os.path.join(layout.txroot, *parts))
    return {"path": layout.cfg, "txt": _txt(layout), "folders": {k: _folder(p) for k, p in (
        ("cfg", layout.cfg), ("auth", layout.auth), ("updater", layout.upd), ("transactions", layout.txroot))},
            "transactions": [[n, _folder(os.path.join(layout.txroot, n)), record(n, "intent.json"), record(n, "journal")]
                             for n in names]}


def _review(layout):
    first = _identify(layout)
    if _identify(layout) != first:
        raise _No("busy", "the installation changed while it was read")
    return first


def look(cfg):
    """Like `inspect`, for a folder with an interrupted update whether or not its TXT is there."""
    try:
        layout = Layout(resolve_installation(cfg))
        return inspect(cfg) if _absent(layout.master) else Answer(_review(layout))
    except _No as e:
        return Answer(kind=e.kind, why=e.why)
    except Stop as e:
        return Answer(kind="unchecked", why=str(e.details))
    except OSError as e:
        return Answer(kind="unchecked", why="%s: %s" % (type(e).__name__, e))


def inspect(cfg):
    try:
        return Answer(_inspect(cfg))
    except _No as e:
        return Answer(kind=e.kind, why=e.why)
    except Stop as e:
        return Answer(kind="conflict", why=str(e.details))
    except (KeyError, TypeError, ValueError, IndexError, AttributeError) as e:
        return Answer(kind="conflict", why="malformed record: %s: %s" % (type(e).__name__, e))
    except OSError as e:
        return Answer(kind="failed", why="%s: %s" % (type(e).__name__, e))
