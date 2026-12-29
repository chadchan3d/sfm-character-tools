# -*- coding: ascii -*-
"""Phase 0 D1/D2 scale diagnostic: standalone SCENE-READ-ONLY observer (SFM Script Editor, Python 2.7.5).

    execfile(r"<this file>", {"__name__": "__main__", "D12_OBSERVER": r"<this file>", "D12_RUN": r"<run folder>",
                              "D12_ANIMSET": "engineer1", "D12_LABEL": "MODEL-T1"})

Every submission passes a fresh dictionary, so nothing is left in the Script Editor's namespace; a bare execfile is
refused. Each writes one new file, <run>\\observations\\<label>.takeN.json (exclusive create, takes 1 and 2 only, in
the planned order; nothing is ever replaced), and prints one SUMMARY line.

It refuses, writing nothing, unless the run folder holds the marker made by tools/run_tool.py, this file has the
SHA-256 recorded there, checkpoint 2 passed, the run was not stopped, the previous take was complete, and the open
document is exactly that run's scratch session. An original session is therefore never observed.

It reads the playhead, shot, clip mapping, selection, Undo ledger, the model, every bone, every channel of the
character, every scale chain (control -> input channel -> expression -> output channel -> transform.scale) and the
document-wide writers and direct references of each chain element. The whole body is read twice in one submission and
the session state and a digest of every key are taken before and after: any difference is reported.

It never sets a value, key, time, mode or selection; never creates or removes an element; never calls Operate, Undo,
Redo, a refresh or an event pump; and imports no product code. Residuals are computed offline, never here.
A value is recorded as READ, ABSENT, UNREADABLE (the read failed) or UNSUPPORTED (no lossless form).
"""
if set(globals()) - set(("__name__", "__doc__", "__builtins__", "D12_RUN", "D12_OBSERVER", "D12_ANIMSET",
                         "D12_LABEL")):
    raise RuntimeError("REFUSED: submit with a fresh dictionary, as the procedure shows. Nothing was written.")

import hashlib
import json
import os
import re
import sys
import traceback

import sfmApp
import vs

try:
    long, unicode  # noqa: B018 (Python 2.7, SFM)
except NameError:  # the offline tests (Python 3)
    long, unicode = int, str

FORMAT = "D1D2-observation-v1"
MARKER = "D1D2_RUN.json"
MARKER_FORMAT = "D1D2-run-v1"
PLAN = ("BASE-T1", "REF-T1", "FRESH-T1", "MODEL-T1", "MODEL-T2", "MODEL-T1R", "COMB-T1", "COMB-T2", "COMB-T1R",
        "KEYED-T2", "KEYED-T1", "KEYED-T2R")
MOTION_EDITOR = 2
BONE_NAME_RE = re.compile(r"^bone (\d+) \((.+)\)$")
MAX_ARRAY = 65536
MAX_NODES = 20000
MAX_ATTRS = 256
MAX_LAYERS = 16
MAX_REFERENCES = 4096
MAX_SELECTED = 4096
FULL_KEYS = 64
FULL_KEYS_SCALE = 4096
CONTROL_CHANNEL_ATTRS = ("positionChannel", "orientationChannel", "channel", "leftvaluechannel", "rightvaluechannel")
BINDING = ("fromElement", "fromAttribute", "fromIndex", "toElement", "toAttribute", "toIndex", "mode")


class Unreadable(Exception):
    pass


class Unsupported(Exception):
    pass


# --- strict native reads -----------------------------------------------------------------------------------------

def text(v):
    if v is None:
        return None
    if isinstance(v, bytes) and not isinstance(v, unicode):
        return v.decode("utf-8", "replace")
    return unicode(v)


def nat(name):
    # Python 2 SWIG "char const *" does not accept unicode.
    if sys.version_info[0] == 2 and isinstance(name, unicode):
        return name.encode("utf-8")
    return name


def has(obj, name):
    return bool(obj.HasAttribute(nat(name)))


def attr(obj, name):
    if obj is None:
        raise Unreadable("no object for %s" % name)
    a = obj.GetAttribute(nat(name))
    if a is None:
        raise Unreadable("missing attribute %s" % name)
    try:
        return a.GetValue()
    except Exception:
        return a.GetValueUntyped()


def opt(obj, name):
    if obj is None or not has(obj, name):
        return None
    return attr(obj, name)


def seq(value, cap=MAX_ARRAY):
    n = len(value)
    if n < 0 or n > cap:
        raise Unreadable("collection exceeds its bound (%d)" % n)
    return [value[i] for i in range(n)]


def h(obj):
    return int(obj.GetHandle())


def typ(obj):
    return text(obj.GetTypeString())


def ident(obj):
    if obj is None:
        return None
    return {"handle": h(obj), "type": typ(obj), "name": text(obj.GetName())}


def ticks(t):
    v = t.GetTenthsOfMS()
    if isinstance(v, bool):
        raise Unreadable("boolean time")
    return int(v)


def native_time(n):
    t = vs.DmeTime_t(int(n))
    if ticks(t) != int(n):
        raise Unreadable("a native time of %d ticks could not be constructed exactly" % n)
    return t


def num(v):
    if isinstance(v, bool):
        raise Unreadable("boolean where a number is required")
    v = float(v)
    if v != v or v in (float("inf"), float("-inf")):
        raise Unreadable("non-finite number")
    return v


def comps(value, n):
    keys = ("x", "y", "z", "w")[:n]
    if all(hasattr(value, k) for k in keys):
        return [num(getattr(value, k)) for k in keys]
    return [num(value[i]) for i in range(n)]


def plain(value, depth=0):
    if depth > 4:
        raise Unsupported("value nesting exceeds its bound")
    if value is None or isinstance(value, (bool, unicode)):
        return value
    if isinstance(value, (int, long)):
        return int(value)
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    if isinstance(value, float):
        return num(value)
    if hasattr(value, "GetHandle") and hasattr(value, "GetTypeString"):
        if typ(value).endswith("_array"):
            return [plain(x, depth + 1) for x in seq(value)]
        return ident(value)
    if hasattr(value, "GetTenthsOfMS"):
        return {"ticks": ticks(value)}
    name = type(value).__name__.lower()
    if "quaternion" in name or "vector4" in name:
        return comps(value, 4)
    if "vector2" in name:
        return comps(value, 2)
    if name in ("vector", "vectoraligned", "qangle"):
        return comps(value, 3)
    if name == "color":
        return {"color": [int(value.r()), int(value.g()), int(value.b()), int(value.a())]}
    if isinstance(value, (list, tuple)) or hasattr(value, "__len__"):
        return [plain(x, depth + 1) for x in seq(value)]
    raise Unsupported("no lossless form for %s" % type(value).__name__)


def read(fn):
    """{status: READ, value} or an explicit failure; a failed read is never replaced by a default."""
    try:
        return {"status": "READ", "value": plain(fn())}
    except Unsupported as exc:
        return {"status": "UNSUPPORTED", "error": str(exc)}
    except Exception as exc:
        return {"status": "UNREADABLE", "error": repr(exc)}


def field(obj, name):
    try:
        if not has(obj, name):
            return {"status": "ABSENT"}
    except Exception as exc:
        return {"status": "UNREADABLE", "error": repr(exc)}
    return read(lambda: attr(obj, name))


def attribute_names(obj):
    names = []
    a = obj.FirstAttribute()
    while a is not None:
        name = text(a.GetName())
        if name in names or len(names) >= MAX_ATTRS:
            raise Unreadable("attribute walk repeated or exceeded its bound")
        names.append(name)
        a = a.NextAttribute()
    return names


def dump(obj):
    try:
        names = attribute_names(obj)
    except Exception as exc:
        return {"__walk__": {"status": "UNREADABLE", "error": repr(exc)}}
    return dict((n, field(obj, n)) for n in names)


# --- session state and the read-only evidence --------------------------------------------------------------------

def selection():
    """The selected DAG nodes through SFM's own script getters (used by Valve's stock DAG scripts). The module is
    used only if SFM already loaded it. Unproven from the Script Editor, so a failure is recorded, not hidden."""
    mod = sys.modules.get("sfm")
    if mod is None or not hasattr(mod, "FirstSelectedDag") or not hasattr(mod, "NextSelectedDag"):
        return {"status": "UNSUPPORTED", "error": "sfm.FirstSelectedDag/NextSelectedDag are not available"}

    def walk():
        out, d = [], mod.FirstSelectedDag()
        while d is not None:
            if len(out) >= MAX_SELECTED:
                raise Unreadable("the selection walk did not end")
            out.append(ident(d))
            d = mod.NextSelectedDag()
        return out
    return read_raw(walk)


def read_raw(fn):
    try:
        return {"status": "READ", "value": fn()}
    except Exception as exc:
        return {"status": "UNREADABLE", "error": repr(exc)}


def document_path():
    doc = sfmApp.GetDocumentRoot()
    return text(vs.g_pDataModel.GetFileName(doc.GetFileId()))


def session_state():
    dm = vs.g_pDataModel
    head = num(sfmApp.GetHeadTimeInSeconds())
    shot = sfmApp.GetShotAtCurrentTime()
    return {"document": document_path(), "document_root": h(sfmApp.GetDocumentRoot()),
            "head_seconds": head, "head_ticks": ticks(vs.DmeTime_t(head)),
            "current_shot": ident(shot),
            "timeline_mode": read(sfmApp.GetTimelineMode),
            "timeline_mode_name": read(lambda: sfmApp.GetNameForTimelineMode(sfmApp.GetTimelineMode())),
            "selection": selection(),
            "undo": {"enabled": read(dm.IsUndoEnabled), "can_undo": read(dm.CanUndo), "can_redo": read(dm.CanRedo),
                     "undo_desc": read(dm.GetUndoDesc), "redo_desc": read(dm.GetRedoDesc),
                     "item_count": read(dm.GetUndoItemCount)},
            "document_dirty": read(dm.IsDirty)}


def film_clips(movie):
    out = []
    for track in seq(attr(attr(movie, "subClipTrackGroup"), "tracks")):
        for shot in seq(attr(track, "children")):
            if typ(shot) == "DmeFilmClip":
                out.append(shot)
    return out


def channels_clips(shot):
    out = []
    for g in seq(attr(shot, "trackGroups")):
        for t in seq(attr(g, "tracks")):
            for clip in seq(attr(t, "children")):
                if typ(clip) == "DmeChannelsClip":
                    out.append(clip)
    return out


def document_digest():
    """SHA-256 over every key and binding of every channel in every shot's channels clips, in document order."""
    digest, count, unreadable = hashlib.sha256(), 0, []
    for shot in film_clips(sfmApp.GetMovie()):
        for clip in channels_clips(shot):
            for ch in seq(attr(clip, "channels")):
                count += 1
                digest.update(("C%d:%s;" % (h(ch), text(ch.GetName()))).encode("utf-8"))
                try:
                    digest.update(json.dumps([field(ch, n) for n in BINDING], sort_keys=True).encode("utf-8"))
                    log = ch.GetLog()
                    if log is None:
                        digest.update(b"no-log")
                        continue
                    for i in range(int(log.GetNumLayers())):
                        layer = log.GetLayer(i)
                        digest.update(("L%d:" % i).encode("ascii"))
                        for k in range(int(layer.GetKeyCount())):
                            digest.update(json.dumps([ticks(layer.GetKeyTime(k)),
                                                      plain(layer.GetKeyValue(k))]).encode("utf-8"))
                except Exception as exc:
                    digest.update(b"unreadable")
                    unreadable.append("%s/%s: %r" % (text(shot.GetName()), text(ch.GetName()), exc))
    return {"sha256": digest.hexdigest(), "channels": count, "unreadable": unreadable}


# --- the body ----------------------------------------------------------------------------------------------------

def clip_frame(clip):
    return {"start_ticks": read(lambda: ticks(clip.GetStartTime())), "end_ticks": read(lambda: ticks(clip.GetEndTime())),
            "offset_ticks": read(lambda: ticks(clip.GetTimeOffset())), "time_scale": read(clip.GetTimeScale)}


def walk_scene(root):
    nodes, parents, pending = {}, {}, [(root, None)]
    while pending:
        obj, parent = pending.pop()
        k = h(obj)
        parents.setdefault(k, [])
        if parent is not None:
            parents[k].append(parent)                # one entry per child slot: a repeated link stays visible
        if k in nodes:
            continue
        if len(nodes) >= MAX_NODES:
            raise Unreadable("scene hierarchy exceeds its bound")
        nodes[k] = obj
        children = opt(obj, "children")
        if children is not None:
            for child in reversed(seq(children)):
                if child is not None:
                    pending.append((child, k))
    return nodes, parents


def dag_state(dag, parents):
    t = attr(dag, "transform")
    try:
        names = attribute_names(dag)
        override = {"status": "READ", "value": dict((n, field(dag, n)) for n in names if "override" in n.lower())}
    except Exception as exc:
        override = {"status": "UNREADABLE", "error": repr(exc)}
    return {"dag": ident(dag), "transform": ident(t), "parent_dags": parents.get(h(dag), []),
            "local_position": read(lambda: comps(attr(t, "position"), 3)),
            "local_orientation": read(lambda: comps(attr(t, "orientation"), 4)),
            "scale": field(t, "scale"),
            "world_position": read(lambda: comps(dag.GetAbsPosition(), 3)),
            "world_orientation": read(lambda: comps(dag.GetAbsOrientation(), 4)),
            "has_override_parent": read(dag.HasOverrideParent), "override_attributes": override}


def layer_record(layer, t_chan, cap):
    count = int(layer.GetKeyCount())
    digest, keys, at = hashlib.sha256(), [], None
    for k in range(count):
        t, v = ticks(layer.GetKeyTime(k)), plain(layer.GetKeyValue(k))
        digest.update(json.dumps([t, v]).encode("utf-8"))
        if t == t_chan:
            at = k
        if count <= cap:
            keys.append([t, v])
    return {"id": ident(layer), "key_count": count, "key_index_at_mapped": at, "keys_sha256": digest.hexdigest(),
            "keys": keys if count <= cap else None}


def channel_record(ch, clips, t_chan):
    binding = dict((n, field(ch, n)) for n in BINDING)
    scale_path = binding["toAttribute"].get("value") == "scale" or \
        (binding["toElement"].get("value") or {}).get("type") == "DmeExpressionOperator"
    row = {"id": ident(ch), "binding": binding, "clips": clips.get(h(ch), []),
           "clock_ticks": read(lambda: ticks(ch.GetCurrentTime())), "log": None, "log_status": None, "layers": None,
           "log_fields": {}, "value_at_mapped": None, "value_at_clock": None}
    try:
        log = ch.GetLog()
    except Exception as exc:
        row["log_status"] = "UNREADABLE"
        row["log_error"] = repr(exc)
        return row
    if log is None:
        row["log_status"] = "NO-LOG"
        return row
    row["log"] = ident(log)
    n = int(log.GetNumLayers())
    if n < 0 or n > MAX_LAYERS:
        raise Unreadable("layer count exceeds its bound")
    row["layers"] = [layer_record(log.GetLayer(i), t_chan, FULL_KEYS_SCALE if scale_path else FULL_KEYS)
                     for i in range(n)]
    row["log_status"] = "ZERO-LAYERS" if n == 0 else (
        "EMPTY-LAYERS" if not any(x["key_count"] for x in row["layers"]) else "KEYED")
    row["log_fields"] = dict((k, field(log, k)) for k in ("usedefaultvalue", "defaultvalue", "curveinfo"))
    if row["log_status"] == "KEYED":                 # an empty log's default is not an authored value (M-05)
        row["value_at_mapped"] = read(lambda: log.GetValue(native_time(t_chan)))
        row["value_at_clock"] = read(lambda: log.GetValue(ch.GetCurrentTime()))
    return row


def references(element):
    """Every direct DataModel reference to an element, to the explicit sentinel (the OT1 read pattern)."""
    dm = vs.g_pDataModel
    sentinel = vs.DMATTRIBUTE_REFERENCE_ITERATOR_INVALID

    def walk():
        rows, seen, token = [], [], dm.FirstAttributeReferencingElement(element.GetHandle())
        while not (token == sentinel):
            if any(token == x for x in seen):
                raise Unreadable("the reference enumeration repeated")
            if len(seen) >= MAX_REFERENCES:
                raise Unreadable("the reference enumeration did not end")
            seen.append(token)
            a = dm.GetAttributeFromIterator(token)
            rows.append({"owner": ident(a.GetOwner()), "attribute": text(a.GetName())})
            token = dm.NextAttributeReferencingElement(token)
        return sorted(rows, key=lambda r: (r["owner"]["handle"], r["attribute"]))
    return read_raw(walk)


def writer_index(shots):
    """Document-wide: destination -> channels, with each channel's clip membership."""
    writers, clips, objects = {}, {}, {}
    for shot in shots:
        for clip in channels_clips(shot):
            for ch in seq(attr(clip, "channels")):
                k = h(ch)
                clips.setdefault(k, []).append({"clip": h(clip), "shot": h(shot)})
                objects[k] = ch
        for holder in [shot] + seq(attr(shot, "animationSets")):
            for op in seq(opt(holder, "operators") or []):
                if typ(op) == "DmeChannel":
                    objects.setdefault(h(op), op)
    for k in sorted(objects):
        to = opt(objects[k], "toElement")
        if to is not None:
            writers.setdefault(h(to), []).append((text(attr(objects[k], "toAttribute")), k))
    return writers, clips, objects


def scale_chain(kind, name, state, transform, owners, writers, objects):
    """One transform's scale path with every relevant writer and reference. Structure only; judged offline."""
    row = {"target": {"kind": kind, "name": name}, "transform": ident(transform), "dag_owners": owners,
           "scale": state["scale"], "transform_references": references(transform), "outputs": []}
    for attribute, k in writers.get(h(transform), []):
        if attribute != "scale":
            continue
        source = opt(objects[k], "fromElement")
        out = {"channel": k, "channel_references": references(objects[k]), "source": ident(source),
               "source_attributes": dump(source) if source is not None else None,
               "source_references": references(source) if source is not None else None, "inputs": []}
        for a2, k2 in writers.get(h(source), []) if source is not None else []:
            control = opt(objects[k2], "fromElement")
            out["inputs"].append({
                "channel": k2, "to_attribute": a2, "channel_references": references(objects[k2]),
                "control": ident(control), "control_attributes": dump(control) if control is not None else None,
                "control_references": references(control) if control is not None else None,
                "control_writers": sorted([a3, k3] for a3, k3 in writers.get(h(control), []))
                if control is not None else None})
        row["outputs"].append(out)
    return row


def instance_clip(shot, controls):
    """The character's channels clip by channel membership, never by name."""
    wanted = set()
    for c in controls:
        for name in CONTROL_CHANNEL_ATTRS:
            ch = opt(c, name)
            if ch is not None:
                wanted.add(h(ch))
    hits = []
    for clip in channels_clips(shot):
        if wanted & set(h(ch) for ch in seq(attr(clip, "channels"))):
            hits.append(clip)
    if len(hits) != 1:
        raise Unreadable("expected one channels clip holding the character's channels, found %d" % len(hits))
    return hits[0]


def body(problems):
    name = text(globals().get("D12_ANIMSET"))
    out = {}
    head = num(sfmApp.GetHeadTimeInSeconds())
    shot = sfmApp.GetShotAtCurrentTime()
    if shot is None:
        raise Unreadable("no shot at the playhead")
    shots = film_clips(sfmApp.GetMovie())
    out["shots"] = [{"id": ident(s), "frame": clip_frame(s), "animation_sets": [ident(a) for a in
                                                                              seq(attr(s, "animationSets"))]}
                    for s in shots]
    out["shot"] = ident(shot)
    sets = seq(attr(shot, "animationSets"))
    match = [a for a in sets if text(a.GetName()) == name]
    if len(match) != 1:
        raise Unreadable("animation set %r not found once; this shot has %s" % (name, [text(a.GetName())
                                                                                for a in sets]))
    animset = match[0]
    controls = seq(attr(animset, "controls"))
    clip = instance_clip(shot, controls)
    out["animation_set"], out["channels_clip"], out["clip_frame"] = ident(animset), ident(clip), clip_frame(clip)
    t_doc = vs.DmeTime_t(head)
    t_shot = shot.ToChildMediaTime(t_doc, False)
    t_chan = clip.ToChildMediaTime(t_shot, False)
    back_shot = clip.FromChildMediaTime(t_chan, False)
    tc = ticks(t_chan)
    out["time"] = {"t_doc": ticks(t_doc), "t_shot": ticks(t_shot), "t_chan": tc, "t_shot_reverse": ticks(back_shot),
                   "t_doc_reverse": ticks(shot.FromChildMediaTime(back_shot, False))}

    nodes, parents = walk_scene(attr(shot, "scene"))
    owners = {}
    for k in sorted(nodes):
        t = opt(nodes[k], "transform")
        if t is not None:
            owners.setdefault(h(t), []).append(k)
    gm = attr(animset, "gameModel")
    if h(gm) not in nodes:
        problems.append("the model is not in the shot's scene")
    out["model"] = {"model_name": field(gm, "modelName"), "state": dag_state(gm, parents)}
    out["model"]["checksum"] = read(lambda: int(gm.GetStudioHdr().checksum)) if hasattr(gm, "GetStudioHdr") else \
        {"status": "UNSUPPORTED", "error": "no studio header getter"}
    out["ancestors"] = []                            # the scene nodes above the model, nearest first
    k, seen = h(gm), set()
    while len(parents.get(k, [])) == 1 and parents[k][0] not in seen:
        k = parents[k][0]
        seen.add(k)
        out["ancestors"].append(dag_state(nodes[k], parents) if has(nodes[k], "transform") else
                                {"dag": ident(nodes[k]), "transform": None})
    if len(parents.get(k, [])) > 1:
        problems.append("a scene node above the model has several parents")

    out["bones"], targets = [], [("model", "rootTransform", out["model"]["state"], attr(gm, "transform"))]
    names = set()
    for t in seq(attr(gm, "bones")):
        m = BONE_NAME_RE.match(text(t.GetName()) or "")
        dags = owners.get(h(t), [])
        if m is None or m.group(2) in names or len(dags) != 1:
            problems.append("bone transform %r is unnamed, repeated or owned by %d scene nodes" % (text(t.GetName()),
                                                                                                  len(dags)))
            continue
        names.add(m.group(2))
        state = dag_state(nodes[dags[0]], parents)
        out["bones"].append({"index": int(m.group(1)), "name": m.group(2), "state": state})
        targets.append(("bone", m.group(2), state, t))

    writers, clips, objects = writer_index(shots)
    out["channels"] = []
    for ch in seq(attr(clip, "channels")):
        try:
            out["channels"].append(channel_record(ch, clips, tc))
        except Exception as exc:
            problems.append("channel %s unreadable: %r" % (text(ch.GetName()), exc))
    listed = set(r["id"]["handle"] for r in out["channels"])
    out["scale_chains"] = []
    for kind, tname, state, t in targets:
        if state["scale"]["status"] != "ABSENT" or any(a == "scale" for a, _ in writers.get(h(t), [])):
            chain = scale_chain(kind, tname, state, t, owners.get(h(t), []), writers, objects)
            out["scale_chains"].append(chain)
            for o in chain["outputs"]:
                for c in [o["channel"]] + [i["channel"] for i in o["inputs"]]:
                    if c not in listed:              # a relevant writer outside the character's own clip
                        listed.add(c)
                        out["channels"].append(channel_record(objects[c], clips, tc))
    out["operators"] = []
    for owner, holder in (("animation_set", animset), ("shot", shot)):
        for op in seq(opt(holder, "operators") or []):
            out["operators"].append({"owner": owner, "id": ident(op)})
    out["rig_nodes"] = [ident(nodes[k]) for k in sorted(nodes) if typ(nodes[k]).startswith("DmeRig")]
    out["controls"] = [ident(c) for c in controls]
    return out


def canonical(value):
    return json.dumps(value, sort_keys=True)


def gaps(out, marker):
    """Required evidence that is missing. An unreadable pair that merely looks equal proves nothing."""
    bad = []

    def need(f, what, also=()):
        if f["status"] != "READ" and f["status"] not in also:
            bad.append("%s is %s" % (what, f["status"]))
    for when in ("session_before", "session_after"):
        s = out[when]
        for k in sorted(s["undo"]):
            need(s["undo"][k], "%s undo %s" % (when, k))
        for k in ("selection", "document_dirty", "timeline_mode"):
            need(s[k], "%s %s" % (when, k))
        if s["timeline_mode"].get("value") != MOTION_EDITOR:
            bad.append("%s: not the Motion Editor" % when)
        if norm(s["document"]) != norm(marker["document"]):
            bad.append("%s: not the scratch session" % when)
    b = out["body"]
    if b is None:
        return bad
    if [out[w]["head_ticks"] for w in ("session_before", "session_after")] != [b["time"]["t_doc"]] * 2:
        bad.append("the playhead differs from the mapped time")
    if b["time"]["t_doc_reverse"] != b["time"]["t_doc"] or b["time"]["t_shot_reverse"] != b["time"]["t_shot"]:
        bad.append("the clip mapping is not reversible")
    for name, st in [("model", b["model"]["state"])] + [(r["name"], r["state"]) for r in b["bones"]]:
        for k in ("local_position", "local_orientation", "world_position", "world_orientation",
                  "has_override_parent", "override_attributes"):
            need(st[k], "%s %s" % (name, k))
        need(st["scale"], "%s scale" % name, ("ABSENT",))
    need(b["model"]["model_name"], "model name")
    for c in b["channels"]:
        for k in BINDING:
            need(c["binding"][k], "channel %s %s" % (c["id"]["name"], k))
        need(c["clock_ticks"], "channel %s clock" % c["id"]["name"])
        if c["log_status"] == "UNREADABLE":
            bad.append("channel %s log is UNREADABLE" % c["id"]["name"])
    return bad


def observe(label, take, marker):
    problems = []
    out = {"format": FORMAT, "label": label, "take": take, "run_id": marker["run_id"], "pid": os.getpid(),
           "observer_sha256": marker["observer_sha256"], "python": sys.version.split()[0],
           "executable": text(sys.executable), "problems": problems, "body": None,
           "loaded_tools": sorted(k for k in list(sys.modules) if "chadchan3d" in k.lower() or "cpm" in k.lower())}
    before, digest_before = session_state(), document_digest()
    second = None
    try:
        out["body"] = body(problems)
        second = body([])
    except Exception as exc:
        problems.append("observation error %r" % (exc,))
        out["traceback"] = text(traceback.format_exc())
    digest_after, after = document_digest(), session_state()
    out["session_before"], out["session_after"] = before, after
    out["digest_before"], out["digest_after"] = digest_before, digest_after
    for u in digest_before["unreadable"]:
        problems.append("digest: unreadable channel %s" % u)
    out["checks"] = {"body_read_twice_identical": second is not None and canonical(out["body"]) == canonical(second),
                     "session_unchanged": before == after, "document_keys_unchanged": digest_before == digest_after}
    for k in sorted(out["checks"]):
        if not out["checks"][k]:
            problems.append("check failed: %s" % k)
    problems.extend(gaps(out, marker)[:50])
    out["complete"] = not problems
    return out


def norm(path):
    return os.path.normcase(os.path.normpath(os.path.abspath(path)))


def load_marker(run):
    with open(os.path.join(run, MARKER), "rb") as f:
        marker = json.loads(f.read().decode("utf-8"))
    if marker.get("format") != MARKER_FORMAT:
        raise RuntimeError("%s is not a D1/D2 run folder" % run)
    with open(globals().get("D12_OBSERVER") or "", "rb") as f:
        digest = hashlib.sha256(f.read()).hexdigest()
    if digest != marker["observer_sha256"]:
        raise RuntimeError("this observer (%s) is not the reviewed one (%s)" % (digest, marker["observer_sha256"]))
    return marker


def summary(d):
    b, s = d["body"] or {}, d["session_after"]
    t = b.get("time") or {}
    by = dict((c["id"]["handle"], c) for c in b.get("channels") or [])
    parts = []
    for c in b.get("scale_chains") or []:
        modes = []
        for o in c["outputs"]:
            for k in [i["channel"] for i in o["inputs"]] + [o["channel"]]:
                r = by.get(k)
                if r is not None:
                    modes.append("%s/%s@%s" % (r["binding"]["mode"].get("value"), r["log_status"],
                                               r["clock_ticks"].get("value")))
        parts.append("%s=%s[%s]" % (c["target"]["name"], c["scale"].get("value", c["scale"]["status"]),
                                    " ".join(modes)))
    return "SUMMARY %s take%d %s editor=%s shot=%s t_doc=%s t_shot=%s t_chan=%s bones=%d selection=%s scales: %s " \
           "problems=%d%s" % (
               d["label"], d["take"], "OK" if d["complete"] else "NOT-OK", s["timeline_mode_name"].get("value"),
               (s["current_shot"] or {}).get("name"), t.get("t_doc"), t.get("t_shot"), t.get("t_chan"),
               len(b.get("bones") or []), s["selection"]["status"], "; ".join(parts) or "none", len(d["problems"]),
               (" first: %s" % d["problems"][0]) if d["problems"] else "")


def next_take(run, label):
    """The planned order, two takes each. Refuses an extra, repeated or skipped take, and any take after a bad one."""
    folder = os.path.join(run, "observations")
    names = ["%s.take%d.json" % (x, n) for x in PLAN for n in (1, 2)]
    done = os.listdir(folder)
    if sorted(done) != sorted(names[:len(done)]):
        raise RuntimeError("REFUSED: the observations folder does not follow the plan. Nothing was written.")
    if done:
        with open(os.path.join(folder, names[len(done) - 1]), "rb") as f:
            if json.loads(f.read().decode("utf-8")).get("complete") is not True:
                raise RuntimeError("REFUSED: the previous take was NOT-OK; this run is over. Nothing was written.")
    expected = names[len(done)] if len(done) < len(names) else "none"
    if not expected.startswith("%s.take" % label):
        raise RuntimeError("REFUSED: the next planned file is %s. Nothing was written." % expected)
    return len(done) % 2 + 1, os.path.join(folder, expected)


def main():
    run, label = globals().get("D12_RUN"), globals().get("D12_LABEL")
    if not run or label not in PLAN or not globals().get("D12_ANIMSET"):
        raise RuntimeError("Set D12_RUN, D12_OBSERVER, D12_ANIMSET and a planned D12_LABEL (see the procedure).")
    marker = load_marker(run)
    evidence = os.path.join(run, "evidence")
    if os.path.lexists(os.path.join(run, "STOP.json")) or os.path.lexists(os.path.join(evidence, "checkpoint_3.json")) \
            or not os.path.isfile(os.path.join(evidence, "checkpoint_2.json")):
        raise RuntimeError("REFUSED: the run was stopped, or checkpoint 2 has not passed. Nothing was written.")
    if not document_path() or norm(document_path()) != norm(marker["document"]):
        raise RuntimeError("REFUSED: the open document is not this run's scratch session. Nothing was written.")
    take, path = next_take(run, label)
    data = observe(label, take, marker)
    payload = json.dumps(data, indent=1, sort_keys=True).encode("utf-8")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0))
    with os.fdopen(fd, "wb") as f:
        f.write(payload)
    line = summary(data)
    print(line.encode("ascii", "replace") if sys.version_info[0] == 2 else line)


main()
