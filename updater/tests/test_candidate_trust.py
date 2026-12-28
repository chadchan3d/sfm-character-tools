# -*- coding: utf-8 -*-
"""Production trust and candidate identity for Updater v0.1.1 (focused, offline; TEST-ONLY).

Successor of test_production_trust.py for this candidate. That test stays unchanged with its result (16/20): its
base predates v1.1.0, and it pins backend.py and recovery.py to versions that the approved Installation Process
Detection and Waiting Amendment (revision 2) replaced. Every check of keys, signatures, seams and unchanged
components is repeated here; the identities below are the approved ones, against the published v1.1.0 release.

usage: <Python 3.10 with cryptography> -E -s -B updater/tests/test_candidate_trust.py --release-zip ZIP
  ZIP is the published SFM.Character.Tools.v1.1.0.zip. It is only read. No private key is used.
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import zipfile

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
UPDATER = os.path.dirname(HERE)
REPO = os.path.dirname(UPDATER)
sys.path.insert(0, UPDATER)

from cryptography.hazmat.primitives import serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey  # noqa: E402

from sfm_character_tools_updater import VERSION, hooks, official  # noqa: E402
from sfm_character_tools_updater.compat import inventory, profile  # noqa: E402
from sfm_character_tools_updater.messages import Stop  # noqa: E402

PRODUCTION_KEY_ID = "ed25519-5d879134807dff6d"
PRODUCTION_PUBLIC = "7f2b9a53fcad0a7818ef5be52ed9fdc8826ac51e3923db30461ddbc96539dba1"
BASE = "1a19306"  # last commit of the v1.1.0 line before the installation UX correction
PKG = "updater/sfm_character_tools_updater/"
# Everything in the application that differs from BASE, exactly.
CHANGED = {
    "__init__.py": "c5f8ecf8294e237f15167c720d404f1c542a79885ce0164f92a0425002005861",
    "backend.py": "91972b8c822a6de169128651c424ae5215505646404ecdab60ba62ee5fd010ea",
    "gui/admission.py": "69830c14687c23a7e96d1252464b4df6db802dfd0b3fb9dd0d390f8299ae4dff",
    "gui/app.py": "24f723de0dc062b056667b477d55c810c6626a97fef2c28fc3eb93ac1ba47126",
    "hooks.py": "cd3faa106c38ab469c4fd6525296fe3585f4592299195b4bdf6c75ae6084a01b",
    "messages.py": "49d3de4ae70994ceb18259de461a385ef2cc5e14a0a942334cc68ee0c2ac366e",
    "process_gate.py": "11688601d2e66448f64cab1e9cbdaa40beef4010844b502dac3716ab202d89ce",
    "recovery.py": "bfe04018fb4bd5060b0d0cad37d8444b8c72ebd829c08a8730cf37e013984908",
    "supervisor.py": "ebf3ad85a455ab82918a4c7cf5c44955b908445177427cd7654e7b8ed587beb7",
    "user_backup.py": "ba9355c26928cc113b427dfca098909a08da778aed09f3ad6624236d7604ba00",
    "worker.py": "74804a91a8862c0ef9473cebc4eef4fa20f3f2538c13de2ab42f8467679fa4f8",
}
# Unchanged since BASE. The path is checked with git, the identity by hash.
OFFICIAL_SHA = "4c84e6083b30f1a103d50170b7c61d1de19a8192eb77c0af11b6240946700306"
RECIPE = {"updater/packaging/build.py": "b02e18c96cd402a71470644dadadb769da435f9f5d6c7889a23c87d40b1eca32",
          "updater/packaging/sct_updater.spec": "e6f814603e8b96f334aa6160556810362d03e8b4297d209a4aab98a6b0abdc2b",
          "updater/packaging/requirements-build.txt":
          "75e47808eef5854c5d9db4570413061484aff87ff4824397f82e9dcdda9b69f5"}
UNCHANGED = ("updater/packaging", "updater/release_tools", "updater/menu", "updater/tests/test_production_trust.py",
             "tools/sfm_master_sidecar", "tools/sfm_master_core.py", "tests/sidecar/qualification/candidate_b2c_correction2",
             "tests/sidecar/qualification/candidate_b2c_correction6", "sfm_defaultanimationgroups.txt", "cpm", "release")
OLD_TEST_SHA = "89bba5aea012dc339f4fac633d36c3c8e99c6be939c3df56eb356cf27d1dcde1"

ZIP_SHA = "0f64eb1306a57f7065db6dcc8419e7e909525a9057af1ee67dce0c8fcc6b8b57"
INVENTORY_SHA = "15db1c1aa9a53f59c82c5068d7b60a741f9a35b8de641080311d2ac33864f948"
V1_SPEC = "updater/release_tools/character_tools_software_v1.json"
V1_SPEC_SHA = "769a85772d24339bdc2614c4a9ddfd383c5d8bcce9c3b3399745414d84381da6"
V110_DIFFERENCES = {  # v1.1.0 inventory against the 31-file v1.0.0 spec
    "scripts/ChadChan3D_CPM/SFM_Character_Preset_Manager.py":
    "b89af5a8e8e86e65352a34803aef84b751c42082aecb58be250149da39e02525",
    "scripts/SFM Character Tools/cpm_pose_profiles_v1.json":
    "f445d5ef7fb183e6bcae3099b3812ffd2363213911605134231c2a1f708d6d00",
    "scripts/SFM Character Tools/cpm_body_profiles_v1.json":
    "a2254930489772c024a42d057b98a5a01e164be05096dd85df2d461aad73d622"}
RESULTS = []


def check(name, ok, value=None):
    RESULTS.append(bool(ok))
    print("[%s] %s%s" % ("PASS" if ok else "FAIL", name, "" if ok or value is None else "  value=%r" % (value,)))


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read(rel):
    with open(os.path.join(REPO, *rel.split("/")), "rb") as f:
        return f.read()


def git(*args):
    return subprocess.run(["git", "-C", REPO] + list(args), capture_output=True, text=True, check=True).stdout.split("\n")


def differs(*paths):
    """Paths that differ from BASE in the working tree, including untracked files."""
    return sorted(set(filter(None, git("diff", "--name-only", BASE, "--", *paths)
                             + git("ls-files", "--others", "--exclude-standard", "--", *paths))))


def refused(fn, reason):
    try:
        fn()
    except Stop as e:
        return e.message_key == "PACKAGE_UNTRUSTED" and e.details.get("reason") == reason
    return False


def trust_and_signatures():
    check("production trust is exactly the approved key",
          official.TRUSTED_KEYS == {PRODUCTION_KEY_ID: PRODUCTION_PUBLIC}, official.TRUSTED_KEYS)
    raw = bytes.fromhex(PRODUCTION_PUBLIC)
    Ed25519PublicKey.from_public_bytes(raw)
    check("public key is a 32-byte Ed25519 key and matches its key id",
          len(raw) == 32 and official.key_id_for(raw) == PRODUCTION_KEY_ID)
    check("shipping configuration: every test seam unset, effective trust = production key only",
          all(v is None for k, v in vars(hooks).items()
              if not k.startswith("_") and k not in ("barrier", "BarrierAbort"))
          and official.trusted_keys() == {PRODUCTION_KEY_ID: PRODUCTION_PUBLIC})
    msg = b'{"schema":1}\n'
    key = Ed25519PrivateKey.generate()  # ephemeral, in memory only
    traw = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    tid, sig = official.key_id_for(traw), key.sign(msg)
    check("unknown signer refused", refused(lambda: official.verify_signature(msg, sig, tid), "signing key is not trusted"))
    for name, s, why in (("signature by another key claiming the production key id", sig, "signature does not verify"),
                         ("modified signature", bytes([sig[0] ^ 1]) + sig[1:], "signature does not verify"),
                         ("truncated signature", sig[:63], "signature is not a 64-byte Ed25519 signature")):
        check("%s refused" % name, refused(lambda: official.verify_signature(msg, s, PRODUCTION_KEY_ID), why))
    hooks.extra_trusted_keys = {tid: traw.hex()}
    try:
        official.verify_signature(msg, sig, tid)
        seam = True
    except Stop:
        seam = False
    finally:
        hooks.extra_trusted_keys = None
    check("a test key verifies only while the test seam is set; the table is unchanged",
          seam and official.TRUSTED_KEYS == {PRODUCTION_KEY_ID: PRODUCTION_PUBLIC}
          and refused(lambda: official.verify_signature(msg, sig, tid), "signing key is not trusted"))
    bad = []
    for dp, dn, fn in os.walk(os.path.join(UPDATER, "sfm_character_tools_updater")):
        for n in fn:
            if n.endswith(".py"):
                src = open(os.path.join(dp, n), encoding="utf-8").read()
                if "--trust-key" in src or (n != "hooks.py" and re.search(r"extra_trusted_keys\s*=[^=]", src)):
                    bad.append(n)
    bad += [n for n in ("entry_gui.py", "entry_worker.py", "build.py", "sct_updater.spec")
            if "--trust-key" in read("updater/packaging/" + n).decode("utf-8")]
    check("no product or packaging module sets the test seam or accepts --trust-key", not bad, bad)
    build = read("updater/packaging/build.py").decode("utf-8")
    check("the build forbids test_worker, release tools and keys in the application",
          all('"%s"' % n in build for n in ("test_worker", "make_official_package", "make_software_inventory", ".pem")))


def candidate_identity():
    check("application version is 0.1.1", VERSION == "0.1.1", VERSION)
    changed = differs("updater/sfm_character_tools_updater")
    check("application files changed since the v1.1.0 line are exactly the approved set",
          changed == sorted(PKG + p for p in CHANGED), changed)
    wrong = [p for p, h in CHANGED.items() if sha(read(PKG + p)) != h]
    check("every changed application file has its approved identity (backend 91972b8c, recovery bfe04018)", not wrong, wrong)
    before = subprocess.run(["git", "-C", REPO, "show", BASE + ":" + PKG + "__init__.py"], capture_output=True, check=True).stdout
    check("__init__.py differs only in the version line",
          before.replace(b'VERSION = "0.1.0"', b'VERSION = "0.1.1"') == read(PKG + "__init__.py"))
    check("official.py (trust table, signature and package checks) is unchanged", sha(read(PKG + "official.py")) == OFFICIAL_SHA)
    wrong = [p for p, h in RECIPE.items() if sha(read(p)) != h]
    check("the build recipe is the one that built v0.1.0", not wrong, wrong)
    moved = [p for p in differs(*UNCHANGED) if p != "updater/packaging/README.md"]
    check("release tools, launcher, compiler, validator, provider, Master, CPM and release records are unchanged", not moved, moved)
    check("test_production_trust.py is unchanged (historical record)",
          sha(read("updater/tests/test_production_trust.py")) == OLD_TEST_SHA)


def released_software(path):
    data = open(path, "rb").read()
    check("the ZIP is the published v1.1.0 release", sha(data) == ZIP_SHA, sha(data))
    with zipfile.ZipFile(path) as z:
        base = "usermod/" + inventory.INVENTORY_REL.replace("\\", "/")[:-len(".json")]
        raw, sig = z.read(base + ".json"), z.read(base + ".sig")
        inv = inventory.parse(raw)
        try:
            official.verify_signature(raw, sig, inv["signing_key_id"])
            inventory.check_profile(inv)
            why = None
        except Stop as e:
            why = e.details
        check("its inventory (15db1c1a) verifies with the production key and names the profile this Updater implements",
              why is None and sha(raw) == INVENTORY_SHA and inv["software_version"] == "1.1.0"
              and inv["authority_profile"] == profile.CURRENT["profile_id"], why)
        bad = []
        for f in inv["files"]:
            b = z.read("usermod/" + f["path"])
            if sha(b) != f["sha256"] or len(b) != f["byte_length"]:
                bad.append(f["path"])
        check("all 33 inventoried files in the ZIP match the signed inventory", len(inv["files"]) == 33 and not bad, bad)
        launcher = z.read("usermod/scripts/sfm/mainmenu/SFM Character Tools/SFM_Control_Group_Updater.py")
    v1 = json.loads(read(V1_SPEC))
    old = {f["path"]: f["sha256"] for f in v1["files"]}
    new = {f["path"]: f["sha256"] for f in inv["files"]}
    check("the inventory differs from the 31-file v1.0.0 spec only in CPM and its two registries",
          sha(read(V1_SPEC)) == V1_SPEC_SHA and len(old) == 31 and not set(old) - set(new)
          and {p: h for p, h in new.items() if old.get(p) != h} == V110_DIFFERENCES)
    lf = lambda b: b.replace(b"\r\n", b"\n")
    check("the launcher is outside the inventory and its source is the released one (line endings apart)",
          not any(p.endswith("SFM_Control_Group_Updater.py") for p in new)
          and lf(launcher) == lf(read("updater/menu/SFM_Control_Group_Updater.py")))


def checksums():
    sums = dict(reversed(l.split("  ", 1)) for l in read("updater/SHA256SUMS.txt").decode("ascii").splitlines())
    stale = [p for p, h in sums.items() if sha(read(p)) != h]
    check("updater/SHA256SUMS.txt matches every listed file", not stale, stale)
    want = [p for p in git("ls-files", "--cached", "--others", "--exclude-standard", "--", "updater") if p.endswith(".py")]
    missing = sorted(set(want) - set(sums))
    check("updater/SHA256SUMS.txt lists every Updater source and test", not missing, missing)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--release-zip", required=True)
    a = ap.parse_args()
    trust_and_signatures()
    candidate_identity()
    released_software(a.release_zip)
    checksums()
    print("\nRESULT: %d/%d %s" % (sum(RESULTS), len(RESULTS), "ALL PASS" if all(RESULTS) else "SOME FAILED"))
    sys.exit(0 if all(RESULTS) else 1)


if __name__ == "__main__":
    main()
