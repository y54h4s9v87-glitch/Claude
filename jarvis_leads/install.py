#!/usr/bin/env python3
"""Puts the Leads page into Jarvis, or takes it out.

    python3 install.py <Jarvis app folder> add
    python3 install.py <Jarvis app folder> undo

The app folder is channels/desk/app, the one with server.py in it.

All or nothing: every patch has to match exactly once, or nothing changes. `add` saves the three files it edits
in backup/leads-install/before/, then copies leads.py, static/leads.js and static/leads.css in. `undo` reverses
the patches and removes those three files. data/leads.json, the leads and their notes, is always kept.
Restart Jarvis's server (quit and reopen Jarvis) after either.
"""
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FILES = ["leads.py", "static/leads.js", "static/leads.css"]
MARK = "Leads: finds people who need Bot Roll Call"
P = [
    ("server.py", "import alerts\n", "import alerts\nimport leads\n"),
    ("server.py", '          "/favicon.svg": "static/favicon.svg"',
     '          "/leads.js": "static/leads.js", "/leads.css": "static/leads.css",\n          "/favicon.svg": "static/favicon.svg"'),
    ("server.py", "    business.add(s)\n", "    business.add(s)\n    leads.add(s)\n"),
    ("server.py", '            elif self.path == "/api/today":\n',
     '            elif self.path == "/api/leads":  # find, set a lead\'s status, or add one by hand (leads.py)\n'
     '                body = json.loads(raw or b"{}")\n'
     '                done = leads.act(body if isinstance(body, dict) else {})\n'
     '            elif self.path == "/api/today":\n'),
    ("server.py", "        threading.Thread(target=alerts.loop, daemon=True).start()\n",
     "        threading.Thread(target=alerts.loop, daemon=True).start()\n"
     "        threading.Thread(target=leads.loop, daemon=True).start()  # one lead search every 6 hours\n"),
    ("static/app.js", 'import("/business.js").then(m => { business = m.business; if (S) draw(false); }).catch(() => {});\n',
     'import("/business.js").then(m => { business = m.business; if (S) draw(false); }).catch(() => {});\n'
     'let leads = () => `<p class="loading">Quit and reopen Jarvis to load this page.</p>`;\n'
     'import("/leads.js").then(m => { leads = m.leads; if (S) draw(false); }).catch(() => {});\n'),
    ("static/app.js", "  business: () => business(S, { hero, fig, fact, esc, n, many }),\n",
     "  business: () => business(S, { hero, fig, fact, esc, n, many }),\n"
     "  leads: () => leads(S, { hero, fig, fact, esc, n, many, when, post, saved }),\n"),
    ("static/app.js", 'business: "team", debate: "team" };', 'business: "team", leads: "team", debate: "team" };'),
    ("static/app.js", '+ parts("business", h => /^Steps/.test(h)),',
     '+ parts("leads", h => /^Hot leads|^Follow up/.test(h), 3) + parts("business", h => /^Steps/.test(h)),'),
    ("static/index.html", '<link rel="stylesheet" href="/business.css">\n',
     '<link rel="stylesheet" href="/business.css">\n<link rel="stylesheet" href="/leads.css">\n'),
]


def main(argv):
    if len(argv) != 2 or argv[1] not in ("add", "undo"):
        print(__doc__)
        return 1
    app, undo = Path(argv[0]).expanduser().resolve(), argv[1] == "undo"
    if not (app / "server.py").is_file() or not (app / "static" / "app.js").is_file():
        print("Stopped, nothing changed: %s isn't Jarvis's app folder (no server.py and static/app.js)." % app)
        return 1
    for f in FILES:  # never overwrite someone else's file with the same name
        t = app / f
        if t.exists() and MARK not in t.read_text(encoding="utf-8", errors="replace") and f.endswith(".py"):
            print("Stopped, nothing changed: %s is already there and isn't this leads bot." % t)
            return 1
    names = sorted({f for f, _, _ in P})
    text = {f: (app / f).read_text(encoding="utf-8") for f in names}
    for f, a, b in P:
        a, b = (b, a) if undo else (a, b)
        if text[f].count(a) != 1 or (not undo and b in text[f]):
            print("Stopped, nothing changed: %s doesn't match %r. %s" % (
                f, a.strip()[:70], "Is it installed?" if undo else "Is it already installed?"))
            return 1
        text[f] = text[f].replace(a, b)
    if not undo:
        keep = app / "backup" / "leads-install" / "before"
        for f in names:
            (keep / f).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(str(app / f), str(keep / f))
        for f in FILES:
            (app / f).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(str(HERE / f), str(app / f))
        (app / "data").mkdir(exist_ok=True)
    for f, t in text.items():
        tmp = app / (f + ".tmp-leads")
        tmp.write_text(t, encoding="utf-8")
        tmp.replace(app / f)
    if undo:
        for f in FILES:
            if (app / f).exists():
                (app / f).unlink()
    print("Done. Quit and reopen Jarvis. %s" % (
        "The Leads page is gone; data/leads.json is kept." if undo else
        "Leads are on the Team tab and at #/leads. First search: press Find leads now, or wait for the 6-hour run."))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
