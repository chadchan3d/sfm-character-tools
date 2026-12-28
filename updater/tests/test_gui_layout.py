# -*- coding: utf-8 -*-
"""TEST-ONLY: the window's layout at several display scalings and screen sizes, and the wording after a recovery.

  test_gui_layout.py                 every configuration, each in its own process
  test_gui_layout.py one PCT W H     one configuration: PCT % scaling, a usable screen of W x H pixels

The real App is shown with stand-in worker results; no worker runs and no installation is touched. A scaling other than
this display's is given to Tk before the window is built. The real display is checked by hand on the frozen program.
"""
import hashlib
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
CONFIGS = ((100, 1920, 1040), (100, 1366, 728), (125, 1920, 1032), (150, 1920, 1020), (150, 2560, 1380),
           (200, 3840, 2080), (225, 3840, 2070), (300, 3840, 2040), (300, 3840, 1917), (250, 1920, 970))
PATH = r"C:\Program Files (x86)\Steam\steamapps\common\SourceFilmmaker\game\usermod\cfg"
BACKUP = PATH + r"\sfm_character_tools_backups\sfm_defaultanimationgroups_backup_20261227-235959_999.txt"
MATCH, WRONG = {"outcome": "STATUS", "correspondence": {"ok": True}}, {"outcome": "STATUS", "correspondence": {"ok": False}}


def recovered(*outcomes, state="WORKING"):
    return {"outcome": "OK", "installed_state": state, "transactions": [
        {"txid": "%032x" % i, "outcome": o} for i, o in enumerate(("TERMINAL",) + outcomes)]}


def wording(gapp):
    """Each result a finished recovery can have, and what the page says about it."""
    replace, rebuild = {"kind": "replace", "backup": BACKUP}, {"kind": "rebuild"}
    rows = (
        ("completed", recovered("COMPLETE"), MATCH, replace, "success", "Update completed",
         ["Your new animation-group data is installed.", "verified backup", BACKUP], ["restored"]),
        ("completed_no_backup", recovered("COMPLETE"), MATCH, {"kind": "replace"}, "success", "Update completed",
         ["couldn't be confirmed"], ["verified backup"]),
        ("completed_rebuild", recovered("COMPLETE"), MATCH, rebuild, "success", "Update completed",
         ["was not replaced"], ["ackup", "restored"]),
        ("completed_unknown_kind", recovered("COMPLETE"), MATCH, {}, "success", "Update completed",
         ["couldn't be confirmed", "matches SFM's TXT"], ["new animation-group", "not replaced"]),
        ("completed_then_mismatch", recovered("COMPLETE"), WRONG, replace, "warning", "Update completed",
         ["doesn't match", BACKUP], ["is installed"]),
        ("restored", recovered("ROLLED_BACK"), MATCH, replace, "success", "Previous installation restored",
         ["The update was not completed.", BACKUP], ["installed", "new animation-group"]),
        ("restored_mismatch", recovered("ROLLED_BACK", state="NEEDS_REBUILD"), MATCH, {}, "warning",
         "Previous installation restored", ["doesn't match"], ["ackup", "installed"]),
        ("kept", recovered("ABANDONED"), MATCH, replace, "success", "Previous installation kept",
         ["No files were replaced."], ["installed", "new animation-group"]),
        ("usable_but_nothing_settled", recovered(), MATCH, {}, "info", "Nothing to recover", ["changed nothing"],
         ["installed", "restored"]),
        ("two_updates", recovered("COMPLETE", "ROLLED_BACK"), MATCH, {}, "warning", "Recovery result uncertain",
         ["isn't known"], ["new animation-group"]))
    out = []
    for name, res, st, facts, kind, heading, says, never in rows:
        got = gapp.recovery_report(res, st, facts)
        ok = got[:2] == (kind, heading) and all(x in got[2] for x in says) and not any(x in got[2] for x in never)
        out.append(("wording " + name, ok, got))
    # The backup is found by its content, now; the newest exact copy wins; nothing else is ever named.
    with tempfile.TemporaryDirectory() as cfg:
        txid, old = "a" * 32, b"the TXT before the update"
        tx = os.path.join(cfg, "sfm_character_tools_updater", "transactions", txid)
        folder = os.path.join(cfg, gapp.BACKUP_DIR)
        os.makedirs(tx), os.makedirs(folder)

        def write(path, data):
            with open(path, "wb") as f:
                f.write(data)

        def intent(**change):
            write(os.path.join(tx, "intent.json"), json.dumps(dict(
                {"txid": txid, "kind": "replace", "old": {"master": {"sha256": hashlib.sha256(old).hexdigest()}}},
                **change)).encode())

        def look():
            job = gapp.Background(lambda stopped: gapp.interrupted_update(cfg, txid, stopped), {})
            job.done.wait(10)
            return job.value
        name = gapp.BACKUP_NAME + "20261228-00000%d.txt"
        intent()
        out.append(("backup none", look() == {"kind": "replace"}, look()))
        write(os.path.join(folder, name % 1), old), write(os.path.join(folder, name % 2), old)
        write(os.path.join(folder, name % 3), old + b"x"), write(os.path.join(folder, "zz my copy.txt"), old)
        out.append(("backup exact", look() == {"kind": "replace", "backup": os.path.join(folder, name % 2)}, look()))
        intent(kind="rebuild")
        out.append(("backup rebuild", look() == {"kind": "rebuild"}, look()))
        intent(txid="b" * 32)
        out.append(("record of another update", look() == {}, look()))
        write(os.path.join(tx, "intent.json"), b"{")
        out.append(("record unreadable", look() == {}, look()))
    return out


def one(pct, width, height):
    import tkinter as tk
    from sfm_character_tools_updater import process_gate as pg
    from sfm_character_tools_updater.gui import app as gapp
    gapp.work_area = lambda win: (0, 0, width, height)
    cfg = PATH
    root = tk.Tk()
    root.tk.call("tk", "scaling", pct / 100.0 * 96 / 72)
    from tkinter import font
    for n in font.names(root):  # the named fonts were sized for this display's own scaling
        f = font.nametofont(n, root)
        f.configure(size=f.cget("size"))
    frame_w, frame_h = gapp.frame_size()
    app = gapp.App(root, process_status=lambda: pg.ProcessStatus("CLEAR", "", []))
    app.cfg, app.folders = cfg, {gapp.sfm_folder(cfg): cfg}
    app.inst_var.set(gapp.sfm_folder(cfg))
    # No installation exists here: the reading before the Recover page is answered at once.
    app._look = lambda then, *more: then(gapp.admission.Answer(binding={"txt": "present"}))
    prepared = {"workflow": "import", "consent_required": True, "prepid": "a" * 32,
                "source": {"path": r"D:\my files\sfm_defaultanimationgroups with a long name.txt"}}
    official = {"workflow": "official", "consent_required": True, "prepid": "a" * 32, "official": {"data_version": "1.0.0"}}
    backup = {"folder": os.path.dirname(BACKUP), "name": os.path.basename(BACKUP), "reused": False, "status": "changed",
              "previous_txt_replaced": None}
    facts = {"outcome": "ERROR", "replacement": "uncertain", "kind": "replace", "user_backup": backup}
    head, text = app._describe(facts, "install")
    both = pg.ProcessStatus("RUNNING", "", [("sfm.exe", 1), ("qsdklauncher.exe", 2)])
    out = []

    def request():
        app.prepared = prepared
        app.request = r = gapp.InstallRequest(cfg, prepared, True)
        r.guidance, r.deadline = -1, 1e18
        return r

    def report(outcome, facts_):
        app._show_recovered(recovered(outcome), MATCH, facts_)

    def lost_worker():
        app.prepared = prepared
        res = {"outcome": "WORKER_FAILED"}
        app._start = lambda phase, args, busy, then: then({"outcome": "STATUS", "recovery_needed": True})
        app._recheck(res)

    pages = (
        ("home", app.show_home, []),
        ("busy", lambda: app.show_busy(gapp.UPDATING), []),
        ("official", lambda: app._after_check({"outcome": "AVAILABLE", "newer_needs_newer_updater": True, "offer": {
            "release_tag": "x", "descriptor_sha256": "y"}}), ["download", "cancel"]),
        ("replace", lambda: (setattr(app, "prepared", prepared), app.show_replace_confirmation()), ["replace", "cancel"]),
        ("replace_official", lambda: (setattr(app, "prepared", official), app.show_replace_confirmation()),
         ["replace", "cancel"]),
        ("waiting", lambda: app.show_waiting(request(), both), ["cancel"]),
        ("checking", lambda: app.show_checking(request()), ["cancel"]),
        ("unconfirmed", lambda: (request(), app.show_unconfirmed(both.blockers, "The update stopped before it replaced "
                                 "anything." + app._backup_note(facts))), ["retry", "details", "cancel"]),
        ("refused", lambda: (request(), app._show_refused({"outcome": "ABANDONED", "user_backup": backup, "details": {
            "gate": 1, "status": "RUNNING", "blockers": both.blockers}})), ["retry", "cancel"]),
        ("failed", lambda: app.show_result("error", head, text + "\n\nNo unfinished update was found. " +
                                           gapp.STATUS_MATCH + app._backup_note(facts)), []),
        ("installed", lambda: app._show_installed({"outcome": "COMPLETE", "workflow": "import", "user_backup": dict(
            backup, status="available", previous_txt_replaced=True), "restart_required": True,
            "restart_notice": "RESTART_LAUNCHER"}), ["open_backup"]),
        ("recovery_after_lost_worker", lost_worker, ["recover"]),
        ("recovery_longest", lambda: app._after_status({"outcome": "STATUS", "recovery_needed": True}, note=head + ". " +
                                                       text + app._backup_note(facts).replace("\n\n", " ")), ["recover"]),
        ("recovery_refused", lambda: app._after_recover({"outcome": "REFUSED", "details": {
            "gate": 1, "status": "RUNNING", "blockers": both.blockers}}), ["recover"]),
        ("recovered_completed", lambda: report("COMPLETE", {"kind": "replace", "backup": BACKUP}), []),
        ("recovered_restored", lambda: report("ROLLED_BACK", {"kind": "replace", "backup": BACKUP}), []),
        ("recovery_uncertain", lambda: app._show_recovered(recovered("COMPLETE"), {"outcome": "ERROR"}, {}), ["check"]),
        ("missing_txt_refused", lambda: (setattr(app, "_backup_folder", lambda: os.path.dirname(__file__)), app._show_missing(
            gapp.admission.Answer(kind="conflict"), head + ". " + text + app._backup_note(facts))), ["check"]),
        ("not_an_sfm_folder", lambda: app.choose_folder(PATH + r"\no such folder"), []))

    def settle():
        for _ in range(12):
            root.update()

    def box(w):
        x, y = w.winfo_rootx(), w.winfo_rooty()
        return x, y, x + w.winfo_width(), y + w.winfo_height()

    def inside(a, b):
        return a[0] >= b[0] and a[1] >= b[1] and a[2] <= b[2] and a[3] <= b[3]
    root.geometry("+216+216")
    settle()
    bottom = app.state_label.master.winfo_children()
    start = type(app)._start
    for name, show, buttons in pages:
        app.request, app.recovery_needed, app.refused, app.cfg = None, False, False, cfg
        show()
        app.__dict__.pop("_start", None)
        settle()
        client, screen, page = box(root), (0, 0, width, height), box(app.canvas)
        outer = (root.winfo_x(), root.winfo_y(), root.winfo_x() + root.winfo_width() + frame_w,
                 root.winfo_y() + root.winfo_height() + frame_h)
        have = [b for k, b in app.panel_buttons.items() if k != "row"]
        scrolls = bool(app.scrollbar.winfo_ismapped())
        problems = []
        if sorted(buttons) != sorted(k for k in app.panel_buttons if k != "row"):
            problems.append("buttons %s" % sorted(app.panel_buttons))
        if not inside(outer, screen):
            problems.append("window outside the screen %s" % (outer,))
        for b in have + [bottom[0], bottom[1]]:
            if not (b.winfo_ismapped() and inside(box(b), client) and inside(box(b), screen)
                    and b.winfo_width() >= b.winfo_reqwidth() and b.winfo_height() >= b.winfo_reqheight()):
                problems.append("button %s not fully visible" % b.cget("text"))
            if b in have and box(b)[1] < page[3]:
                problems.append("button over the page")
        labels = app.panel.winfo_children()
        if labels and not scrolls and not inside(box(labels[-1]), page):
            problems.append("text cut off without a scrollbar")
        if app.panel_heading and not inside(box(labels[0]), page):
            problems.append("heading not in view")
        for label, *_ in app.wraps:
            if box(label)[2] > page[2]:
                problems.append("line wider than the page")
        if app.body.winfo_reqwidth() > app.canvas.winfo_width():
            problems.append("page wider than the window")
        if scrolls:
            app._scroll("moveto", 1.0)
            settle()
            if labels and not box(labels[-1])[3] <= page[3] + 1:
                problems.append("end of the text can't be reached")
            app._scroll("moveto", 0.0)
            settle()
            if not inside(box(app.body.winfo_children()[0]), page):
                problems.append("start of the page can't be reached")
        elif pct == 100 and height >= 1040 and not 620 <= root.winfo_height() <= 640:
            problems.append("height %d at 100%%, not about 620" % root.winfo_height())
        size = font.nametofont("TkDefaultFont", root).metrics("linespace")
        if size < 14 * pct / 100.0:
            problems.append("text too small: %d" % size)
        out.append(("%d%% %dx%d %s" % (pct, width, height, name), not problems,
                    problems or "scrolls" if scrolls else problems or "%dx%d" % (root.winfo_width(), root.winfo_height())))
    assert type(app)._start is start
    app.show_about()
    settle()
    a = box(app.about)
    out.append(("%d%% %dx%d about" % (pct, width, height), a[3] - a[1] + frame_h <= height and a[2] - a[0] <= width, a))
    app.close_about()
    app.prepared = app.run = None
    root.destroy()
    return out


def main():
    if len(sys.argv) > 1:
        rows = one(*map(int, sys.argv[2:5]))
    else:
        from sfm_character_tools_updater.gui import app as gapp
        rows = wording(gapp)
        env = dict(os.environ, PYTHONPATH="")
        jobs = [subprocess.Popen([sys.executable, "-E", "-s", "-B", os.path.abspath(__file__), "one"] + list(map(str, c)),
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env) for c in CONFIGS]
        for c, j in zip(CONFIGS, jobs):
            text = j.communicate(timeout=300)[0]
            sys.stdout.write(text)
            rows.append(("configuration %d%% %dx%d" % c, j.returncode == 0, "exit %s" % j.returncode))
    for name, ok, why in rows:
        print("%s  %s%s" % ("PASS" if ok else "FAIL", name, "" if ok and len(sys.argv) < 2 else "  %s" % (why,)))
    bad = sum(not r[1] for r in rows)
    print("%d/%d" % (len(rows) - bad, len(rows)))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
