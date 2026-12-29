# -*- coding: ascii -*-
"""Runs the real observer over a synthetic session following the procedure's twelve labels (Python 2.7 and 3).

usage: python scenario.py <new run folder>     (writes SYNTHETIC observations there)
"""
import hashlib
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "offline"))
import fake_sfm as F  # noqa: E402

OBSERVER = os.path.join(os.path.dirname(HERE), "observer", "D1D2_Observe.py")
T1, T2 = 2.5, 3.5
PLAN = ("BASE-T1", "REF-T1", "FRESH-T1", "MODEL-T1", "MODEL-T2", "MODEL-T1R", "COMB-T1", "COMB-T2", "COMB-T1R",
        "KEYED-T2", "KEYED-T1", "KEYED-T2R")
SCALED = ("rootTransform", "bip_upperArm_L", "bip_hand_L")


def make_run(run):
    for d in ("sessions", "observations", "evidence"):
        os.makedirs(os.path.join(run, d))
    with open(OBSERVER, "rb") as f:
        digest = hashlib.sha256(f.read()).hexdigest()
    with open(os.path.join(run, "D1D2_RUN.json"), "wb") as f:
        f.write(json.dumps({"format": "D1D2-run-v1", "run_id": "SYNTHETIC", "observer_sha256": digest,
                            "document": os.path.join(run, "sessions", "d1d2_scratch_r5.dmx"),
                            "model_name": "models/player/engineer.mdl", "model_checksum": 1732717760}).encode())
    for name, data in (("checkpoint_2", {}), ("post", {"pass": True, "run_id": "SYNTHETIC"})):
        with open(os.path.join(run, "evidence", name + ".json"), "wb") as f:
            f.write(json.dumps(data).encode())


def stub_before(run, label):
    """Stand-ins for the takes the plan puts before a label, for tests of a single observation."""
    for x in PLAN[:PLAN.index(label)]:
        for n in (1, 2):
            path = os.path.join(run, "observations", "%s.take%d.json" % (x, n))
            if not os.path.exists(path):
                with open(path, "wb") as f:
                    f.write(b'{"complete": true}')


def observe(run, label, animset="engineer1"):
    """One Script Editor submission; returns the printed line."""
    with open(OBSERVER, "rb") as f:
        code = compile(f.read(), OBSERVER, "exec")
    old, sys.stdout = sys.stdout, io.BytesIO() if sys.version_info[0] == 2 else io.StringIO()
    try:
        exec(code, {"__name__": "__main__", "D12_RUN": run, "D12_OBSERVER": OBSERVER, "D12_ANIMSET": animset,
                    "D12_LABEL": label})
        return sys.stdout.getvalue()
    finally:
        sys.stdout = old


def scene(run, start=10000):
    with open(os.path.join(HERE, "engineer_skeleton.json")) as f:
        rows = json.load(f)["bones"]
    return F.Scene([(str(b["name"]), str(b["parent"]) if b["parent"] else None, b["local_position"],
                     b["local_orientation"]) for b in rows], os.path.join(run, "sessions"), start)


def perform(run, output="pass", rule="true", hook=None, start=10000, labels=None):
    """The whole procedure. hook(scene, label) may disturb the scene before a label is observed."""
    s = scene(run, start)
    F.W.rule = rule
    lines = []

    def take(label, at):
        s.seek(at)
        if hook:
            hook(s, label)
        if labels is None or label in labels:
            stub_before(run, label)
            lines.extend([observe(run, label), observe(run, label)])
    take("BASE-T1", T1)
    s.pose("rootTransform", (120.0, -60.0, 15.0), F.turn(2, 50.0))
    s.pose("bip_pelvis", (6.0, -9.0, 30.0), None)
    s.pose("bip_upperArm_L", None, F.turn(1, 40.0))
    s.pose("bip_lowerArm_L", None, F.turn(0, 65.0))
    take("REF-T1", T1)
    for n in SCALED:
        s.add_scale(n, output)
    take("FRESH-T1", T1)
    s.set_scale("rootTransform", [(0, 0.15)])
    for label, at in (("MODEL-T1", T1), ("MODEL-T2", T2), ("MODEL-T1R", T1)):
        take(label, at)
    s.set_scale("bip_upperArm_L", [(0, 0.125)])
    s.set_scale("bip_hand_L", [(0, 0.08)])
    for label, at in (("COMB-T1", T1), ("COMB-T2", T2), ("COMB-T1R", T1)):
        take(label, at)
    ramp = 65000 if start else 75000                 # the mapped tick of T1; both keyed values change after it
    s.set_scale("rootTransform", [(ramp, 0.15), (ramp + 5000, 0.2)])
    s.set_scale("bip_upperArm_L", [(ramp, 0.125), (ramp + 5000, 0.17)])
    for label, at in (("KEYED-T2", T2), ("KEYED-T1", T1), ("KEYED-T2R", T2)):
        take(label, at)
    return s, lines


if __name__ == "__main__":
    make_run(sys.argv[1])
    _, printed = perform(sys.argv[1])
    print("".join(printed))
