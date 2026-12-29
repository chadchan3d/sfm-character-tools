# -*- coding: ascii -*-
"""Offline D1/D2 analysis (Python 3 or 2.7; SFM closed). Reads the raw observations; writes nothing unless given --out.

usage: python -I analyze_d1d2.py <run folder> [--out <new json file>]

It judges the evidence against the Astra review, section 3. It never recommends a clock exemption or a gate change:
a favourable result supports designing the observed case only.
"""
from __future__ import print_function

import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import skeletal_math as M  # noqa: E402

FORMAT = "D1D2-analysis-v1"
POSITION_LIMIT, ANGLE_LIMIT = 0.001, 0.01            # Astra, inclusive; never multiplied by a scale
LERP_ULPS = 1                                        # float32 steps, expression arithmetic only (Owner decision)
MAX_SCALE, MAX_CUMULATIVE = 1.0e3, 1.0e6
MIN_MOVE, MIN_TURN = 1.0, 5.0                        # the fixture must be visibly moved and turned to be informative
SCALED_BONES = ("bip_upperArm_L", "bip_hand_L")      # the internal bone and its descendant
LIMB = ("bip_upperArm_L", "bip_lowerArm_L", "bip_hand_L")
TARGETS = ("rootTransform",) + SCALED_BONES
CHALLENGED = TARGETS[:2]                             # the timing challenge edits the model and the upper arm
STATIC = ("MODEL-T1", "COMB-T1")
BONES = 72                                           # the pinned Engineer
MOTION_EDITOR = 2
# The two output shapes SFM itself has been seen to make: (mode, keys per layer). Mode 1 is Pass.
KNOWN_OUTPUTS = ((1, [0]), (3, [0]))
PLAN = ("BASE-T1", "REF-T1", "FRESH-T1", "MODEL-T1", "MODEL-T2", "MODEL-T1R", "COMB-T1", "COMB-T2", "COMB-T1R",
        "KEYED-T2", "KEYED-T1", "KEYED-T2R")
RETURNS = (("MODEL-T1", "MODEL-T2", "MODEL-T1R"), ("COMB-T1", "COMB-T2", "COMB-T1R"),
           ("KEYED-T2", "KEYED-T1", "KEYED-T2R"))
EDITS = (("FRESH-T1", "MODEL-T1", TARGETS[:1]), ("MODEL-T1R", "COMB-T1", SCALED_BONES))      # head left still
REPEATS = (("REF-T1", ("FRESH-T1",)), ("MODEL-T1", ("MODEL-T2", "MODEL-T1R")), ("COMB-T1", ("COMB-T2", "COMB-T1R")))
SAME_KEYS = (("MODEL-T1", "MODEL-T2", "MODEL-T1R"), ("COMB-T1", "COMB-T2", "COMB-T1R"),
             ("KEYED-T2", "KEYED-T1", "KEYED-T2R"))  # only the playhead moved, so no key may differ
AT_T1 = ("BASE-T1", "REF-T1", "FRESH-T1", "MODEL-T1", "MODEL-T1R", "COMB-T1", "COMB-T1R", "KEYED-T1")
AT_T2 = ("MODEL-T2", "COMB-T2", "KEYED-T2", "KEYED-T2R")
KNOWN_OPERATORS = ("DmeExpressionOperator", "DmeGlobalFlexControllerOperator", "DmeChannel")


UNDO = {"enabled": "flag", "can_undo": "flag", "can_redo": "flag", "undo_desc": "text", "redo_desc": "text",
        "item_count": "count"}
CHECKS = ("body_read_twice_identical", "document_keys_unchanged", "session_unchanged")
SHA256_RE = re.compile(r"^[0-9a-f]{64}\Z")


class Bad(Exception):
    pass


def value(f, what):
    if not isinstance(f, dict) or f.get("status") != "READ":
        raise Bad("%s is %s" % (what, (f or {}).get("status")))
    return f["value"]


def vector(f, n, what):
    v = value(f, what)
    if not isinstance(v, list) or len(v) != n or not all(is_a("number", x) for x in v):
        raise Bad("%s is not %d finite numbers" % (what, n))
    return v


def is_a(kind, v):
    """Is v a present, valid value of this kind? None never is."""
    whole = isinstance(v, int) and not isinstance(v, bool)
    if kind == "flag":                               # the native binding may answer with 0 or 1
        return isinstance(v, bool) or (whole and v in (0, 1))
    if kind == "int":
        return whole
    if kind == "count":
        return whole and v >= 0
    if kind == "number":
        return (whole or isinstance(v, float)) and abs(v) < float("inf")      # false for NaN as well
    if kind == "text":
        return isinstance(v, type(u""))
    if kind == "name":
        return isinstance(v, type(u"")) and bool(v)
    if kind == "sha256":
        return isinstance(v, type(u"")) and SHA256_RE.match(v) is not None
    if kind == "ident":
        return isinstance(v, dict) and is_a("int", v.get("handle")) and is_a("name", v.get("type"))
    if kind == "idents":
        return isinstance(v, list) and all(is_a("ident", x) for x in v)
    raise ValueError(kind)


def is_read(kind, f):
    """Is f a field that was READ and holds a valid value of this kind?"""
    return isinstance(f, dict) and f.get("status") == "READ" and is_a(kind, f.get("value"))


def scale_of(f, what):
    if f.get("status") == "ABSENT":
        return 1.0
    v = value(f, what)
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0.0 < v < MAX_SCALE:
        raise Bad("%s has an unsupported scale %r" % (what, v))
    return float(v)


def skeleton(obs):
    """Bones parents-first with local, world and scale; refuses a wrapper, override parent or unknown parent."""
    b = obs["body"]
    gm = b["model"]["state"]
    dag = {gm["dag"]["handle"]: None}
    for r in b["bones"]:
        dag[r["state"]["dag"]["handle"]] = r["name"]

    def node(st, name):
        has = st["has_override_parent"]
        attrs = st["override_attributes"]
        if has["status"] != "READ" or attrs["status"] != "READ":
            raise Bad("%s: the override evidence is unreadable" % name)
        if has["value"] is not False or any((f.get("status") != "READ" or f["value"] is not None)
                                            for n, f in attrs["value"].items() if n.lower() == "overrideparent"):
            raise Bad("%s has an override parent, or one cannot be excluded" % name)
        return {"p": vector(st["local_position"], 3, name + " local position"),
                "q": vector(st["local_orientation"], 4, name + " local orientation"),
                "s": scale_of(st["scale"], name), "P": vector(st["world_position"], 3, name + " world position"),
                "Q": vector(st["world_orientation"], 4, name + " world orientation")}
    model = node(gm, "model")
    rows = {}
    for r in b["bones"]:
        parents = r["state"]["parent_dags"]
        if len(parents) != 1 or parents[0] not in dag:
            raise Bad("bone %s has a wrapper or an unknown parent" % r["name"])
        rows[r["name"]] = dict(node(r["state"], r["name"]), parent=dag[parents[0]])
    order, left = [], dict(rows)
    while left:
        ready = sorted(n for n in left if left[n]["parent"] is None or left[n]["parent"] in order)
        if not ready:
            raise Bad("the bone hierarchy has a cycle")
        for n in ready:
            order.append(n)
            del left[n]
    roots = [n for n in order if rows[n]["parent"] is None]
    if len(roots) != 1:
        raise Bad("%d anatomical roots lie directly under the model" % len(roots))
    S = {None: model["s"]}
    for n in order:
        S[n] = S[rows[n]["parent"]] * rows[n]["s"]
        if not 0.0 < S[n] < MAX_CUMULATIVE:
            raise Bad("bone %s has an unsupported cumulative scale" % n)
    for a in b["ancestors"]:
        if a["transform"] is not None and scale_of(a["scale"], "a scene node above the model") != 1.0:
            raise Bad("a scene node above the model is scaled")
    if b["rig_nodes"]:
        raise Bad("a rig is present: %s" % b["rig_nodes"])
    unknown = [o["id"] for o in b["operators"] if o["id"]["type"] not in KNOWN_OPERATORS]
    if unknown:
        raise Bad("unsupported operators: %s" % unknown[:5])
    if not b["ancestors"] or b["ancestors"][0]["transform"] is None:
        raise Bad("the scene node above the model has no readable transform")
    up = node(b["ancestors"][0], "the scene node above the model")
    placed = M.compose((up["P"], up["Q"], 1.0), (model["p"], model["q"], model["s"]))
    if M.distance(placed[0], model["P"]) > POSITION_LIMIT or M.angle_deg(placed[1], model["Q"]) > ANGLE_LIMIT:
        raise Bad("the model's world placement does not follow from the scene node above it")
    return {"model": model, "bones": rows, "order": order, "root": roots[0], "S": S}


class Worst(object):
    """Maximum residual with its bone and component."""

    def __init__(self):
        self.pos, self.ang = (0.0, None, None), (0.0, None)

    def add(self, name, P, observed_P, angle):
        d = M.distance(P, observed_P)
        if d > self.pos[0] or self.pos[1] is None:
            c = max(range(3), key=lambda i: abs(P[i] - observed_P[i]))
            self.pos = (d, name, "xyz"[c])
        if angle > self.ang[0] or self.ang[1] is None:
            self.ang = (angle, name)

    def row(self):
        return {"position": {"max": self.pos[0], "bone": self.pos[1], "component": self.pos[2], "units": "SFM units"},
                "orientation": {"max": self.ang[0], "bone": self.ang[1], "units": "degrees"},
                "within_limits": self.pos[0] <= POSITION_LIMIT and self.ang[0] <= ANGLE_LIMIT}


def residuals(sk, locals_from=None):
    """Edge by edge from observed parents; propagated from the model; from every partial boundary. Both routes."""
    src = (locals_from or sk)["bones"]
    bones, S = sk["bones"], sk["S"]
    out = dict((k, Worst()) for k in ("edge_quaternion", "edge_matrix", "model_quaternion", "model_matrix",
                                      "boundary_quaternion"))
    gap = 0.0
    m = sk["model"]
    fa, fb = {None: (m["P"], m["Q"], m["s"])}, {None: M.matrix(m["P"], m["Q"], m["s"])}
    for n in sk["order"]:
        b, parent = bones[n], bones[n]["parent"]
        local = (src[n]["p"], src[n]["q"], b["s"])
        seen = m if parent is None else bones[parent]
        a = M.compose((seen["P"], seen["Q"], S[parent]), local)
        out["edge_quaternion"].add(n, a[0], b["P"], M.angle_deg(a[1], b["Q"]))
        e = M.mmul(M.matrix(seen["P"], seen["Q"], S[parent]), M.matrix(*local))
        out["edge_matrix"].add(n, M.matrix_position(e), b["P"], M.matrix_angle_deg(e, b["Q"]))
        fa[n] = M.compose(fa[parent], local)
        fb[n] = M.mmul(fb[parent], M.matrix(*local))
        out["model_quaternion"].add(n, fa[n][0], b["P"], M.angle_deg(fa[n][1], b["Q"]))
        out["model_matrix"].add(n, M.matrix_position(fb[n]), b["P"], M.matrix_angle_deg(fb[n], b["Q"]))
        gap = max(gap, M.distance(fa[n][0], M.matrix_position(fb[n])), M.matrix_angle_deg(fb[n], fa[n][1]),
                  abs(M.matrix_scale(fb[n]) / fa[n][2] - 1.0))
    for start in sk["order"]:                        # every bone in turn as an observed partial boundary
        frame = {start: (bones[start]["P"], bones[start]["Q"], S[start])}
        for n in sk["order"]:
            if bones[n]["parent"] in frame:
                frame[n] = M.compose(frame[bones[n]["parent"]], (src[n]["p"], src[n]["q"], bones[n]["s"]))
                out["boundary_quaternion"].add("%s from %s" % (n, start), frame[n][0], bones[n]["P"],
                                               M.angle_deg(frame[n][1], bones[n]["Q"]))
    rows = dict((k, w.row()) for k, w in out.items())
    rows["route_disagreement"] = gap
    return rows


def alternatives(sk):
    """Wrong compositions, edge by edge from observed parents. Each that differs from the hypothesis for this case
    must miss the limit on at least one edge; otherwise the evidence cannot tell them apart."""
    bones, S, m = sk["bones"], sk["S"], sk["model"]
    own = dict((n, bones[n]["s"]) for n in bones)
    own[None] = m["s"]
    forms = {"scale_omitted": lambda n, p: 1.0,
             "model_scale_omitted": lambda n, p: S[p] / m["s"],
             "model_scale_doubled": lambda n, p: S[p] * m["s"],
             "parent_scale_only_not_cumulative": lambda n, p: own[p],
             "own_scale_on_own_offset": lambda n, p: S[n],
             "bone_scale_omitted": lambda n, p: m["s"]}
    out = {}
    for name in sorted(forms):
        worst, edges, differs = (0.0, None), 0, False
        for n in sk["order"]:
            b, p = bones[n], bones[n]["parent"]
            f = forms[name](n, p)
            differs = differs or abs(f - S[p]) > 1e-9
            seen = m if p is None else bones[p]
            d = M.distance(M.compose((seen["P"], seen["Q"], f), (b["p"], b["q"], 1.0))[0], b["P"])
            edges += d > POSITION_LIMIT
            worst = max(worst, (d, n), key=lambda x: x[0])
        out[name] = {"applicable": differs, "failing_edges": edges, "max": worst[0], "bone": worst[1],
                     "rejected": edges > 0}
    return out


# --- D1 ----------------------------------------------------------------------------------------------------------

def number(f):
    v = f.get("value") if isinstance(f, dict) and f.get("status") == "READ" else None
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def shape(ch):
    return {"mode": ch["binding"]["mode"].get("value"), "log": ch["log_status"],
            "keys": [x["key_count"] for x in ch["layers"] or []]}


def handle(f):
    return (f.get("value") or {}).get("handle") if f.get("status") == "READ" else None


def chain_report(obs, chain):
    """One transform's scale path. "structure" = unknown, incomplete or unreadable (inconclusive); "evaluation" and
    "clock" = a known path whose readable value or clock disagrees (investigate)."""
    b, tc = obs["body"], obs["body"]["time"]["t_chan"]
    by = dict((c["id"]["handle"], c) for c in b["channels"])
    clip, animset = b["channels_clip"]["handle"], b["animation_set"]["handle"]
    r = {"structure": [], "evaluation": [], "clock": [], "shape": None, "values": {}, "chain": None}
    bad = r["structure"].append

    def channel(k, ends, what):
        c = by.get(k)
        if c is None:
            raise Bad("%s has no record" % what)
        f = c["binding"]
        if any(x["status"] != "READ" for x in f.values()):
            bad("%s: a binding field is unreadable" % what)
        if (handle(f["fromElement"]), f["fromAttribute"].get("value"), handle(f["toElement"]),
                f["toAttribute"].get("value")) != ends:
            bad("%s: unexpected endpoints" % what)
        if (f["fromIndex"].get("value"), f["toIndex"].get("value")) != (0, 0):
            bad("%s: endpoint indices are not 0" % what)
        if [x["clip"] for x in c["clips"]] != [clip]:
            bad("%s: not registered exactly once, in the character's clip" % what)
        clock = number(c["clock_ticks"])
        if clock is None:
            bad("%s: clock unreadable" % what)
        elif clock != tc:
            r["clock"].append({"channel": what, "clock": c["clock_ticks"]["value"], "t_chan": tc})
        return c

    def refs(record, expected, what, optional=()):
        """Every reader must be an expected owner: (owner handle, attribute), each exactly once. optional = (owner
        type, attribute) allowed at most once."""
        if record is None or record["status"] != "READ":
            return bad("%s: references unreadable" % what)
        left = list(expected)
        spare = list(optional)
        for x in record["value"]:
            if (x["owner"]["handle"], x["attribute"]) in left:
                left.remove((x["owner"]["handle"], x["attribute"]))
            elif (x["owner"]["type"], x["attribute"]) in spare:
                spare.remove((x["owner"]["type"], x["attribute"]))
            else:
                bad("%s: unexplained reader %s.%s" % (what, x["owner"]["type"], x["attribute"]))
        for e in left:
            bad("%s: expected reference %s is missing" % (what, e))

    # the target: the very transform of the named bone or model
    name, t = chain["target"]["name"], chain["transform"]["handle"]
    state = b["model"]["state"] if name == TARGETS[0] else dict((x["name"], x["state"]) for x in b["bones"]).get(name)
    if state is None or state["transform"]["handle"] != t or state["scale"] != chain["scale"]:
        bad("the chain is not that of %s's transform" % name)
    if len(chain["dag_owners"]) != 1 or state is None or chain["dag_owners"] != [state["dag"]["handle"]]:
        bad("the transform is not owned by exactly its own scene node")
    if len(chain["outputs"]) != 1:
        bad("%d channels write the scale" % len(chain["outputs"]))
        return r
    o = chain["outputs"][0]
    if (o["source"] or {}).get("type") != "DmeExpressionOperator":
        bad("the scale is not written by an expression (%s)" % (o["source"],))
        return r
    if len(o["inputs"]) != 1 or o["inputs"][0]["control"] is None or o["inputs"][0]["to_attribute"] != "value":
        bad("the expression does not have exactly one control input")
        return r
    i = o["inputs"][0]
    ex, ctl = o["source"]["handle"], i["control"]["handle"]
    r["chain"] = [ctl, i["channel"], ex, o["channel"], t]
    try:
        out_ch = channel(o["channel"], (ex, "result", t, "scale"), "output channel")
        in_ch = channel(i["channel"], (ctl, "value", ex, "value"), "input channel")
    except Bad as exc:
        bad(str(exc))
        return r

    # membership and every reader
    if [x["owner"] for x in b["operators"] if x["id"]["handle"] == ex] != ["animation_set"]:
        bad("the expression is not registered exactly once in the character's operators")
    if [x["handle"] for x in b["controls"]].count(ctl) != 1:
        bad("the control is not registered exactly once in the character's controls")
    if i["control_writers"] != []:
        bad("something writes the control (feedback), or its writers are unknown")
    motion = []
    for attribute, source in (("position", "valuePosition"), ("orientation", "valueOrientation")):
        hits = [c for c in b["channels"] if handle(c["binding"]["toElement"]) == t
                and c["binding"]["toAttribute"].get("value") == attribute]
        if len(hits) != 1 or [x["clip"] for x in hits[0]["clips"]] != [clip] or (
                hits[0]["binding"]["fromElement"].get("value") or {}).get("type") != "DmeTransformControl" or \
                hits[0]["binding"]["fromAttribute"].get("value") != source:
            bad("the transform's own %s channel is not the ordinary one" % attribute)
        motion += [(c["id"]["handle"], "toElement") for c in hits]
    owned = [(state["dag"]["handle"], "transform")] if state else []
    if name != TARGETS[0]:
        owned.append((b["model"]["state"]["dag"]["handle"], "bones"))
    refs(chain["transform_references"], owned + motion + [(o["channel"], "toElement")], "transform")
    refs(o["source_references"], [(o["channel"], "fromElement"), (i["channel"], "toElement"),
                                  (animset, "operators")], "expression")
    refs(o["channel_references"], [(clip, "channels")], "output channel")
    refs(i["channel_references"], [(clip, "channels"), (ctl, "channel")], "input channel")
    refs(i["control_references"], [(i["channel"], "fromElement"), (animset, "controls")], "control",
         (("DmeControlGroup", "controls"),))

    # modes and logs
    r["shape"] = {"input": shape(in_ch), "output": shape(out_ch)}
    if r["shape"]["input"]["mode"] != 3 or in_ch["log_status"] != "KEYED" or len(in_ch["layers"]) != 1:
        bad("the input channel is not a keyed, single-layer, mode 3 channel: %s" % r["shape"]["input"])
        return r
    if (r["shape"]["output"]["mode"], r["shape"]["output"]["keys"]) not in KNOWN_OUTPUTS:
        bad("unknown output channel shape: %s" % r["shape"]["output"])
    for c, what in ((in_ch, "input"), (out_ch, "output")):
        if (c["log"] or {}).get("type") != "DmeFloatLog" or [x["id"]["type"] for x in c["layers"] or []] != [
                "DmeFloatLogLayer"]:
            bad("the %s log is not a one-layer float log" % what)
    layer = in_ch["layers"][0]
    if layer["keys"] is None or len(layer["keys"]) != layer["key_count"] or any(
            isinstance(k[1], bool) or not isinstance(k[1], float) for k in layer["keys"]):
        bad("the input keys are not readable floats")
        return r

    ordinary = [c for c in b["channels"] if c["binding"]["toAttribute"].get("value") in ("position", "orientation")]
    if any(number(c["clock_ticks"]) is None for c in ordinary):
        bad("an ordinary transform channel's clock is unreadable")
    off = [c["id"]["name"] for c in ordinary if c["clock_ticks"].get("value") != tc]
    r["ordinary_transform_clocks"] = {"channels": len(ordinary), "differing": len(off), "first": off[:3]}

    a = o["source_attributes"]
    v = {"lo": number(a.get("lo")), "hi": number(a.get("hi")), "expression_input": number(a.get("value")),
         "expression_result": number(a.get("result")), "control": number(i["control_attributes"].get("value")),
         "physical": number(chain["scale"]), "input_at_mapped": number(in_ch["value_at_mapped"]),
         "input_at_clock": number(in_ch["value_at_clock"])}
    missing = sorted(k for k in v if v[k] is None)
    v["expression_text"] = a.get("expr", {}).get("value")
    r["values"] = v
    if missing or v["expression_text"] != "lerp(value, lo, hi)":
        bad("unreadable values or an unsupported expression: %s %r" % (missing, v["expression_text"]))
        return r
    # the sampled value must agree with the raw keys wherever they determine it exactly
    at = layer["key_index_at_mapped"]
    if layer["key_count"] == 1 or at is not None:
        if v["input_at_mapped"] != layer["keys"][at or 0][1]:
            bad("the authored value contradicts its own key")
    say = r["evaluation"].append
    near = dict((k, v[k] == v["expression_input"]) for k in ("input_at_mapped", "input_at_clock"))      # a copy: exact
    r["input_follows"] = "both" if all(near.values()) else "mapped" if near["input_at_mapped"] else \
        "clock" if near["input_at_clock"] else "neither"
    if not near["input_at_mapped"]:
        say("stale input: the expression holds %r, the authored value at the mapped tick is %r" % (
            v["expression_input"], v["input_at_mapped"]))
    want = M.f32(v["lo"] + (v["hi"] - v["lo"]) * v["expression_input"])
    r["result_ulps"] = M.ulps32(want, v["expression_result"])
    if r["result_ulps"] > LERP_ULPS:
        say("stale result: %r, expected %r" % (v["expression_result"], want))
    if v["physical"] != v["expression_result"]:
        say("stale physical scale: %r, the expression result is %r" % (v["physical"], v["expression_result"]))
    return r


def verdict(rows):
    if any(r["structure"] for r in rows):
        return "INCONCLUSIVE"
    return "INVESTIGATE" if any(r["evaluation"] or r["clock"] or r["ordinary_transform_clocks"]["differing"]
                                for r in rows) else "CONSISTENT"


def chain_targets(obs):
    """The transforms whose scale something writes, by name."""
    return sorted(c["target"]["name"] for c in obs["body"]["scale_chains"] if c["outputs"])


def planned_targets(label):
    return sorted(TARGETS) if PLAN.index(label) >= PLAN.index("FRESH-T1") else []


def analyze_d1(obs):
    out = {"targets": {}, "returns": [], "edits": [], "problems": [], "findings": []}
    no, find = out["problems"].append, out["findings"].append
    rows = dict((n, {}) for n in TARGETS)
    for label in PLAN:
        if label not in obs:
            no("%s has no usable observation" % label)
            continue
        found = [c for c in obs[label]["body"]["scale_chains"] if c["outputs"]]
        if chain_targets(obs[label]) != planned_targets(label):
            no("%s: scale chains on %s, not on exactly the planned transforms" % (label, chain_targets(obs[label])))
        for c in found:
            if c["target"]["name"] in rows:
                rows[c["target"]["name"]][label] = chain_report(obs[label], c)
    for name in TARGETS:
        groups = {}
        for label, r in rows[name].items():
            groups.setdefault(json.dumps(r["shape"], sort_keys=True), []).append(label)
        if len(set(json.dumps(r["chain"]) for r in rows[name].values())) > 1:
            no("%s: the chain's elements changed during the run" % name)
        out["targets"][name] = {"verdict": verdict(list(rows[name].values())) if rows[name] else "INCONCLUSIVE",
                                "observations": rows[name],
                                "shapes": [{"shape": json.loads(k), "labels": sorted(v), "verdict": verdict(
                                    [rows[name][x] for x in v])} for k, v in sorted(groups.items())]}

    def val(label, name, key):
        return rows[name].get(label, {"values": {}})["values"].get(key)
    for name in TARGETS:
        for labels in RETURNS:
            au, ph = [[val(x, name, k) for x in labels] for k in ("input_at_mapped", "physical")]
            if None in au + ph:
                no("%s: %s cannot be compared" % (name, ", ".join(labels)))
                continue
            row = {"target": name, "labels": list(labels), "authored": au, "physical": ph, "returned": ph[0] == ph[2],
                   "distinguishable": au[0] != au[1] and ph[0] != ph[1]}
            out["returns"].append(row)
            challenge = labels[0].startswith("KEYED") and name in CHALLENGED
            if au[0] != au[2]:
                no("%s: the authored value at %s is not that of %s" % (name, labels[2], labels[0]))
            elif not row["returned"]:
                find("%s: the physical scale at %s does not reproduce %s" % (name, labels[2], labels[0]))
            if challenge and au[0] == au[1]:
                no("%s: the timing challenge never showed two different authored values" % name)
            elif challenge and ph[0] == ph[1]:
                find("%s: the physical scale did not follow the timing challenge" % name)
            elif not challenge and au[0] != au[1]:
                no("%s: a value meant to be constant differs between %s and %s" % (name, labels[0], labels[1]))
        if val("KEYED-T1", name, "input_at_mapped") != val("COMB-T1", name, "input_at_mapped"):
            no("%s: the timing challenge also changed T1, which must lie outside the time selection" % name)
    for before, after, intended in EDITS:
        if before in obs and after in obs:
            still = obs[before]["session_after"]["head_ticks"] == obs[after]["session_after"]["head_ticks"]
            changed = [n for n in TARGETS if val(before, n, "input_at_mapped") != val(after, n, "input_at_mapped")]
            out["edits"].append({"labels": [before, after], "head_still": still, "changed": changed})
            if not still or sorted(changed) != sorted(intended):
                no("%s to %s is not the planned edit at a fixed head (changed: %s)" % (before, after, changed))
    # Pass is claimed only for a mode 1 OUTPUT of a known shape, and separately for one that met the challenge
    passes = dict((n, sorted(x for x, r in rows[n].items() if r["shape"] and r["shape"]["output"]["mode"] == 1
                             and not r["structure"])) for n in TARGETS)
    out["pass_outputs"] = {
        "observed": [n for n in TARGETS if passes[n]],
        "timing_challenged": [n for n in CHALLENGED if set(RETURNS[2]) <= set(passes[n]) and any(
            r["target"] == n and r["labels"] == list(RETURNS[2]) and r["distinguishable"] for r in out["returns"])]}
    out["mode_1"] = "NOT OBSERVED as an output: that branch remains untested" if not out["pass_outputs"]["observed"] \
        else "observed as an output; timing-challenged on: %s" % (
            ", ".join(out["pass_outputs"]["timing_challenged"]) or "none, so its timing remains untested")
    states = [t["verdict"] for t in out["targets"].values()]
    out["verdict"] = "INCONCLUSIVE" if out["problems"] or "INCONCLUSIVE" in states else (
        "INVESTIGATE" if out["findings"] or "INVESTIGATE" in states else "CONSISTENT")
    return out


# --- D2 ----------------------------------------------------------------------------------------------------------

def same_locals(a, b):
    """Bones (and the model) whose local position or orientation is not exactly equal."""
    out = [] if (a["model"]["p"], a["model"]["q"]) == (b["model"]["p"], b["model"]["q"]) else ["model"]
    return out + [n for n in a["order"] if (a["bones"][n]["p"], a["bones"][n]["q"]) !=
                  (b["bones"][n]["p"], b["bones"][n]["q"])]


def scales(s):
    return (s["model"]["s"], dict((n, s["bones"][n]["s"]) for n in s["order"] if s["bones"][n]["s"] != 1.0))


def within(rows):
    return dict((k, w["within_limits"]) for k, w in rows.items() if k != "route_disagreement")


def analyze_d2(obs, d1=None):
    out = {"repeats": {}, "cases": {}, "inconclusive": [], "failed": [], "drift": [], "fixture": {}, "other_observations": {}}
    no = out["inconclusive"].append
    sk = {}
    for label in PLAN:
        if label in obs:
            try:
                sk[label] = skeleton(obs[label])
            except Bad as exc:
                no("%s: %s" % (label, exc))
    static = PLAN[:PLAN.index("KEYED-T2")]
    for label in static:
        if label not in sk:
            no("%s is missing or unusable" % label)
    if any(x not in sk for x in static):
        out["verdict"] = "INCONCLUSIVE"
        return out
    base, ref = sk["BASE-T1"], sk["REF-T1"]
    root, limb = ref["root"], [n for n in LIMB if n in ref["bones"]]
    moved = {"model_moved": M.distance(ref["model"]["p"], base["model"]["p"]),
             "model_turned": M.angle_deg(ref["model"]["q"], base["model"]["q"]),
             "root_moved": M.distance(ref["bones"][root]["p"], base["bones"][root]["p"]),
             "limb_turned": max([0.0] + [M.angle_deg(ref["bones"][n]["q"], base["bones"][n]["q"]) for n in limb])}
    out["fixture"] = moved
    for k, least in (("model_moved", MIN_MOVE), ("root_moved", MIN_MOVE), ("model_turned", MIN_TURN),
                     ("limb_turned", MIN_TURN)):
        if not moved[k] >= least:
            no("fixture: %s is only %.4g" % (k, moved[k]))
    for label in ("BASE-T1", "REF-T1", "FRESH-T1"):
        if scales(sk[label]) != (1.0, {}):
            no("%s is not unscaled" % label)
    if sk["COMB-T1"]["model"]["s"] != sk["MODEL-T1"]["model"]["s"]:
        no("the model scale differs between MODEL-T1 and COMB-T1")
    # the scale controls must have worked; a clock that merely differs may coexist with valid geometry
    targets = (d1 or analyze_d1(obs))["targets"]
    for label in PLAN[PLAN.index("FRESH-T1"):PLAN.index("KEYED-T2")]:
        for name in TARGETS:
            r = targets[name]["observations"].get(label)
            if r is None or r["structure"] or r["evaluation"]:
                no("%s: the scale control of %s is not verified" % (label, name))
    # structure across the static observations; the keyed challenge is not part of D2
    for label in static:
        if chain_targets(obs[label]) != planned_targets(label):
            no("%s: scale chains are not on exactly the planned transforms" % label)
    for name in TARGETS:
        chains = [targets[name]["observations"][x]["chain"] for x in static if x in targets[name]["observations"]]
        if any(x is None or x != chains[0] for x in chains):
            no("%s: the scale chain's elements changed during the static observations" % name)
    # the model must stand where REF left it: same scene nodes above it, same world placement
    above = dict((x, [[a["dag"], a["transform"]] for a in obs[x]["body"]["ancestors"]]) for x in static)
    for label in static[static.index("REF-T1") + 1:]:
        if above[label] != above["REF-T1"]:
            no("%s: a scene node above the model is not that of REF-T1" % label)
        m = sk[label]["model"]
        gap, turn = M.distance(m["P"], ref["model"]["P"]), M.angle_deg(m["Q"], ref["model"]["Q"])
        if not (gap <= POSITION_LIMIT and turn <= ANGLE_LIMIT):
            no("%s: the model's world placement differs from REF-T1 by %.6g units, %.6g degrees" % (label, gap, turn))
    want = {"MODEL-T1": (), "COMB-T1": SCALED_BONES}
    for label in ("REF-T1",) + STATIC:
        s = sk[label]
        row = {"model_scale": s["model"]["s"], "bone_scales": dict((n, s["bones"][n]["s"]) for n in s["order"]
                                                                   if s["bones"][n]["s"] != 1.0),
               "max_cumulative": max(s["S"].values()), "own_locals": residuals(s)}
        if label != "REF-T1":
            if obs[label]["body"]["time"] != obs["REF-T1"]["body"]["time"]:
                no("%s: a different time from the reference" % label)
            changed = same_locals(ref, s)
            if changed:
                no("%s: local inputs changed silently: %s" % (label, changed[:5]))
            if s["model"]["s"] == 1.0 or sorted(row["bone_scales"]) != sorted(want[label]):
                no("%s: unexpected scales: model %r, bones %s" % (label, s["model"]["s"], row["bone_scales"]))
            row["predicted_from_reference"] = residuals(s, ref)
            row["largest_move_from_reference"] = max(M.distance(s["bones"][n]["P"], ref["bones"][n]["P"])
                                                     for n in s["order"])
            row["alternatives"] = alternatives(s)
            for name, alt in sorted(row["alternatives"].items()):
                if alt["applicable"] and not alt["rejected"]:
                    no("%s: the evidence cannot reject %s" % (label, name))
        for key in ("own_locals", "predicted_from_reference"):
            for route, w in sorted(row.get(key, {}).items()):
                if route == "route_disagreement":
                    if w > 1e-6:
                        no("%s: the two offline routes disagree by %g" % (label, w))
                elif not w["within_limits"]:
                    (out["failed"] if route.startswith("edge") else out["drift"]).append("%s %s %s" % (label, key,
                                                                                                       route))
        out["cases"][label] = row
    for primary, others in REPEATS:                  # each static state again, elsewhere in time or after the return
        p = sk[primary]
        for label in others:
            s = sk[label]
            changed = same_locals(ref, s)
            if changed:
                no("%s: local inputs changed silently: %s" % (label, changed[:5]))
            if scales(s) != scales(p):
                no("%s: its scales contradict %s" % (label, primary))
            w = Worst()
            w.add("model", s["model"]["P"], p["model"]["P"], M.angle_deg(s["model"]["Q"], p["model"]["Q"]))
            for n in s["order"]:
                w.add(n, s["bones"][n]["P"], p["bones"][n]["P"], M.angle_deg(s["bones"][n]["Q"], p["bones"][n]["Q"]))
            own = residuals(s)
            out["repeats"][label] = {"of": primary, "difference": w.row(), "own_locals": own}
            if not w.row()["within_limits"]:
                no("%s: its world transforms contradict %s" % (label, primary))
            if within(own) != within(out["cases"][primary]["own_locals"]):
                no("%s: its residuals contradict %s" % (label, primary))
    for label in ("KEYED-T2", "KEYED-T1", "KEYED-T2R"):              # reported only: never qualifies animated scaling
        if label not in sk:
            continue
        w = residuals(sk[label])
        out["other_observations"][label] = dict((k, w[k]) for k in ("edge_quaternion", "model_quaternion"))
    out["verdict"] = "INCONCLUSIVE" if out["inconclusive"] else "FAIL" if out["failed"] else \
        "INVESTIGATE-DRIFT" if out["drift"] else "PASS"
    return out


# --- evidence admission ------------------------------------------------------------------------------------------

def norm(path):
    return os.path.normcase(os.path.normpath(path or ""))


def take_problems(d, marker):
    """One take on its own: complete, from this run, readable safety evidence, nothing changed while reading."""
    out = ["the observer reported: %s" % p for p in d["problems"][:3]]
    say = out.append
    if d["complete"] is not True or d["problems"] != [] or sorted(d["checks"]) != sorted(CHECKS) or not all(
            v is True for v in d["checks"].values()):
        say("incomplete")
    if not is_a("count", d["pid"]) or not is_a("name", d["run_id"]) or not is_a("sha256", d["observer_sha256"]):
        say("no valid process, run or observer identity")
    if d["run_id"] != marker["run_id"] or d["observer_sha256"] != marker["observer_sha256"]:
        say("not from this run or observer")
    for when in ("session_before", "session_after"):
        s = d[when]
        # present and valid, each on its own: two equally missing values are not matching evidence
        lost = [k for k in sorted(UNDO) if not is_read(UNDO[k], s["undo"].get(k))]
        lost += [k for k, kind in (("document_dirty", "flag"), ("selection", "idents"), ("timeline_mode", "int"))
                 if not is_read(kind, s.get(k))]
        lost += [k for k, kind in (("document", "name"), ("document_root", "int"), ("head_seconds", "number"),
                                   ("head_ticks", "int"), ("current_shot", "ident")) if not is_a(kind, s.get(k))]
        if lost or sorted(s["undo"]) != sorted(UNDO):
            say("%s: missing or invalid safety evidence %s" % (when, lost or sorted(s["undo"])))
        if s["timeline_mode"].get("value") != MOTION_EDITOR:
            say("%s: not the Motion Editor" % when)
        if norm(s["document"]) != norm(marker["document"]):
            say("%s: not the scratch session" % when)
    if d["session_before"] != d["session_after"]:
        say("the session changed during the reading")
    for when in ("digest_before", "digest_after"):
        if not is_a("sha256", d[when].get("sha256")) or not is_a("count", d[when].get("channels")) or \
                not d[when]["channels"] or d[when].get("unreadable") != []:
            say("%s is incomplete" % when)
    if d["digest_before"] != d["digest_after"]:
        say("the keys changed during the reading")
    b = d["body"]
    if b is None:
        return out + ["no body"]
    t = b["time"]
    if not all(is_a("int", t.get(k)) for k in ("t_doc", "t_shot", "t_chan", "t_shot_reverse", "t_doc_reverse")):
        say("a mapped time is missing or invalid")
    if (t["t_shot_reverse"], t["t_doc_reverse"]) != (t["t_shot"], t["t_doc"]):
        say("the clip mapping is not exactly reversible")
    if not (t["t_doc"] and t["t_shot"] and t["t_chan"]):
        say("a mapped tick is zero")
    if d["session_before"]["head_ticks"] != t["t_doc"]:
        say("the playhead is not at the mapped time")
    if (d["session_before"]["current_shot"] or {}).get("handle") != b["shot"]["handle"] or \
            [x["id"]["handle"] for x in b["shots"]] != [b["shot"]["handle"]]:
        say("not exactly one shot, the current one")
    if sorted(x["index"] for x in b["bones"]) != list(range(BONES)) or len(set(x["name"] for x in b["bones"])) != BONES:
        say("not the %d bones of the Engineer" % BONES)
    m = b["model"]
    if (m["model_name"].get("value") or "").replace("\\", "/").lower() != marker["model_name"]:
        say("not the pinned model")
    if m["checksum"]["status"] == "READ" and m["checksum"]["value"] != marker["model_checksum"]:
        say("the model checksum is not the pinned one")
    frames = [b["clip_frame"]] + [x["frame"] for x in b["shots"]]
    if not all(is_read("number" if k == "time_scale" else "int", x.get(k)) for x in frames
               for k in ("start_ticks", "end_ticks", "offset_ticks", "time_scale")):
        say("a clip frame is missing or invalid")
    if not all(is_a("ident", b[k]) for k in ("shot", "animation_set", "channels_clip")) or not all(
            is_a("ident", m["state"][k]) for k in ("dag", "transform")):
        say("a scene identity is missing or invalid")
    try:
        skeleton(d)                                  # every transform present, finite and structurally known
    except Bad as exc:
        say(str(exc))
    return out


def identity(d):
    """What must be the same in all 24 takes."""
    b = d["body"]
    m = b["model"]
    return {"process": [d["pid"], d["python"], d["executable"]], "loaded tools": d["loaded_tools"],
            "document": [norm(d["session_before"]["document"]), d["session_before"]["document_root"]],
            "shot": b["shots"], "animation set": b["animation_set"], "channels clip": [b["channels_clip"], b["clip_frame"]],
            "model": [m["model_name"], m["checksum"], m["state"]["dag"], m["state"]["transform"],
                      m["state"]["parent_dags"]],
            "skeleton": [[r["index"], r["name"], r["state"]["dag"], r["state"]["transform"], r["state"]["parent_dags"]]
                         for r in b["bones"]]}


def read_json(path):
    with open(path, "rb") as f:
        return json.loads(f.read().decode("utf-8"))


def load(run):
    """Exactly takes 1 and 2 of the 12 planned labels. Any problem makes the run inconclusive; no file is replaced."""
    problems, obs, takes = [], {}, {}
    say = problems.append
    marker = read_json(os.path.join(run, "D1D2_RUN.json"))
    if os.path.lexists(os.path.join(run, "STOP.json")):
        say("the run was stopped")
    try:
        post = read_json(os.path.join(run, "evidence", "post.json"))
        if post["pass"] is not True or post["run_id"] != marker["run_id"]:
            say("post did not pass for this run")
    except (OSError, IOError, ValueError, KeyError):
        say("there is no valid post record")
    folder = os.path.join(run, "observations")
    planned = ["%s.take%d.json" % (x, n) for x in PLAN for n in (1, 2)]
    extra = sorted(set(os.listdir(folder)) - set(planned))
    if extra:
        say("files outside the plan: %s" % extra[:5])
    for name in planned:
        label, n = name.split(".")[0], int(name.split(".")[1][4:])
        try:
            d = read_json(os.path.join(folder, name))
            if (d["format"], d["label"], d["take"]) != ("D1D2-observation-v1", label, n):
                raise ValueError("format, label or take")
            bad = take_problems(d, marker)
            who = identity(d) if d["body"] is not None else None
        except (OSError, IOError, ValueError, KeyError, TypeError, AttributeError, IndexError, ArithmeticError) as exc:
            say("%s is missing or not a valid observation (%s: %s)" % (name, exc.__class__.__name__, exc))
            continue
        problems.extend("%s: %s" % (name, x) for x in bad)
        if who is not None:
            takes[(label, n)] = (d, who)
    first = [takes[k] for k in ((x, n) for x in PLAN for n in (1, 2)) if k in takes][:1]
    for (label, n), (d, who) in sorted(takes.items()):
        differs = sorted(k for k in who if who[k] != first[0][1][k])
        if differs:
            say("%s.take%d: a different %s from the first take" % (label, n, ", ".join(differs)))
    for label in PLAN:
        if (label, 1) not in takes or (label, 2) not in takes:
            continue
        a, b = takes[(label, 1)][0], takes[(label, 2)][0]
        if any(a[k] != b[k] for k in ("body", "session_before", "session_after", "digest_before", "digest_after")):
            say("%s: its takes differ, so the reading had not settled" % label)
            continue
        obs[label] = a
    times = [[json.dumps(obs[x]["body"]["time"], sort_keys=True) for x in group if x in obs] for group in (AT_T1, AT_T2)]
    if any(len(set(x)) > 1 for x in times):
        say("a return did not reach exactly the same mapped time")
    ticks = [set(obs[x]["body"]["time"]["t_chan"] for x in group if x in obs) for group in (AT_T1, AT_T2)]
    if ticks[0] & ticks[1]:
        say("T1 and T2 are not two distinct mapped times")
    for group in SAME_KEYS:
        if len(set(obs[x]["digest_before"]["sha256"] for x in group if x in obs)) > 1:
            say("keys changed among %s although only the playhead moved" % ", ".join(group))
    return obs, problems, extra


def domains(obs):
    t = [obs[x]["body"]["time"] for x in PLAN if x in obs]
    return {"document_and_shot_distinguished": bool(t) and all(x["t_doc"] != x["t_shot"] for x in t),
            "shot_and_channel_distinguished": bool(t) and all(x["t_shot"] != x["t_chan"] for x in t),
            "mapped_ticks": sorted(set(x["t_chan"] for x in t))}


def analyze(run):
    obs, problems, extra = load(run)
    try:
        d1 = analyze_d1(obs)
        d2 = analyze_d2(obs, d1)
    except (KeyError, TypeError, IndexError, AttributeError, ValueError, ArithmeticError, Bad) as exc:
        problems.append("the evidence is malformed: %s: %s" % (exc.__class__.__name__, exc))
        d1, d2 = dict(analyze_d1({}), targets={}), analyze_d2({})
    if problems:                                     # incomplete or unstable evidence never supports a result
        d1["verdict"], d2["verdict"] = "INCONCLUSIVE", "INCONCLUSIVE"
    return {"format": FORMAT, "limits": {"position_units": POSITION_LIMIT, "angle_degrees": ANGLE_LIMIT,
                                         "expression_arithmetic_float32_steps": LERP_ULPS},
            "observations_used": [x for x in PLAN if x in obs], "observations_outside_the_plan": extra,
            "evidence_problems": problems, "time_domains": domains(obs), "D1": d1, "D2": d2,
            "scope": "One unrigged character in one shot. No result qualifies a write, a clock exemption, a rig, "
                     "animated scale or persistence."}


def main(argv):
    if len(argv) not in (2, 4) or (len(argv) == 4 and argv[2] != "--out"):
        print(__doc__)
        return 2
    result = analyze(argv[1])
    payload = json.dumps(result, indent=1, sort_keys=True)
    if len(argv) == 4:
        if os.path.lexists(argv[3]):
            print("REFUSED: %s exists" % argv[3])
            return 2
        with open(argv[3], "wb") as f:
            f.write(payload.encode("utf-8"))
    for p in result["evidence_problems"] + result["D1"]["problems"] + result["D2"]["inconclusive"]:
        print("  - %s" % p)
    print("D1 %s; mode 1 %s" % (result["D1"]["verdict"], result["D1"]["mode_1"]))
    print("D2 %s" % result["D2"]["verdict"])
    for label, c in sorted(result["D2"]["cases"].items()):
        for route in ("edge_quaternion", "model_quaternion"):
            w = c["own_locals"][route]
            print("  %s %s: %.8f units (%s), %.8f deg (%s)" % (label, route, w["position"]["max"], w["position"][
                "bone"], w["orientation"]["max"], w["orientation"]["bone"]))
    return 0 if result["D1"]["verdict"] == "CONSISTENT" and result["D2"]["verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
