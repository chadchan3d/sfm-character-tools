# -*- coding: ascii -*-
"""A small fake of the SFM objects the observer reads (Python 2.7 and 3). SYNTHETIC: it proves the software, not SFM.

Any setter, Operate, Undo or refresh call raises and is recorded. World transforms are computed here, separately from
offline/skeletal_math.py, in float32 steps, by a selectable engine rule.
"""
import math
import os
import re
import struct
import sys
import types

FORBIDDEN = re.compile(r"^(Set|Insert|Remove|Add|Create|Delete|Destroy|Operate|Start|Finish|Abort|Undo$|Redo$|Clear|"
                       r"Save|Push|Pop|Bake|Process|Refresh|Emit|Install|Enable|Copy|Move|Bind|On)")


def f(x):
    return struct.unpack("<f", struct.pack("<f", x))[0]


class Mutation(Exception):
    pass


class Trap(object):
    def __getattr__(self, name):
        if FORBIDDEN.match(name):
            W.mutations.append(name)
            raise Mutation(name)
        raise AttributeError(name)


class World(object):
    pass


W = World()


class Time(Trap):
    def __init__(self, t):
        self.t = t

    def GetTenthsOfMS(self):
        return self.t


def DmeTime_t(v):
    return Time(int(round(v * 10000)) if isinstance(v, float) else int(v))


class Vector(object):
    def __init__(self, c):
        self.x, self.y, self.z = c


class Quaternion(object):
    def __init__(self, c):
        self.x, self.y, self.z, self.w = c


def native(v):
    if isinstance(v, tuple):
        return Vector(v) if len(v) == 3 else Quaternion(v)
    return v


class Attr(Trap):
    def __init__(self, owner, name):
        self.o, self.n = owner, name

    def GetName(self):
        return self.n

    def GetOwner(self):
        return self.o

    def GetValue(self):
        return native(self.o.a[self.n])

    def NextAttribute(self):
        keys = sorted(self.o.a)
        i = keys.index(self.n) + 1
        return Attr(self.o, keys[i]) if i < len(keys) else None


class El(Trap):
    def __init__(self, kind, name, **a):
        W.n += 1
        self.h, self.kind, self.name, self.a = W.n, kind, name, a
        W.all.append(self)

    def GetHandle(self):
        return self.h

    def GetTypeString(self):
        return self.kind

    def GetName(self):
        return self.name

    def HasAttribute(self, n):
        assert isinstance(n, str)
        return n in self.a

    def GetAttribute(self, n):
        return Attr(self, n) if n in self.a else None

    def FirstAttribute(self):
        return Attr(self, sorted(self.a)[0]) if self.a else None


class Clip(El):
    start = offset = 0

    def GetStartTime(self):
        return Time(self.start)

    def GetEndTime(self):
        return Time(self.start + 600000)

    def GetTimeOffset(self):
        return Time(self.offset)

    def GetTimeScale(self):
        return 1.0

    def ToChildMediaTime(self, t, clamp):
        return Time(t.t - self.start + self.offset)

    def FromChildMediaTime(self, t, clamp):
        return Time(t.t - self.offset + self.start)


class Layer(El):
    keys = ()

    def GetKeyCount(self):
        return len(self.keys)

    def GetKeyTime(self, i):
        return Time(self.keys[i][0])

    def GetKeyValue(self, i):
        return native(self.keys[i][1])


class Log(El):
    layers = ()

    def GetNumLayers(self):
        return len(self.layers)

    def GetLayer(self, i):
        return self.layers[i]

    def sample(self, t):
        k = self.layers[0].keys
        if t <= k[0][0] or len(k) == 1:
            return k[0][1]
        for (t0, a), (t1, b) in zip(k, k[1:]):
            if t <= t1:
                return f(a + (b - a) * (t - t0) / float(t1 - t0))
        return k[-1][1]

    def GetValue(self, t):
        return native(self.sample(t.t))


class Channel(El):
    log = None
    stuck = None

    def GetLog(self):
        return self.log

    def GetCurrentTime(self):
        return Time(W.t_chan() if self.stuck is None else self.stuck)


class Dag(El):
    override = False

    def HasOverrideParent(self):
        return self.override

    def GetAbsPosition(self):
        return Vector(world(self)[0])

    def GetAbsOrientation(self):
        return Quaternion(world(self)[1])


def rot(q, v):
    """Rotation by an explicit matrix; deliberately not the analyzer's code."""
    x, y, z, w = q
    m = ((1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)),
         (2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)),
         (2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)))
    return [sum(m[i][k] * v[k] for k in range(3)) for i in range(3)]


def world(dag):
    """(position, orientation, cumulative scale) under W.rule: "true" or a wrong engine."""
    t = dag.a["transform"].a
    s = t.get("scale", 1.0)
    if dag.up is None:
        return t["position"], t["orientation"], s
    P, Q, S = world(dag.up)
    use = 1.0 if (W.rule == "ignores-model-scale" and dag.up.kind == "DmeGameModel") else S
    d = rot(Q, [use * c for c in t["position"]])
    a, b = Q, t["orientation"]
    q = [a[3] * b[0] + a[0] * b[3] + a[1] * b[2] - a[2] * b[1], a[3] * b[1] + a[1] * b[3] + a[2] * b[0] - a[0] * b[2],
         a[3] * b[2] + a[2] * b[3] + a[0] * b[1] - a[1] * b[0], a[3] * b[3] - a[0] * b[0] - a[1] * b[1] - a[2] * b[2]]
    n = math.sqrt(sum(c * c for c in q))
    return tuple(f(P[i] + d[i]) for i in range(3)), tuple(f(c / n) for c in q), S * s


def turn(axis, deg):
    r = math.radians(deg) / 2
    v = [0.0, 0.0, 0.0, f(math.cos(r))]
    v[axis] = f(math.sin(r))
    return tuple(v)


class Scene(object):
    """One unrigged character; bones = [(name, parent, local position, local orientation)]."""

    def __init__(self, bones, sessions, start=10000):
        W.n, W.all, W.mutations, W.rule, W.head, W.mode = 1000, [], [], "true", 0.0, 2
        W.undo, W.dirty, W.selected, W.drift = 3, True, [], None
        W.path = os.path.join(sessions, "d1d2_scratch_r5.dmx")
        ident = (0.0, 0.0, 0.0, 1.0)

        def dag(kind, name, p, q, up, tname):
            d = Dag(kind, name, transform=El("DmeTransform", tname, position=p, orientation=q), children=[])
            d.up = up
            if up is not None:
                up.a["children"].append(d)
            return d
        self.root = dag("DmeDag", "scene", (0.0, 0.0, 0.0), ident, None, "t")
        self.gm = dag("DmeGameModel", "engineer_GameModel", (48.5, 0.0, -38.25), ident, self.root, "rootTransform")
        self.gm.a["modelName"] = "models/player/engineer.mdl"
        self.gm.GetStudioHdr = lambda: types.SimpleNamespace(checksum=1732717760) if hasattr(
            types, "SimpleNamespace") else type("Hdr", (), {"checksum": 1732717760})
        self.bones = {}
        for i, (n, p, lp, lq) in enumerate(bones):
            self.bones[n] = dag("DmeDag", n, tuple(f(c) for c in lp), tuple(f(c) for c in lq),
                                self.bones[p] if p else self.gm, "bone %d (%s)" % (i, n))
        self.gm.a["bones"] = [self.bones[b[0]].a["transform"] for b in bones]
        self.clip = Clip("DmeChannelsClip", "engineer1", channels=[])
        self.clip.offset = 50000
        self.controls, self.scales = [], {}
        for n, d in [("rootTransform", self.gm)] + sorted(self.bones.items()):
            t = d.a["transform"]
            c = El("DmeTransformControl", n, valuePosition=t.a["position"], valueOrientation=t.a["orientation"])
            for a, key in (("position", "positionChannel"), ("orientation", "orientationChannel")):
                c.a[key] = self.channel(n + "_" + a[0], c, "value" + a.capitalize(), t, a, [(0, t.a[a])])
            self.controls.append(c)
        self.group = El("DmeControlGroup", "Body", controls=list(self.controls), children=[])
        self.animset = El("DmeAnimationSet", "engineer1", gameModel=self.gm, controls=self.controls, operators=[],
                          rootControlGroup=self.group)
        self.shot = Clip("DmeFilmClip", "shot1", animationSets=[self.animset], scene=self.root, operators=[],
                         trackGroups=[El("DmeTrackGroup", "g", tracks=[El("DmeTrack", "t", children=[self.clip])])])
        self.shot.start = start
        track = El("DmeTrack", "film", children=[self.shot])
        self.movie = El("DmeFilmClip", "movie", subClipTrackGroup=El("DmeTrackGroup", "s", tracks=[track]))
        W.t_chan = lambda: int(round(W.head * 10000)) - self.shot.start + self.clip.offset
        self.install()

    def channel(self, name, src, sa, dst, da, keys, mode=3):
        c = Channel("DmeChannel", name, fromElement=src, fromAttribute=sa, fromIndex=0, toElement=dst, toAttribute=da,
                    toIndex=0, mode=mode)
        if keys is not None:
            kind = "Float" if da in ("scale", "value") else "Vector3" if da == "position" else "Quaternion"
            c.log = Log("Dme%sLog" % kind, name)
            c.log.layers = [Layer("Dme%sLogLayer" % kind, name)]
            c.log.layers[0].keys = list(keys)
        self.clip.a["channels"].append(c)
        return c

    def transform(self, name):
        return (self.gm if name == "rootTransform" else self.bones[name]).a["transform"]

    def add_scale(self, name, output="pass"):
        t = self.transform(name)
        t.a["scale"] = 1.0
        ctl = El("DmElement", name + "_scale", value=f(0.1))
        ex = El("DmeExpressionOperator", name + "_scale_rescale", expr="lerp(value, lo, hi)", value=f(0.1), lo=0.0,
                hi=10.0, result=1.0)
        i = self.channel(name + "_scale", ctl, "value", ex, "value", [(0, f(0.1))])
        ctl.a["channel"] = i
        o = self.channel("scaled_%s_scale_channel" % name, ex, "result", t, "scale",
                         None if output == "no-log" else [], 3 if output in ("play", "zero-layers") else 1)
        if output == "zero-layers":
            o.log.layers = []
        self.animset.a["operators"].append(ex)
        self.controls.append(ctl)
        self.group.a["controls"].append(ctl)
        self.scales[name] = (ctl, ex, i, o, t)

    def set_scale(self, name, keys):
        self.scales[name][2].log.layers[0].keys = [(t, f(v)) for t, v in keys]
        W.undo += 1
        self.evaluate()

    def evaluate(self):
        for ctl, ex, i, o, t in self.scales.values():
            v = i.log.sample(i.GetCurrentTime().t)
            ctl.a["value"] = ex.a["value"] = v
            ex.a["result"] = t.a["scale"] = f(v * 10.0)

    def seek(self, seconds):
        W.head = seconds
        self.evaluate()

    def pose(self, name, p=None, q=None):
        t = self.transform(name)
        for a, v in (("position", p), ("orientation", q)):
            if v is not None:
                t.a[a] = tuple(f(c) for c in v)

    def install(self):
        rows = {}

        def refs(handle):
            out = []
            for e in W.all:
                for n in sorted(e.a):
                    v = e.a[n]
                    if any(isinstance(x, El) and x.h == handle for x in (v if isinstance(v, list) else [v])):
                        out.append(Attr(e, n))
            return out

        def first(handle):
            r = refs(handle)
            rows["r"] = r
            return 0 if r else -1

        class Dm(Trap):
            FirstAttributeReferencingElement = staticmethod(first)
            GetAttributeFromIterator = staticmethod(lambda i: rows["r"][i])
            NextAttributeReferencingElement = staticmethod(lambda i: i + 1 if i + 1 < len(rows["r"]) else -1)
            GetFileName = staticmethod(lambda i: W.path)
            IsUndoEnabled = staticmethod(lambda: True)
            CanUndo = staticmethod(lambda: True)
            CanRedo = staticmethod(lambda: False)
            GetUndoDesc = staticmethod(lambda: "edit")
            GetRedoDesc = staticmethod(lambda: "")
            GetUndoItemCount = staticmethod(lambda: W.undo)
            IsDirty = staticmethod(lambda: W.dirty)
        root = El("DmElement", "document")
        root.GetFileId = lambda: 1

        def head():
            if W.drift:                              # an unstable scene: something moves during the observation
                W.drift()
            return W.head
        app, vs, sfm = types.ModuleType("sfmApp"), types.ModuleType("vs"), types.ModuleType("sfm")
        app.GetDocumentRoot, app.GetHeadTimeInSeconds = lambda: root, head
        app.GetShotAtCurrentTime, app.GetMovie = lambda: self.shot, lambda: self.movie
        app.GetTimelineMode, app.GetNameForTimelineMode = lambda: W.mode, lambda m: {2: "Motion Editor"}.get(m, "x")
        vs.g_pDataModel, vs.DmeTime_t, vs.DMATTRIBUTE_REFERENCE_ITERATOR_INVALID = Dm(), DmeTime_t, -1
        it = {}

        def next_dag():
            it["i"] = it.get("i", 0) + 1
            return W.selected[it["i"]] if it["i"] < len(W.selected) else None

        def first_dag():
            it["i"] = 0
            return W.selected[0] if W.selected else None
        sfm.FirstSelectedDag, sfm.NextSelectedDag = first_dag, next_dag
        sys.modules["sfmApp"], sys.modules["vs"], sys.modules["sfm"] = app, vs, sfm
