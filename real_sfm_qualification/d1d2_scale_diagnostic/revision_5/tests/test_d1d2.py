# -*- coding: ascii -*-
"""Offline tests (Python 2.7.5 and 3; the run-tool tests need Python 3). No SFM. python -B test_d1d2.py"""
from __future__ import print_function

import ast
import copy
import glob
import json
import math
import os
import random
import shutil
import sys
import tempfile
import unittest

import scenario as S
import fake_sfm as F
import analyze_d1d2 as A
import skeletal_math as M

KIT = os.path.dirname(S.HERE)
REPO = os.environ.get("D12_REPO", r"E:\SFM Animation Group Master")
FIXTURES = os.path.join(REPO, "cpm", "convergence", "tests", "fixtures", "f01_body")
ASTRA = {"s0_shot10": (0.00002649, 31), "s0_shot13": (0.00002069, 56), "s0_shot15": (0.00002069, 56)}


def read_json(path):
    with open(path, "rb") as f:
        return json.loads(f.read().decode("utf-8"))


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="d1d2_")
        self.addCleanup(shutil.rmtree, self.tmp)
        self.run_dir = os.path.join(self.tmp, "run")
        S.make_run(self.run_dir)

    def observations(self):
        return sorted(os.listdir(os.path.join(self.run_dir, "observations")))


class Procedure(Case):
    def test_full_procedure_supports_only_the_observed_case(self):
        _, lines = S.perform(self.run_dir)
        self.assertEqual((len(lines), F.W.mutations), (24, []))
        for line in lines:
            self.assertIn(" OK editor=Motion Editor", line)
        r = A.analyze(self.run_dir)
        self.assertEqual((r["evidence_problems"], r["D1"]["problems"], r["D2"]["inconclusive"]), ([], [], []))
        self.assertEqual((r["D1"]["verdict"], r["D2"]["verdict"]), ("CONSISTENT", "PASS"))
        self.assertEqual(r["D1"]["pass_outputs"], {"observed": list(S.SCALED), "timing_challenged": list(S.SCALED[:2])})
        self.assertTrue(r["time_domains"]["document_and_shot_distinguished"])
        comb = r["D2"]["cases"]["COMB-T1"]
        self.assertAlmostEqual(comb["max_cumulative"], 1.875, 6)
        self.assertTrue(all(x["applicable"] and x["rejected"] for x in comb["alternatives"].values()))
        self.assertFalse(r["D2"]["cases"]["MODEL-T1"]["alternatives"]["bone_scale_omitted"]["applicable"])

    def test_only_the_native_output_shapes_are_known(self):
        for i, (output, log, mode, known) in enumerate((("pass", "EMPTY-LAYERS", 1, True), ("play", "EMPTY-LAYERS", 3, True),
                                                        ("no-log", "NO-LOG", 1, False),
                                                        ("zero-layers", "ZERO-LAYERS", 3, False))):
            run = os.path.join(self.tmp, "shape%d" % i)
            S.make_run(run)
            S.perform(run, output=output, labels=("MODEL-T1",))
            d = read_json(os.path.join(run, "observations", "MODEL-T1.take1.json"))
            row = A.chain_report(d, d["body"]["scale_chains"][0])
            self.assertEqual((not row["structure"], row["evaluation"], row["clock"]), (known, [], []), row)
            self.assertEqual((row["shape"]["output"]["log"], row["shape"]["output"]["mode"]), (log, mode))
            out = [c for c in d["body"]["channels"] if c["id"]["name"] == "scaled_rootTransform_scale_channel"][0]
            self.assertIsNone(out["value_at_mapped"])        # an empty log's default is never reported as a value

    def test_wrong_engine_rule_fails(self):
        S.perform(self.run_dir, rule="ignores-model-scale")
        r = A.analyze(self.run_dir)["D2"]
        self.assertEqual((r["verdict"], r["inconclusive"]), ("FAIL", []))

    def test_an_engine_with_a_stuck_scale_clock_is_investigated(self):
        """End to end: the keyed bone keeps T1's value at T2."""
        def hook(s, label):
            if label.startswith("KEYED"):
                s.scales["bip_upperArm_L"][2].stuck = 65000
                s.evaluate()
        S.perform(self.run_dir, hook=hook)
        r = A.analyze(self.run_dir)
        self.assertEqual((r["evidence_problems"], r["D1"]["problems"]), ([], []))
        self.assertEqual((r["D1"]["verdict"], r["D2"]["verdict"]), ("INVESTIGATE", "PASS"))
        self.assertTrue(any("did not follow the timing challenge" in x for x in r["D1"]["findings"]))

    def test_undistinguished_domains_are_reported(self):
        S.perform(self.run_dir, start=0, labels=("BASE-T1",))
        d = read_json(os.path.join(self.run_dir, "observations", "BASE-T1.take1.json"))
        self.assertFalse(A.domains({"BASE-T1": d})["document_and_shot_distinguished"])

    def test_r5_the_whole_procedure_with_the_shot_at_zero(self):
        """The planned fixture: the shot cannot be slid, so document and shot time coincide and that is stated."""
        S.perform(self.run_dir, start=0)
        r = A.analyze(self.run_dir)
        self.assertEqual((r["D1"]["verdict"], r["D2"]["verdict"]), ("CONSISTENT", "PASS"))
        self.assertFalse(r["time_domains"]["document_and_shot_distinguished"])


class Observer(Case):
    def test_refuses_another_document_and_writes_nothing(self):
        S.scene(self.run_dir)
        F.W.path = os.path.join(self.tmp, "original.dmx")
        self.assertRaises(RuntimeError, S.observe, self.run_dir, "BASE-T1")
        F.W.path = self.run_dir + os.sep + "sessions_other" + os.sep + "x.dmx"
        self.assertRaises(RuntimeError, S.observe, self.run_dir, "BASE-T1")
        self.assertEqual(self.observations(), [])

    def test_refuses_an_unreviewed_observer_or_bad_label(self):
        S.scene(self.run_dir)
        self.assertRaises(RuntimeError, S.observe, self.run_dir, "../x")
        path = os.path.join(self.run_dir, "D1D2_RUN.json")
        marker = read_json(path)
        marker["observer_sha256"] = "0" * 64
        with open(path, "wb") as f:
            f.write(json.dumps(marker).encode())
        self.assertRaises(RuntimeError, S.observe, self.run_dir, "BASE-T1")
        self.assertEqual(self.observations(), [])

    def test_exact_document_checkpoint_stop_and_order(self):
        s = S.scene(self.run_dir)
        s.seek(S.T1)
        good, evidence = F.W.path, os.path.join(self.run_dir, "evidence")

        def refused(label="BASE-T1"):
            before = self.observations()
            self.assertRaises(RuntimeError, S.observe, self.run_dir, label)
            self.assertEqual(self.observations(), before)
        F.W.path = os.path.join(self.run_dir, "sessions", "another.dmx")          # the right folder, the wrong file
        refused()
        F.W.path = good
        refused("REF-T1")                                                         # out of order
        os.rename(os.path.join(evidence, "checkpoint_2.json"), os.path.join(evidence, "x.json"))
        refused()
        os.rename(os.path.join(evidence, "x.json"), os.path.join(evidence, "checkpoint_2.json"))
        S.observe(self.run_dir, "BASE-T1")
        stop = os.path.join(self.run_dir, "STOP.json")
        open(stop, "wb").close()
        refused()
        os.remove(stop)
        S.observe(self.run_dir, "BASE-T1")
        refused()                                                                 # a third take

    def test_a_bad_take_ends_the_run(self):
        S.scene(self.run_dir).seek(S.T1)
        F.W.mode = 3
        self.assertIn("NOT-OK", S.observe(self.run_dir, "BASE-T1"))
        F.W.mode = 2
        self.assertRaises(RuntimeError, S.observe, self.run_dir, "BASE-T1")
        self.assertEqual(self.observations(), ["BASE-T1.take1.json"])

    def test_a_shared_namespace_is_refused(self):
        S.scene(self.run_dir)
        with open(S.OBSERVER, "rb") as f:
            code = compile(f.read(), S.OBSERVER, "exec")
        space = {"__name__": "__main__", "D12_RUN": self.run_dir, "D12_OBSERVER": S.OBSERVER, "D12_ANIMSET": "engineer1",
                 "D12_LABEL": "BASE-T1", "sfm": None}
        self.assertRaises(RuntimeError, lambda: eval(code, space))
        self.assertFalse(set(space) & set(["main", "body", "attr", "FORMAT"]))
        self.assertEqual(self.observations(), [])

    def test_unreadable_safety_evidence_is_not_ok(self):
        def raises(*_):
            raise RuntimeError("native failure")
        for i, breaks in enumerate((
                lambda: setattr(type(sys.modules["vs"].g_pDataModel), "GetUndoItemCount", staticmethod(raises)),
                lambda: setattr(type(sys.modules["vs"].g_pDataModel), "IsDirty", staticmethod(raises)),
                lambda: setattr(sys.modules["sfm"], "FirstSelectedDag", raises))):
            run = os.path.join(self.tmp, "u%d" % i)
            S.make_run(run)
            S.scene(run).seek(S.T1)
            breaks()
            self.assertIn("NOT-OK", S.observe(run, "BASE-T1"))

    def test_never_replaces_a_file(self):
        S.scene(self.run_dir).seek(S.T1)
        S.observe(self.run_dir, "BASE-T1")
        path = os.path.join(self.run_dir, "observations", "BASE-T1.take1.json")
        first = read_json(path)
        S.observe(self.run_dir, "BASE-T1")
        self.assertEqual((read_json(path), self.observations()), (first, ["BASE-T1.take1.json", "BASE-T1.take2.json"]))

    def test_a_scene_that_moves_during_the_reading_is_not_ok(self):
        s = S.scene(self.run_dir)
        s.seek(S.T1)
        t, n = s.transform("bip_head"), [0]

        def drift():
            n[0] += 1
            t.a["position"] = (float(n[0]), 0.0, 0.0)
        F.W.drift = drift
        self.assertIn("NOT-OK", S.observe(self.run_dir, "BASE-T1"))
        d = read_json(os.path.join(self.run_dir, "observations", "BASE-T1.take1.json"))
        self.assertFalse(d["checks"]["body_read_twice_identical"] or d["complete"])

    def test_undo_and_selection_changes_are_caught(self):
        s = S.scene(self.run_dir)
        s.seek(S.T1)
        F.W.selected = [s.bones["bip_head"]]
        n = [0]

        def drift():
            n[0] += 1
            F.W.undo, F.W.selected = n[0], F.W.selected * 2 if n[0] == 3 else F.W.selected
        F.W.drift = drift
        self.assertIn("session_unchanged", S.observe(self.run_dir, "BASE-T1"))

    def test_unreadable_is_not_absent(self):
        s = S.scene(self.run_dir)
        s.seek(S.T1)
        s.transform("bip_head").a["scale"] = float("nan")
        s.transform("bip_neck").a["scale"] = object()
        S.observe(self.run_dir, "BASE-T1")
        d = read_json(os.path.join(self.run_dir, "observations", "BASE-T1.take1.json"))
        by = dict((b["name"], b["state"]["scale"]["status"]) for b in d["body"]["bones"])
        self.assertEqual([by[n] for n in ("bip_head", "bip_neck", "bip_pelvis")], ["UNREADABLE", "UNSUPPORTED", "ABSENT"])
        self.assertRaises(A.Bad, A.skeleton, d)

    def test_source_makes_no_forbidden_call(self):
        with open(S.OBSERVER) as f:
            tree = ast.parse(f.read())
        called, imports, opens = set(), set(), []
        for n in ast.walk(tree):
            if isinstance(n, ast.Attribute):
                called.add(n.attr)
            elif isinstance(n, ast.Import):
                imports.update(a.name for a in n.names)
            elif isinstance(n, ast.Call) and getattr(n.func, "id", None) == "open":
                opens.append(n.args[1].s if hasattr(n.args[1], "s") else n.args[1].value)
        native = set(x for x in called if x[:1].isupper())
        self.assertEqual(sorted(x for x in native if F.FORBIDDEN.match(x)), [])
        self.assertEqual(sorted(x for x in native if not x.startswith(("Get", "Has", "Is", "Can", "First", "Next", "O_",
                                                                       "To", "From", "Attribute", "DM", "Dme"))), [])
        self.assertEqual(imports, set("hashlib json os re sys traceback sfmApp vs".split()))
        self.assertEqual(set(opens), set(["rb"]))
        self.assertFalse(called & set("remove unlink rename replace rmdir mkdir makedirs system popen setattr".split()))


def check(schema, value, root, where="$"):
    """The JSON Schema subset the two schema files use. Returns the violations."""
    if "$ref" in schema:
        return check(root["definitions"][schema["$ref"].split("/")[-1]], value, root, where)
    if "anyOf" in schema:
        tries = [check(x, value, root, where) for x in schema["anyOf"]]
        return [] if not all(tries) else min(tries, key=len)
    out, kinds = [], schema.get("type")
    if kinds is not None:
        kinds = kinds if isinstance(kinds, list) else [kinds]
        text = type(u"")
        is_num = isinstance(value, (int, float)) and not isinstance(value, bool)
        actual = {"null": value is None, "boolean": isinstance(value, bool), "string": isinstance(value, text),
                  "integer": is_num and not isinstance(value, float), "number": is_num,
                  "array": isinstance(value, list), "object": isinstance(value, dict)}
        if not any(actual[k] for k in kinds):
            return ["%s is not %s" % (where, kinds)]
    if "enum" in schema and value not in schema["enum"]:
        out.append("%s: %r is not allowed" % (where, value))
    if isinstance(value, dict):
        props = schema.get("properties", {})
        out += ["%s lacks %s" % (where, k) for k in schema.get("required", []) if k not in value]
        for k in value:
            rule = props.get(k, schema.get("additionalProperties", {}))
            out += ["%s.%s is not allowed" % (where, k)] if rule is False else check(rule, value[k], root,
                                                                                    where + "." + k)
    if isinstance(value, list):
        if not schema.get("minItems", 0) <= len(value) <= schema.get("maxItems", len(value)):
            out.append("%s has %d items" % (where, len(value)))
        for i, x in enumerate(value):
            out += check(schema.get("items", {}), x, root, "%s[%d]" % (where, i))
    return out


class Schemas(unittest.TestCase):
    def test_samples_match_and_defects_do_not(self):
        for kind, defect in (("observation", lambda d: d["body"].pop("time")), ("analysis", lambda d: d.pop("D2"))):
            schema = read_json(os.path.join(KIT, "schema", kind + ".schema.json"))
            data = read_json(os.path.join(KIT, "sample", "SYNTHETIC_%s.json" % kind))
            self.assertEqual(check(schema, data, schema), [])
            defect(data)
            self.assertTrue(check(schema, data, schema))


class Altered(Case):
    """Altered copies of one good run: each defect must stop a favourable verdict."""

    @classmethod
    def setUpClass(cls):
        cls.base = tempfile.mkdtemp(prefix="d1d2_base_")
        cls.good_run = os.path.join(cls.base, "run")
        S.make_run(cls.good_run)
        S.perform(cls.good_run)
        cls.obs = A.load(cls.good_run)[0]

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.base)

    def altered(self, label, change):
        obs = dict(self.obs)
        obs[label] = copy.deepcopy(obs[label])
        change(obs[label])
        return obs

    @staticmethod
    def channel(d, name):
        return [c for c in d["body"]["channels"] if c["id"]["name"] == name][0]

    @staticmethod
    def bone(d, name):
        return [b for b in d["body"]["bones"] if b["name"] == name][0]["state"]

    def physical(self, d, v):
        """The model's physical scale, as both places in an observation record it."""
        d["body"]["scale_chains"][0]["scale"]["value"] = d["body"]["model"]["state"]["scale"]["value"] = v

    def d1(self, label, change):
        return A.analyze_d1(self.altered(label, change))

    def d2(self, labels, change):
        obs = dict(self.obs)
        for label in [labels] if isinstance(labels, str) else labels:
            obs[label] = copy.deepcopy(obs[label])
            change(obs[label])
        return A.analyze_d2(obs)


class Judgement(Altered):
    def test_clock_disagreement_is_investigated_never_exempted(self):
        def change(d):
            self.channel(d, "scaled_rootTransform_scale_channel")["clock_ticks"]["value"] = 0
        r = self.d1("MODEL-T2", change)
        self.assertEqual((r["verdict"], r["targets"]["rootTransform"]["verdict"]), ("INVESTIGATE", "INVESTIGATE"))

    def test_ordinary_channel_clock_disagreement(self):
        def change(d):
            self.channel(d, "bip_head_p")["clock_ticks"]["value"] += 91
        self.assertEqual(self.d1("MODEL-T1", change)["verdict"], "INVESTIGATE")

    def test_stale_values(self):
        def physical(d):
            self.physical(d, 1.25)
        r = self.d1("COMB-T2", physical)
        self.assertEqual(r["verdict"], "INVESTIGATE")
        self.assertIn("stale physical", r["targets"]["rootTransform"]["observations"]["COMB-T2"]["evaluation"][0])

        def held(d):
            d["body"]["scale_chains"][0]["outputs"][0]["source_attributes"]["value"]["value"] = 0.123
        self.assertEqual(self.d1("KEYED-T1", held)["targets"]["rootTransform"]["observations"]["KEYED-T1"][
            "input_follows"], "neither")

    def test_one_float32_step_for_the_lerp_only(self):
        up = 2.0 ** -23                              # one float32 step at 1.5

        def shifted(result, scale, control):
            def change(d):
                c = d["body"]["scale_chains"][0]
                a = c["outputs"][0]["source_attributes"]
                a["result"]["value"] += result * up
                self.physical(d, c["scale"]["value"] + scale * up)
                a["value"]["value"] += control * 2.0 ** -26      # one float32 step at 0.15
            return self.d1("MODEL-T2", change)["targets"]["rootTransform"]["observations"]["MODEL-T2"]["evaluation"]
        self.assertEqual(shifted(1, 1, 0), [])
        self.assertIn("stale result", shifted(2, 2, 0)[0])
        self.assertIn("stale physical", shifted(0, 1, 0)[0])
        self.assertIn("stale input", shifted(0, 0, 1)[0])

    def test_second_writer_foreign_reference_and_index(self):
        def writer(d):
            c = d["body"]["scale_chains"][0]
            c["outputs"].append(c["outputs"][0])

        def foreign(d):
            d["body"]["scale_chains"][0]["outputs"][0]["source_references"]["value"].append(
                {"owner": {"handle": 1, "type": "DmeChannel", "name": "x"}, "attribute": "fromElement"})

        def index(d):
            self.channel(d, "rootTransform_scale")["binding"]["toIndex"]["value"] = 1

        def owners(d):
            d["body"]["scale_chains"][0]["dag_owners"].append(7)
        for change in (writer, foreign, index, owners):
            self.assertEqual(self.d1("MODEL-T1", change)["verdict"], "INCONCLUSIVE")

    def test_astra_d1_false_positives(self):
        """Each of these once yielded CONSISTENT."""
        def unreadable_input(d):
            self.channel(d, "rootTransform_scale")["value_at_mapped"] = {"status": "UNREADABLE", "error": "x"}

        def mode_2_output(d):
            self.channel(d, "scaled_rootTransform_scale_channel")["binding"]["mode"]["value"] = 2

        def unexplained_reader(d):
            d["body"]["scale_chains"][0]["outputs"][0]["source_references"]["value"].append(
                {"owner": {"handle": 1, "type": "DmElement", "name": "x"}, "attribute": "anything"})

        def missing_hand(d):
            d["body"]["scale_chains"] = [c for c in d["body"]["scale_chains"] if c["target"]["name"] != "bip_hand_L"]
        for change in (unreadable_input, mode_2_output, unexplained_reader, missing_hand):
            r = self.d1("MODEL-T2", change)
            self.assertEqual(r["verdict"], "INCONCLUSIVE", change.__name__)
            self.assertEqual(A.analyze_d2(self.altered("MODEL-T2", change))["verdict"], "INCONCLUSIVE", change.__name__)

    def test_incomplete_or_foreign_chains(self):
        def chain(d):
            return d["body"]["scale_chains"][0]

        def binding(d):
            self.channel(d, "rootTransform_scale")["binding"]["mode"] = {"status": "UNREADABLE", "error": "x"}

        def clock(d):
            self.channel(d, "rootTransform_scale")["clock_ticks"] = {"status": "UNREADABLE", "error": "x"}

        def ordinary_clock(d):
            self.channel(d, "bip_head_p")["clock_ticks"] = {"status": "UNREADABLE", "error": "x"}

        def feedback(d):
            chain(d)["outputs"][0]["inputs"][0]["control_writers"] = [["value", 5]]

        def references(d):
            chain(d)["transform_references"] = {"status": "UNREADABLE", "error": "x"}

        def lost_reference(d):
            chain(d)["outputs"][0]["channel_references"]["value"] = []

        def not_registered(d):
            d["body"]["operators"] = []

        def not_a_control(d):
            d["body"]["controls"] = d["body"]["controls"][:5]

        def other_target(d):
            chain(d)["transform"]["handle"] += 1

        def key(d):
            self.channel(d, "rootTransform_scale")["layers"][0]["keys"][0][1] = 0.3

        def unkeyed(d):
            self.channel(d, "rootTransform_scale")["log_status"] = "EMPTY-LAYERS"

        def result(d):
            chain(d)["outputs"][0]["source_attributes"]["result"] = {"status": "UNREADABLE", "error": "x"}

        def expression(d):
            chain(d)["outputs"][0]["source_attributes"]["expr"]["value"] = "value*2"

        def extra(d):
            c = copy.deepcopy(chain(d))
            c["target"]["name"] = "bip_head"
            d["body"]["scale_chains"].append(c)
        for change in (binding, clock, ordinary_clock, feedback, references, lost_reference, not_registered, not_a_control,
                       other_target, key, unkeyed, result, expression, extra):
            self.assertEqual(self.d1("COMB-T2", change)["verdict"], "INCONCLUSIVE", change.__name__)
        self.assertEqual(self.d1("FRESH-T1", unkeyed)["verdict"], "INCONCLUSIVE")

    def test_chain_elements_must_not_change(self):
        def swap(d):
            d.clear()
            d.update(json.loads(json.dumps(self.obs["COMB-T1"]).replace(
                '"handle": %d' % self.obs["COMB-T1"]["body"]["scale_chains"][0]["outputs"][0]["source"]["handle"],
                '"handle": 999999')))
        r = self.d1("COMB-T1", swap)
        self.assertEqual(r["verdict"], "INCONCLUSIVE")
        self.assertTrue(any("elements changed" in p for p in r["problems"]))

    def test_time_selection_must_exclude_t1(self):
        def change(d):                               # a coherent chain, but T1 took part in the edit
            c = d["body"]["scale_chains"][0]
            ch = self.channel(d, "rootTransform_scale")
            for f in (ch["value_at_mapped"], ch["value_at_clock"], c["outputs"][0]["source_attributes"]["value"]):
                f["value"] = M.f32(0.16)
            for k in ch["layers"][0]["keys"]:
                k[1] = M.f32(0.16)
            c["outputs"][0]["source_attributes"]["result"]["value"] = M.f32(10 * M.f32(0.16))
            self.physical(d, M.f32(10 * M.f32(0.16)))
        r = self.d1("KEYED-T1", change)
        self.assertEqual((r["verdict"], r["targets"]["rootTransform"]["verdict"]), ("INCONCLUSIVE", "CONSISTENT"))
        self.assertTrue(any("outside the time selection" in p for p in r["problems"]))

    def test_constant_challenge_is_inconclusive(self):
        obs = dict(self.obs)
        for a, b in (("KEYED-T1", "COMB-T1"), ("KEYED-T2", "COMB-T2"), ("KEYED-T2R", "COMB-T2")):
            obs[a] = obs[b]
        r = A.analyze_d1(obs)
        self.assertEqual(r["verdict"], "INCONCLUSIVE")
        self.assertTrue(any("two different authored values" in p for p in r["problems"]))

    def test_untested_mode_1_is_stated(self):
        obs = copy.deepcopy(self.obs)
        for d in obs.values():
            for c in d["body"]["channels"]:
                c["binding"]["mode"]["value"] = 3
        r = A.analyze_d1(obs)
        self.assertIn("NOT OBSERVED", r["mode_1"])                                # an input mode is never Pass evidence
        self.assertEqual((r["verdict"], r["pass_outputs"]["observed"]), ("CONSISTENT", []))

    def test_limits_are_inclusive_and_strict(self):
        def shift(by):
            def change(d):
                self.bone(d, "bip_index_2_L")["world_position"]["value"][0] += by      # a leaf bone
            return change
        comb = ("COMB-T1", "COMB-T2", "COMB-T1R")
        self.assertEqual(self.d2(comb, shift(0.0009))["verdict"], "PASS")
        self.assertEqual(self.d2(comb, shift(0.0011))["verdict"], "FAIL")
        turn = F.turn(0, 0.02)

        def rotate(d):
            q = self.bone(d, "bip_index_2_L")["world_orientation"]
            q["value"] = M.qmul(q["value"], list(turn))
        self.assertEqual(self.d2(comb, rotate)["verdict"], "FAIL")

    def test_silent_local_change_wrapper_override_and_rig(self):
        def local(d):
            self.bone(d, "bip_toe_R")["local_position"]["value"][1] += 1e-6

        def wrapper(d):
            self.bone(d, "bip_pelvis")["parent_dags"] = [999]

        def override(d):
            self.bone(d, "bip_head")["has_override_parent"]["value"] = True

        def rig(d):
            d["body"]["rig_nodes"].append({"handle": 5, "type": "DmeRig", "name": "r"})

        def failed_control(d):
            self.bone(d, "bip_hand_L")["scale"]["value"] = 1.0
        for change in (local, wrapper, override, rig, failed_control):
            self.assertEqual(self.d2("COMB-T1", change)["verdict"], "INCONCLUSIVE", change.__name__)

    def test_accumulated_drift_is_separate(self):
        def change(d):                               # every edge within the limit, the sum outside it
            for n in ("bip_spine_0", "bip_spine_1", "bip_spine_2", "bip_spine_3"):
                kids = [n]
                sk = A.skeleton(d)
                for m in sk["order"]:
                    if sk["bones"][m]["parent"] in kids:
                        kids.append(m)
                for k in kids:
                    self.bone(d, k)["world_position"]["value"][2] += 0.0006
        self.assertEqual(self.d2(("MODEL-T1", "MODEL-T2", "MODEL-T1R"), change)["verdict"], "INVESTIGATE-DRIFT")


class Repeats(Altered):
    def test_contradictory_repeats_and_wrong_fixtures(self):
        def leaf(d):
            self.bone(d, "bip_index_2_L")["world_position"]["value"][0] += 0.5

        def local(d):
            self.bone(d, "bip_index_2_L")["local_position"]["value"][0] += 0.5

        def model(d):
            self.physical(d, 1.5000001192092896)

        def placement(d):
            d["body"]["model"]["state"]["local_position"]["value"][0] += 1.0

        def extra_scale(d):
            self.bone(d, "bip_head")["scale"] = {"status": "READ", "value": 1.1}

        def override(d):
            self.bone(d, "bip_head")["has_override_parent"] = {"status": "UNREADABLE", "error": "x"}
        for label in ("FRESH-T1", "MODEL-T2", "MODEL-T1R", "COMB-T2", "COMB-T1R"):
            for change in (leaf, local, model, placement, extra_scale, override):
                self.assertEqual(self.d2(label, change)["verdict"], "INCONCLUSIVE", (label, change.__name__))
        self.assertEqual(self.d2("COMB-T1", leaf)["verdict"], "INCONCLUSIVE")     # one bad take of three contradicts
        self.assertEqual(self.d2("BASE-T1", extra_scale)["verdict"], "INCONCLUSIVE")

    STATIC = ("FRESH-T1", "MODEL-T1", "MODEL-T2", "MODEL-T1R", "COMB-T1", "COMB-T2", "COMB-T1R")

    def test_c_the_model_may_not_move_in_the_world(self):
        """Astra finding C: the scene parent and every world transform moved together, all locals unchanged."""
        def moved(by):
            def change(d):
                for st in [d["body"]["ancestors"][0], d["body"]["model"]["state"]] + [b["state"] for b in d["body"]["bones"]]:
                    st["world_position"]["value"][0] += by
                d["body"]["ancestors"][0]["local_position"]["value"][0] += by
            return change

        def turned(d):                               # about the model's own origin, so only orientations and bones move
            q, b = list(F.turn(2, 5.0)), d["body"]
            P = list(b["model"]["state"]["world_position"]["value"])
            for st in [b["ancestors"][0], b["model"]["state"]] + [x["state"] for x in b["bones"]]:
                p = [x - y for x, y in zip(st["world_position"]["value"], P)]
                st["world_position"]["value"] = [x + y for x, y in zip(F.rot(q, p), P)]
                st["world_orientation"]["value"] = M.qmul(q, st["world_orientation"]["value"])

        def parent(d):
            d["body"]["ancestors"][0]["dag"]["handle"] += 1
        for labels in (self.STATIC[4:], self.STATIC[1:4], self.STATIC[:1], self.STATIC):
            for change in (moved(5.0), turned, parent):
                r = self.d2(labels, change)
                self.assertEqual((r["verdict"], r["failed"]), ("INCONCLUSIVE", []), labels)
                self.assertTrue(any("world placement" in p or "scene node" in p for p in r["inconclusive"]))
        obs = dict(self.obs)
        for label in self.STATIC[4:]:
            obs[label] = copy.deepcopy(obs[label])
            moved(5.0)(obs[label])
        self.assertEqual(A.analyze_d1(obs)["verdict"], "CONSISTENT")              # D1 alone cannot see it
        self.assertEqual(self.d2(self.STATIC[4:], moved(0.0009))["verdict"], "PASS")
        self.assertEqual(self.d2(self.STATIC[4:], moved(0.0011))["verdict"], "INCONCLUSIVE")

    def test_d_static_chain_identity_blocks_d2(self):
        """Astra finding D: one element replaced consistently inside one observation, every number unchanged."""
        def element(d, which):
            o = d["body"]["scale_chains"][0]["outputs"][0]
            i = o["inputs"][0]
            return {"expression": o["source"]["handle"], "control": i["control"]["handle"], "input": i["channel"],
                    "output": o["channel"]}[which]

        def swap(which):
            def change(d):
                old = element(d, which)

                def walk(x):
                    if isinstance(x, dict):
                        return dict((k, 999999 if k in ("handle", "channel") and v == old else walk(v))
                                    for k, v in x.items())
                    return [walk(v) for v in x] if isinstance(x, list) else x
                new = walk(d)
                d.clear()
                d.update(new)
            return change

        def extra(d):
            c = copy.deepcopy(d["body"]["scale_chains"][0])
            c["target"]["name"] = "bip_head"
            d["body"]["scale_chains"].append(c)
        for which in ("expression", "control", "input", "output"):
            r1, r2 = self.d1("MODEL-T2", swap(which)), self.d2("MODEL-T2", swap(which))
            self.assertEqual((r1["verdict"], r2["verdict"]), ("INCONCLUSIVE", "INCONCLUSIVE"), which)
            self.assertTrue(any("elements changed" in p for p in r2["inconclusive"]), which)
            self.assertEqual(r1["targets"]["rootTransform"]["verdict"], "CONSISTENT", which)     # each report is clean
        self.assertEqual(self.d2("COMB-T1R", swap("expression"))["verdict"], "INCONCLUSIVE")
        self.assertEqual(self.d2("FRESH-T1", swap("expression"))["verdict"], "INCONCLUSIVE")
        self.assertEqual(self.d2("MODEL-T2", extra)["verdict"], "INCONCLUSIVE")
        # the keyed challenge stays outside D2
        self.assertEqual((self.d1("KEYED-T1", swap("expression"))["verdict"],
                          self.d2("KEYED-T1", swap("expression"))["verdict"]), ("INCONCLUSIVE", "PASS"))

    def test_a_clock_finding_alone_does_not_block_d2(self):
        def clock(d):
            self.channel(d, "scaled_rootTransform_scale_channel")["clock_ticks"]["value"] += 91

        def stale(d):
            d["body"]["scale_chains"][0]["outputs"][0]["source_attributes"]["value"]["value"] = 0.123
        self.assertEqual((self.d1("COMB-T1", clock)["verdict"], self.d2("COMB-T1", clock)["verdict"]),
                         ("INVESTIGATE", "PASS"))
        self.assertEqual((self.d1("COMB-T1", stale)["verdict"], self.d2("COMB-T1", stale)["verdict"]),
                         ("INVESTIGATE", "INCONCLUSIVE"))

    def test_unmoved_fixture_is_inconclusive(self):
        obs = dict(self.obs)
        obs["BASE-T1"] = obs["REF-T1"]
        self.assertEqual(A.analyze_d2(obs)["verdict"], "INCONCLUSIVE")


class Admission(Altered):
    def setUp(self):
        """The loader reads every file's bytes each time; only the parsing of identical bytes is remembered."""
        Altered.setUp(self)
        real, seen = A.read_json, {}
        self.addCleanup(setattr, A, "read_json", real)

        def cached(path):
            with open(path, "rb") as f:
                data = f.read()
            if data not in seen:
                seen[data] = json.loads(data.decode("utf-8"))
            return seen[data]
        A.read_json = cached

    def test_admission(self):
        """One good run, one file altered at a time and then put back."""
        run = os.path.join(self.tmp, "r")
        shutil.copytree(self.good_run, run)

        def rewrite(change, label="MODEL-T1", take=2):
            path = os.path.join(run, "observations", "%s.take%d.json" % (label, take))
            with open(path, "rb") as f:
                original = f.read()
            d = read_json(path)
            if change(d) == "delete":
                os.remove(path)
            else:
                with open(path, "wb") as f:
                    f.write(json.dumps(d).encode())
            problems = A.load(run)[1]
            with open(path, "wb") as f:
                f.write(original)
            return problems

        def unsettled(d):
            d["body"]["model"]["state"]["scale"]["value"] = 1.4999
        def setter(value, *path):
            def change(d):
                for k in path[:-1]:
                    d = d[k]
                d[path[-1]] = value
            change.__name__ = str("/".join(map(str, path)))
            return change
        lost = {"status": "UNREADABLE", "error": "x"}
        changes = [unsettled, lambda d: "delete", setter(False, "complete"), setter("other", "run_id"), setter(["x"], "problems"),
                   setter(1, "pid"), setter("0" * 64, "digest_after", "sha256"), setter(["x"], "digest_before", "unreadable"),
                   setter("E:\\x.dmx", "session_before", "document"), setter(lost, "session_after", "selection"),
                   setter(lost, "session_before", "undo", "item_count"), setter(lost, "session_before", "document_dirty"),
                   setter(3, "session_after", "timeline_mode", "value"), setter(7, "session_before", "head_ticks"),
                   setter(7, "body", "shot", "handle"), setter(7, "body", "channels_clip", "handle"),
                   setter("engineer2", "body", "animation_set", "name"), setter("models/x.mdl", "body", "model", "model_name", "value"),
                   setter(5, "body", "model", "checksum", "value"), setter([], "body", "bones"), setter(None, "body"),
                   setter(0, "body", "time", "t_chan"), setter(1, "body", "time", "t_doc_reverse"), setter(1, "take"),
                   setter("BASE-T1", "label"), setter("bip_x", "body", "bones", 3, "name")]
        self.assertEqual(A.load(run)[1], [])
        for change in changes:
            self.assertTrue(rewrite(change), change.__name__)

        def both(label, change):                     # the same change in both takes: only cross-label checks can see it
            old = {}
            for n in (1, 2):
                path = os.path.join(run, "observations", "%s.take%d.json" % (label, n))
                with open(path, "rb") as f:
                    old[path] = f.read()
                d = json.loads(old[path].decode())
                change(d)
                with open(path, "wb") as f:
                    f.write(json.dumps(d).encode())
            r = A.analyze(run)
            for path in old:
                with open(path, "wb") as f:
                    f.write(old[path])
            self.assertTrue(r["evidence_problems"])
            self.assertEqual((r["D1"]["verdict"], r["D2"]["verdict"]), ("INCONCLUSIVE", "INCONCLUSIVE"))

        def later(d):
            for w in ("session_before", "session_after"):
                d[w]["head_ticks"] += 1
            for k in d["body"]["time"]:
                d["body"]["time"][k] += 1

        def digest(d):
            d["digest_before"]["sha256"] = d["digest_after"]["sha256"] = "0" * 64

        def malformed(d):
            d["body"]["scale_chains"] = [{}]
        for label, change in (("MODEL-T1R", later), ("COMB-T2", digest), ("COMB-T1", malformed),
                              ("COMB-T1", setter(1, "pid"))):
            both(label, change)

        folder = os.path.join(run, "observations")
        source = os.path.join(folder, "MODEL-T1.take2.json")
        for extra in ("MODEL-T1.take3.json", "EXTRA-T1.take1.json", "notes.txt"):
            shutil.copy(source, os.path.join(folder, extra))
            self.assertTrue(A.load(run)[1], extra)
            os.remove(os.path.join(folder, extra))
        with open(os.path.join(run, "STOP.json"), "wb") as f:
            f.write(b"{}")
        self.assertTrue(A.load(run)[1])
        os.remove(os.path.join(run, "STOP.json"))
        self.assertEqual(A.load(run)[1], [])
        os.remove(os.path.join(run, "evidence", "post.json"))
        self.assertTrue(A.load(run)[1])

    def test_b_missing_evidence_equal_in_both_takes(self):
        """Astra finding B: equally missing values once compared as matching evidence."""
        run = os.path.join(self.tmp, "b")
        shutil.copytree(self.good_run, run)
        paths = [os.path.join(run, "observations", "BASE-T1.take%d.json" % n) for n in (1, 2)]
        originals = [read_json(p) for p in paths]

        def problems(change, whole=False):
            for path, d in zip(paths, originals):
                d = copy.deepcopy(d)
                change(d)
                with open(path, "wb") as f:
                    f.write(json.dumps(d).encode())
            if not whole:
                return A.load(run)[1]
            r = A.analyze(run)
            self.assertEqual((r["D1"]["verdict"], r["D2"]["verdict"]), ("INCONCLUSIVE", "INCONCLUSIVE"))
            return r["evidence_problems"]

        def no_digest(d):
            del d["digest_before"]["sha256"], d["digest_after"]["sha256"]

        def no_dirty_value(d):                       # the READ status stays
            del d["session_before"]["document_dirty"]["value"], d["session_after"]["document_dirty"]["value"]

        def digests(v):
            return lambda d: [d[w].update(sha256=v) for w in ("digest_before", "digest_after")]

        def session(key, v, name=None):
            def change(d):
                for w in ("session_before", "session_after"):
                    if name is None:
                        d[w][key] = v
                    else:
                        d[w][key][name] = v
            return change
        self.assertTrue(problems(no_digest, whole=True))
        self.assertTrue(problems(no_dirty_value, whole=True))
        for v in (None, "", "0" * 63, "G" * 64, 7):
            self.assertTrue(problems(digests(v)), v)
        for name in ("enabled", "can_undo", "can_redo", "undo_desc", "redo_desc", "item_count"):
            for bad in ({"status": "READ"}, {"status": "READ", "value": None}, {"status": "READ", "value": []}, {}, None):
                self.assertTrue(problems(session("undo", bad, name)), (name, bad))
            self.assertTrue(problems(lambda d: [d[w]["undo"].update(other=d[w]["undo"].pop(name))
                                                for w in ("session_before", "session_after")]), name)
        for key, bad in (("document_dirty", {"status": "READ", "value": "yes"}), ("selection", {"status": "READ"}),
                         ("selection", {"status": "READ", "value": [{}]}), ("timeline_mode", {"status": "READ", "value": 2.0}),
                         ("head_seconds", None), ("document_root", None), ("current_shot", None)):
            self.assertTrue(problems(session(key, bad)), (key, bad))
        for change in (lambda d: d["checks"].update(other=d["checks"].pop("session_unchanged")),
                       lambda d: [d[w].update(channels=None) for w in ("digest_before", "digest_after")],
                       lambda d: [d[w].pop("unreadable") for w in ("digest_before", "digest_after")],
                       lambda d: d["body"]["clip_frame"]["offset_ticks"].pop("value"),
                       lambda d: d["body"]["bones"][5]["state"]["world_position"].update(value=[float("nan")] * 3)):
            self.assertTrue(problems(change))
        self.assertEqual(problems(lambda d: None), [])

    def test_one_mapped_time_everywhere_is_refused(self):
        run = os.path.join(self.tmp, "one_time")
        S.make_run(run)
        old = S.T2
        S.T2 = S.T1
        self.addCleanup(setattr, S, "T2", old)
        S.perform(run)
        S.T2 = old
        self.assertTrue(any("two distinct" in p for p in A.load(run)[1]))


class Maths(unittest.TestCase):
    def test_routes_agree_and_invert_nothing(self):
        rnd = random.Random(20261225)
        for _ in range(300):
            a, m, S_ = ([0.0] * 3, [0.0, 0.0, 0.0, 1.0], 1.0), M.matrix([0.0] * 3, [0.0, 0.0, 0.0, 1.0], 1.0), 1.0
            for _ in range(6):
                l = ([rnd.uniform(-50, 50) for _ in range(3)], [rnd.gauss(0, 1) for _ in range(4)], rnd.uniform(.3, 3))
                a, m, S_ = M.compose(a, l), M.mmul(m, M.matrix(*l)), S_ * l[2]
            self.assertLess(M.distance(a[0], M.matrix_position(m)), 1e-8)
            self.assertLess(M.matrix_angle_deg(m, a[1]), 1e-6)
            self.assertLess(abs(M.matrix_scale(m) / S_ - 1), 1e-10)

    def test_known_values(self):
        h = math.sqrt(0.5)
        p, q, s = M.compose(([10.0, 0.0, 0.0], [0.0, 0.0, h, h], 1.5), ([2.0, 0.0, 0.0], [0.0, 0.0, 0.0, 1.0], 2.0))
        self.assertLess(M.distance(p, [10.0, 3.0, 0.0]), 1e-12)          # +90 deg about Z turns X into Y
        self.assertEqual(s, 3.0)
        self.assertAlmostEqual(M.angle_deg([0, 0, 0, 1], F.turn(0, 0.01)), 0.01, 7)
        self.assertEqual(M.ulps32(1.0, 1.0 + 2 ** -23), 1)
        self.assertEqual(M.ulps32(-0.0, 0.0), 0)

    @staticmethod
    def fixture(model, bones):
        order, S_ = [], {None: 1.0}
        while len(order) < len(bones):
            for n in sorted(bones):
                if n not in order and (bones[n]["parent"] is None or bones[n]["parent"] in order):
                    order.append(n)
                    S_[n] = S_[bones[n]["parent"]] * bones[n]["s"]
        return {"model": model, "bones": bones, "order": order, "S": S_}

    def test_native_unscaled_engineer(self):
        d = read_json(os.path.join(S.HERE, "engineer_skeleton.json"))

        def row(b):
            return {"p": b["local_position"], "q": b["local_orientation"], "s": 1.0, "P": b["world_position"],
                    "Q": b["world_orientation"], "parent": b.get("parent")}
        r = A.residuals(self.fixture(row(d["model"]), dict((b["name"], row(b)) for b in d["bones"])))
        print("\n  native Engineer (EC-1): model->bone max %.8f units, %.8f deg" % (
            r["model_quaternion"]["position"]["max"], r["model_quaternion"]["orientation"]["max"]))
        self.assertTrue(all(r[k]["within_limits"] for k in r if k != "route_disagreement"))

    def test_astra_table_is_reproduced(self):
        if not os.path.isdir(FIXTURES):
            self.skipTest("the repository fixtures are not available")
        for name, (most, omitted) in sorted(ASTRA.items()):
            d = read_json(os.path.join(FIXTURES, name + ".json"))

            def row(b):
                f = b["scale"]
                return {"p": b["local_position"], "q": b["local_orientation"], "s": f.get("value", 1.0),
                        "P": b["world_position"], "Q": b["world_orientation"], "parent": b.get("parent")}
            sk = self.fixture(row(d["model"]), dict((n, row(b)) for n, b in d["bones"].items()))
            r = A.residuals(sk)
            plain = dict(sk, bones=dict((n, dict(b, s=1.0)) for n, b in sk["bones"].items()),
                         S=dict((n, 1.0) for n in sk["S"]))
            count = 0
            for n in sk["order"]:
                b, p = plain["bones"][n], plain["bones"][n]["parent"]
                up = sk["model"] if p is None else sk["bones"][p]
                count += M.distance(M.compose((up["P"], up["Q"], 1.0), (b["p"], b["q"], 1.0))[0], b["P"]) > 0.001
            print("\n  %s: edge %.8f units, %.8f deg; model %.8f units; %d edges need the scale (Astra %.8f, %d)" % (
                name, r["edge_quaternion"]["position"]["max"], r["edge_quaternion"]["orientation"]["max"],
                r["model_quaternion"]["position"]["max"], count, most, omitted))
            self.assertAlmostEqual(r["edge_quaternion"]["position"]["max"], most, 8)
            self.assertTrue(all(r[k]["within_limits"] for k in r if k != "route_disagreement"))


@unittest.skipIf(sys.version_info[0] == 2, "the run tool is Python 3")
class RunTool(Case):
    STARTER = b"<!-- dmx encoding binary 5 format sfm_session 22 -->\n synthetic starter"

    def setUp(self):
        Case.setUp(self)
        sys.path.insert(0, os.path.join(KIT, "tools"))
        import run_tool
        self.T = run_tool
        self.running, self.key, self.native_running = False, "layout", run_tool.sfm_running
        for name, fake in (("sfm_running", lambda: self.running), ("registry", lambda key: self.key),
                           ("READ_TRIES", 1)):
            self.addCleanup(setattr, run_tool, name, getattr(run_tool, name))
            setattr(run_tool, name, fake)
        self.tmp = os.path.realpath(self.tmp)
        self.game, self.new = os.path.join(self.tmp, "game"), os.path.join(self.tmp, "new_run")
        self.markers = os.path.join(self.tmp, "markers")
        for d in (os.path.join(self.game, "cfg"), self.markers):
            os.makedirs(d)
        self.put("cfg/config.cfg", b"a")
        self.put("cfg/other.cfg", b"b")
        self.put("engineer.mdl", b"m")
        self.put("appid.txt", b"1")
        self.config = os.path.join(self.tmp, "c.json")
        model = os.path.join(self.game, "engineer.mdl")
        with open(self.config, "w") as f:
            json.dump({"format": "D1D2-config-v1", "run": self.new, "sfm_exe": model,
                       "observer_sha256": run_tool.sha(S.OBSERVER),
                       "model": {"path": model, "sha256": run_tool.sha(model), "name": "models/player/engineer.mdl",
                                 "checksum": 1732717760},
                       "protected": [{"path": self.game, "mode": "hash", "backup": True}], "registry_key": "K",
                       "incidental_proven": [os.path.join(self.game, "cfg", "config.cfg")],
                       "incidental_probable": [os.path.join(self.game, "appid.txt")], "session_name": "d1d2_x",
                       "autosave_marker_folders": [self.markers], "min_free_gb": 0}, f)

    def put(self, rel, data):
        with open(os.path.join(self.game, rel), "wb") as f:
            f.write(data)

    def session(self, data=STARTER, name="d1d2_x.dmx"):
        with open(os.path.join(self.new, "sessions", name), "wb") as f:
            f.write(data)

    def command(self, *words):
        old, sys.stdout = sys.stdout, open(os.devnull, "w")
        try:
            return self.T.main(["x", self.config] + list(words))
        finally:
            sys.stdout.close()
            sys.stdout = old

    def start(self):
        self.assertEqual((self.command("pre"), self.command("ready")), (0, 0))
        self.running = True

    def observations(self, n=24):
        for k in range(n):
            open(os.path.join(self.new, "observations", "%d.json" % k), "wb").close()

    def through(self, checkpoints):
        self.start()
        for n in range(1, checkpoints + 1):
            if n == 2:
                self.session()
            if n == 3:
                self.observations()
            self.assertEqual(self.command("during"), 0, n)

    def stopped(self):
        """The checkpoint stops, and nothing afterwards can clear it."""
        self.assertEqual(self.command("during"), 1)
        self.assertTrue(os.path.isfile(os.path.join(self.new, "STOP.json")))

    def post(self, *words):
        self.running = False
        self.command("post", *words)
        return read_json(os.path.join(self.new, "evidence", "post.json"))

    def test_a_whole_clean_run(self):
        self.assertEqual(self.command("check"), 0)
        self.assertFalse(os.path.exists(self.new))
        self.through(3)
        self.key = "another layout"                  # the registry is reported only
        self.session(b"any", "d1d2_x.autosave")
        self.assertTrue(self.post()["pass"])
        self.assertEqual(self.command("post"), 1)    # recorded once
        self.assertRaises(SystemExit, self.command, "pre")                        # a run folder is never reused

    def test_readable_rewrites_of_proven_files_continue(self):
        self.start()
        self.put("cfg/config.cfg", b"rewritten by SFM")
        self.assertEqual(self.command("during"), 0)
        with open(os.path.join(self.game, "cfg", "config.cfg"), "rb") as f:
            self.assertEqual(f.read(), b"rewritten by SFM")                       # never restored

    def test_deleted_proven_file_stops(self):                                     # Astra: this once yielded CONTINUE
        self.start()
        os.remove(os.path.join(self.game, "cfg", "config.cfg"))
        self.stopped()

    def test_unreadable_proven_file_stops(self):                                  # and so did this
        self.start()
        real = self.T.sha

        def sha(path):
            if path.endswith("config.cfg"):
                raise PermissionError(path)
            return real(path)
        self.T.sha = sha
        self.addCleanup(setattr, self.T, "sha", real)
        self.stopped()

    def test_a_listed_files_are_fully_hashed_at_any_size(self):
        """Astra finding A: demoheader.tmp in a metadata folder grew past 1 MiB, unreadable, and yielded CONTINUE."""
        big = self.T.SMALL + 1
        demo, dump = os.path.join(self.game, "demoheader.tmp"), os.path.join(self.game, "crash.mdmp")
        c = read_json(self.config)
        c["protected"] = [{"path": self.game, "mode": "meta"}]
        c["incidental_proven"].append(demo)
        with open(self.config, "w") as f:
            json.dump(c, f)
        self.put("demoheader.tmp", b"small")
        self.put("crash.mdmp", b"d" * big)
        real, read = self.T.sha, []
        self.addCleanup(setattr, self.T, "sha", real)

        def sha(path, broken=()):
            read.append(path)
            if path in broken:
                raise PermissionError(path)
            return real(path)
        self.T.sha = sha
        self.start()
        self.assertNotIn(dump, read)                 # the lightweight policy for other large files stays
        self.put("demoheader.tmp", b"x" * big)
        self.assertEqual(self.command("during"), 0)  # large but readable: still a proven rewrite
        after = read_json(os.path.join(self.new, "evidence", "checkpoint_1.json"))["differences"]["incidental_proven"]
        self.assertEqual([x["after"] for x in after], ["sha256:" + real(demo)])
        self.session()
        self.T.sha = lambda path: sha(path, (demo,))
        self.stopped()
        self.T.sha = sha
        self.assertEqual(self.command("during"), 1)  # permanent
        shutil.rmtree(self.new)
        self.running = False
        self.start()                                 # now large at the baseline: a same-size, same-time edit is seen
        st = os.stat(demo)
        self.put("demoheader.tmp", b"y" * big)
        os.utime(demo, ns=(st.st_atime_ns, st.st_mtime_ns))
        self.assertEqual(self.command("during"), 0)
        r = read_json(os.path.join(self.new, "evidence", "checkpoint_1.json"))
        self.assertEqual(len(r["differences"]["incidental_proven"]), 1)
        os.remove(demo)
        self.session()
        self.stopped()

    def test_other_changes_stop(self):
        def added():
            self.put("new.txt", b"n")

        def changed():
            self.put("cfg/other.cfg", b"X")

        def probable_removed():
            os.remove(os.path.join(self.game, "appid.txt"))

        def root_gone():
            os.rename(self.game, self.game + "_moved")
            self.addCleanup(os.rename, self.game + "_moved", self.game)
        for n, change in enumerate((added, changed, probable_removed, root_gone)):
            if n:
                shutil.rmtree(self.new)
                self.put("cfg/other.cfg", b"b")
                self.put("appid.txt", b"1")
            self.running = False
            self.start()
            change()
            self.stopped()

    def test_failed_commands_never_give_permission(self):
        def fail(*_):
            raise self.T.Failed("no answer")
        for name in ("sfm_running", "registry"):
            real = getattr(self.T, name)
            setattr(self.T, name, fail)
            self.assertEqual([self.command(x) for x in ("check", "pre", "ready", "post")], [1] * 4)
            setattr(self.T, name, real)
        self.assertFalse(os.path.exists(self.new))
        for name in ("sfm_running", "registry", "inventory"):
            self.running = False
            self.start()
            real = getattr(self.T, name)
            setattr(self.T, name, fail)
            self.stopped()
            setattr(self.T, name, real)
            self.assertEqual(self.command("during"), 1)
            shutil.rmtree(self.new)

    def test_recovery_locations(self):
        self.start()
        os.rename(self.markers, self.markers + "_gone")
        self.stopped()                               # an expected location that cannot be read
        shutil.rmtree(self.new)
        self.running = False
        self.assertEqual(self.command("pre"), 1)
        os.rename(self.markers + "_gone", self.markers)
        marker = os.path.join(self.markers, "user.sfm_autosave.loc")
        open(marker, "wb").close()
        self.assertRaises(SystemExit, self.command, "pre")
        os.remove(marker)
        self.put("cfg/D1D2_X.dmx", b"an original")   # the scratch name exists elsewhere
        self.assertRaises(SystemExit, self.command, "pre")
        self.assertFalse(os.path.exists(self.new))

    def test_the_process_query_needs_positive_evidence(self):
        class Result(object):
            def __init__(self, code, out):
                self.returncode, self.stdout = code, out
        query = self.T.__dict__["subprocess"]
        real, me = query.run, '"python.exe","%d","Console","1","1 K"\n' % os.getpid()
        self.addCleanup(setattr, query, "run", real)
        native = self.native_running
        for code, out, want in ((0, me, False), (0, me + '"sfm.exe","4","Console","1","1 K"\n', True), (1, me, None),
                                (0, "", None), (0, "INFO: No tasks are running", None)):
            query.run = lambda *a, **k: Result(code, out)
            if want is None:
                self.assertRaises(self.T.Failed, native)
            else:
                self.assertEqual(native(), want)

    def test_a_probable_write_pauses_for_review(self):
        self.start()
        self.put("appid.txt", b"2")
        self.assertEqual((self.command("during"), self.command("during")), (1, 1))
        self.assertFalse(os.path.exists(os.path.join(self.new, "STOP.json")))
        self.put("appid.txt", b"3")                  # not what was shown for review
        self.assertEqual(self.command("during", "reviewed"), 1)
        self.assertEqual(self.command("during", "reviewed"), 0)
        self.session()
        self.assertEqual(self.command("during"), 0)  # the same reviewed state needs no second review
        self.observations()
        self.put("appid.txt", b"4")
        self.assertEqual((self.command("during"), self.command("during", "reviewed")), (1, 0))
        self.assertTrue(self.post()["pass"])

    def test_scratch_identity(self):
        def wrong():
            self.session(name="d1d2_y.dmx")

        def beside():
            self.session()
            self.session(name="d1d2_y.autosave")

        def saved():
            self.session(self.STARTER + b"DmeAnimationSet")

        def not_dmx():
            self.session(b"text")

        def subfolder():
            self.session()
            os.makedirs(os.path.join(self.new, "sessions", "sub"))
        for change in (wrong, beside, saved, not_dmx, subfolder):
            self.running = False
            self.through(1)
            change()
            self.stopped()
            shutil.rmtree(self.new)
        self.running = False
        self.start()
        self.session()                               # a session before checkpoint 1
        self.stopped()

    def test_the_starter_is_bound_from_checkpoint_2(self):
        self.through(2)
        self.observations()
        self.session(self.STARTER + b"changed")
        self.stopped()
        shutil.rmtree(self.new)
        self.running = False
        self.through(3)
        os.remove(os.path.join(self.new, "sessions", "d1d2_x.dmx"))
        self.assertFalse(self.post()["pass"])

    def test_r5_an_absent_starter_is_accepted_and_bound(self):
        """Run r4-01: SFM had the scratch session open but had written no file, which could only STOP."""
        path = os.path.join(self.new, "sessions", "d1d2_x.dmx")
        self.start()
        self.assertEqual((self.command("during"), self.command("during")), (0, 0))
        record = read_json(os.path.join(self.new, "evidence", "checkpoint_2.json"))
        self.assertEqual((record["starter_sha256"], record["scratch_sessions"]), (self.T.ABSENT, []))
        self.session(b"any", "d1d2_x.autosave")      # its own autosave may appear alone
        self.observations()
        self.assertEqual(self.command("during"), 0)
        self.assertTrue(self.post()["pass"])
        for data in (self.STARTER, self.STARTER + b"DmeAnimationSet"):            # one that appears later is a STOP
            shutil.rmtree(self.new)
            self.running = False
            self.start()
            self.assertEqual((self.command("during"), self.command("during")), (0, 0))
            self.observations()
            self.session(data)
            self.stopped()
            os.remove(path)
            self.assertFalse(self.post()["pass"])
        shutil.rmtree(self.new)                      # and so it is between checkpoint 3 and post
        self.running = False
        self.start()
        self.assertEqual((self.command("during"), self.command("during")), (0, 0))
        self.observations()
        self.assertEqual(self.command("during"), 0)
        self.session()
        self.assertFalse(self.post()["pass"])

    def test_stop_is_permanent(self):
        self.start()
        self.put("new.txt", b"n")
        self.stopped()
        os.remove(os.path.join(self.game, "new.txt"))                             # everything looks clean again
        with open(os.path.join(self.new, "STOP.json"), "rb") as f:
            first = f.read()
        self.assertEqual((self.command("during"), self.command("during", "reviewed")), (1, 1))
        with open(os.path.join(self.new, "STOP.json"), "rb") as f:
            self.assertEqual(f.read(), first)
        self.session()
        r = self.post()
        self.assertFalse(r["pass"])
        self.assertTrue(any("nothing after a STOP" in p for p in r["problems"]))

    def test_exactly_three_checkpoints(self):
        self.through(3)
        self.stopped()                               # there is no fourth
        shutil.rmtree(self.new)
        self.running = False
        self.through(2)
        self.assertFalse(self.post()["pass"])
        shutil.rmtree(self.new)
        self.assertEqual(self.command("pre"), 0)
        self.running = True
        self.stopped()                               # ready was skipped

    def test_ready_verifies_copies_and_refuses_a_used_folder(self):
        self.assertEqual((self.command("pre"), self.command("ready")), (0, 0))
        copy_ = os.path.join(self.new, "pre_run", "housekeeping", "00_config.cfg")
        with open(copy_, "wb") as f:
            f.write(b"damaged")
        self.assertEqual(self.command("ready"), 1)
        with open(copy_, "wb") as f:
            f.write(b"a")
        self.assertEqual(self.command("ready"), 0)
        self.put("cfg/config.cfg", b"even a known SFM write")
        self.assertEqual(self.command("ready"), 1)
        self.put("cfg/config.cfg", b"a")
        self.session()
        self.assertEqual(self.command("ready"), 1)

    def test_pre_refuses_a_bad_housekeeping_copy(self):
        real = self.T.shutil.copy2
        self.addCleanup(setattr, self.T.shutil, "copy2", real)

        def bad(a, b, **k):
            with open(b, "wb") as f:
                f.write(b"truncated")
        self.T.shutil.copy2 = bad
        self.assertRaises(SystemExit, self.command, "pre")
        self.T.shutil.copy2 = real
        self.assertEqual(self.command("ready"), 1)

    def test_refuses_an_overlapping_run_folder_and_post_while_open(self):
        self.through(3)
        self.assertEqual(self.command("post"), 1)
        self.assertFalse(os.path.exists(os.path.join(self.new, "evidence", "post.json")))
        self.running = False
        c = read_json(self.config)
        c["run"] = os.path.join(self.game, "run")
        with open(self.config, "w") as f:
            json.dump(c, f)
        self.assertRaises(SystemExit, self.command, "pre")
        self.assertFalse(os.path.exists(c["run"]))


if __name__ == "__main__":
    unittest.main()
