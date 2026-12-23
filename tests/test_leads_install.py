"""The installer patches a copy of Jarvis's files and takes the patches out again, all or nothing."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "jarvis_leads"))
import install  # noqa: E402

SERVER = '''import today
import alerts

STATIC = {"/": "static/index.html",
          "/favicon.svg": "static/favicon.svg", "/credits.json": "photos/credits.json"}

def state():
    today.add(s)
    business.add(s)
    boardroom.add(s)

def do_POST(self):
            if self.path == "/api/control":
                done = 1
            elif self.path == "/api/today":
                today.start(write_json)

def main():
    if "--offline" not in sys.argv:
        threading.Thread(target=alerts.loop, daemon=True).start()
'''
APP_JS = '''let business = () => `<p class="loading">Quit and reopen Jarvis to load this page.</p>`;
import("/business.js").then(m => { business = m.business; if (S) draw(false); }).catch(() => {});
const views = {
  business: () => business(S, { hero, fig, fact, esc, n, many }),
};
const HOME = { crew: "team", board: "team", business: "team", debate: "team" };
  team: () => parts("team", h => !/^Needs you|^The argument/.test(h)) + parts("board", h => /^Your decisions/.test(h)) + parts("business", h => /^Steps/.test(h)),
'''
INDEX = '<link rel="stylesheet" href="/boardroom.css">\n<link rel="stylesheet" href="/business.css">\n<link rel="stylesheet" href="/schedule.css">\n'


def fake_app(tmp_path):
    app = tmp_path / "app"
    (app / "static").mkdir(parents=True)
    (app / "server.py").write_text(SERVER)
    (app / "static" / "app.js").write_text(APP_JS)
    (app / "static" / "index.html").write_text(INDEX)
    return app


def test_add_then_undo_leaves_jarvis_as_it_was(tmp_path):
    app = fake_app(tmp_path)
    assert install.main([str(app), "add"]) == 0
    server = (app / "server.py").read_text()
    assert "import leads\n" in server and "leads.add(s)" in server and '"/api/leads"' in server and "leads.loop" in server
    assert '"/leads.js": "static/leads.js"' in server
    js = (app / "static" / "app.js").read_text()
    assert 'import("/leads.js")' in js and "leads: () => leads(S" in js and 'leads: "team"' in js and 'parts("leads"' in js
    assert "/leads.css" in (app / "static" / "index.html").read_text()
    for f in install.FILES:
        assert (app / f).is_file()
    assert (app / "backup" / "leads-install" / "before" / "server.py").read_text() == SERVER
    (app / "data" / "leads.json").write_text("{}")

    assert install.main([str(app), "undo"]) == 0
    assert (app / "server.py").read_text() == SERVER
    assert (app / "static" / "app.js").read_text() == APP_JS
    assert (app / "static" / "index.html").read_text() == INDEX
    assert not (app / "leads.py").exists()
    assert (app / "data" / "leads.json").exists()  # the leads themselves are kept


def test_installing_twice_changes_nothing(tmp_path):
    app = fake_app(tmp_path)
    install.main([str(app), "add"])
    before = (app / "server.py").read_text()
    assert install.main([str(app), "add"]) == 1
    assert (app / "server.py").read_text() == before


def test_a_jarvis_that_changed_is_left_alone(tmp_path):
    app = fake_app(tmp_path)
    (app / "server.py").write_text(SERVER.replace("    business.add(s)\n", ""))
    assert install.main([str(app), "add"]) == 1
    assert not (app / "leads.py").exists()
    assert "leads" not in (app / "static" / "app.js").read_text()


def test_someone_elses_leads_py_is_not_overwritten(tmp_path):
    app = fake_app(tmp_path)
    (app / "leads.py").write_text("# a different program\n")
    assert install.main([str(app), "add"]) == 1
    assert (app / "leads.py").read_text() == "# a different program\n"


def test_the_wrong_folder_is_refused(tmp_path):
    assert install.main([str(tmp_path), "add"]) == 1
