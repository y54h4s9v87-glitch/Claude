"""Tests for the Bot Roll Call leads bot (jarvis_leads/leads.py). No network: every source is faked."""
import json
import sys
import urllib.error
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "jarvis_leads"))
import leads  # noqa: E402

NOW = 1_800_000_000  # a fixed clock
DAY = 86400

ASKER = ("I run 5 Claude Code agents in parallel with git worktrees on my MacBook and I keep losing track of which "
         "one is stuck waiting for my input. How do you all keep track of them? Is there a tool for this?")
VENTER = "Running several coding agents at once is great until you forget about a session for an hour."
LAUNCH = "Show HN: I built a dashboard for multiple Claude Code agents"
JOB = "We're hiring an engineer to manage multiple AI agents across our enterprise platform. Apply now."
OFFTOPIC = "Claude wrote a nice poem about my cat today."
WINDOWS = "On Windows with WSL I run several agents in parallel and lose track of them."


@pytest.fixture(autouse=True)
def tmp_file(tmp_path, monkeypatch):
    monkeypatch.setattr(leads, "FILE", tmp_path / "leads.json")
    monkeypatch.setattr(leads, "tell", lambda hot: None)


# ---------------------------------------------------------------- scoring

def test_a_mac_user_asking_for_a_tool_is_hot():
    s = leads.score(ASKER, NOW - 3600, NOW, comments=0, kind="story")
    assert s["tier"] == "hot" and s["role"] == "buyer"
    assert s["score"] >= 80
    assert "Says they lose track of their agents" in s["reasons"]
    assert "Asks if a tool exists" in s["reasons"]
    assert "On a Mac" in s["reasons"]
    assert s["tools"] == ["Claude Code"]


def test_pain_without_a_question_is_a_lead_but_not_asking():
    s = leads.score(VENTER, NOW - DAY, NOW, kind="comment")
    assert s and s["tier"] in ("warm", "hot") and not s["asks"]


def test_off_topic_posts_are_not_leads():
    assert leads.score(OFFTOPIC, NOW, NOW) is None


def test_launches_are_rivals_not_buyers():
    s = leads.score(LAUNCH, NOW, NOW, kind="story", title=LAUNCH)
    assert s["role"] == "rival"


def test_a_comment_saying_i_built_my_own_is_still_a_buyer():
    s = leads.score("I built a script to track my multiple agents but I keep losing track anyway.", NOW, NOW, kind="comment")
    assert s["role"] == "buyer"


def test_job_posts_and_big_companies_sink():
    s = leads.score(JOB, NOW, NOW)
    assert s is None or s["score"] < leads.WARM


def test_windows_users_score_lower_than_mac_users():
    mac = leads.score(WINDOWS.replace("On Windows with WSL", "On my Mac"), NOW, NOW)
    win = leads.score(WINDOWS, NOW, NOW)
    assert mac["score"] - win["score"] >= 20


def test_old_posts_fade_then_drop():
    fresh = leads.score(ASKER, NOW - DAY, NOW)["score"]
    week = leads.score(ASKER, NOW - 6 * DAY, NOW)["score"]
    month = leads.score(ASKER, NOW - 20 * DAY, NOW)["score"]
    assert fresh > week > month
    assert leads.score(ASKER, NOW - 31 * DAY, NOW) is None


def test_html_from_hacker_news_is_cleaned():
    assert leads.clean("I keep <i>losing</i> track &amp; it&#x27;s bad<p>Second") == "I keep losing track & it's bad\nSecond"


def test_quote_picks_the_sentence_with_the_need():
    text = "I love these tools. Honestly though, I lose track of which agent is stuck. Anyway, nice post."
    assert leads.quote(text) == "Honestly though, I lose track of which agent is stuck."


# ---------------------------------------------------------------- drafts

def lead_for(text, source, kind="story"):
    s = leads.score(text, NOW, NOW, kind=kind)
    return dict(s, source=source)


def test_draft_answers_first_then_mentions_price_where_allowed():
    r = leads.draft(lead_for(ASKER, "DEV"))
    tip, pitch = r.split("\n\n")
    assert "hooks" in tip  # a real Claude Code answer before any mention
    assert "Bot Roll Call" in pitch and "$250" in pitch and "refund" in pitch


def test_draft_on_hacker_news_never_has_a_price():
    r = leads.draft(lead_for(ASKER, "Hacker News"))
    assert "Bot Roll Call" in r and "$" not in r


def test_draft_without_a_question_has_no_pitch():
    r = leads.draft(lead_for(VENTER, "DEV", "comment"))
    assert "$" not in r and "Bot Roll Call" not in r


def test_no_draft_for_rivals_or_github_issues():
    assert leads.draft(dict(leads.score(LAUNCH, NOW, NOW, title=LAUNCH), source="Hacker News")) is None
    assert leads.draft(dict(leads.score(ASKER, NOW, NOW, kind="issue"), source="GitHub")) is None


def test_draft_never_mentions_dms():
    r = leads.draft(lead_for(ASKER, "Reddit"))
    assert "DM" not in r and "message me" not in r.lower()


# ---------------------------------------------------------------- finding

def post(pid, text, source="Hacker News", kind="story", created=NOW - 3600, title=None, comments=0):
    return {"id": pid, "source": source, "kind": kind, "url": "https://example.com/" + pid, "title": title or text[:60],
            "text": text, "author": "someone", "created": created, "comments": comments}


def fake(*posts):
    return {"Fake": lambda since, get: iter(posts)}


def test_find_keeps_leads_drops_noise_and_dedupes():
    r = leads.find(NOW, force=True, sources=fake(post("hn:1", ASKER), post("hn:2", OFFTOPIC), post("hn:1", ASKER)), pause=0)
    assert r["new"] == 1 and r["hot"] == 1 and r["read"] == 3
    d = leads.load()
    assert list(d["leads"]) == ["hn:1"]
    lead = d["leads"]["hn:1"]
    assert lead["status"] == "new" and lead["reply"] and lead["etiquette"].startswith("HN")


def test_find_waits_20_minutes_unless_forced():
    leads.find(NOW, force=True, sources=fake(), pause=0)
    with pytest.raises(ValueError, match="20 minutes"):
        leads.find(NOW + 60, sources=fake(), pause=0)
    leads.find(NOW + 60, force=True, sources=fake(), pause=0)


def test_one_broken_source_does_not_stop_the_others():
    def broken(since, get):
        raise urllib.error.HTTPError("u", 429, "slow down", {}, None)
        yield
    r = leads.find(NOW, force=True, sources={"GitHub": broken, **fake(post("hn:1", ASKER))}, pause=0)
    assert r["new"] == 1 and "too many requests" in r["errors"]["GitHub"]


def test_a_second_search_keeps_status_and_notes():
    leads.find(NOW, force=True, sources=fake(post("hn:1", ASKER)), pause=0)
    leads.set_status("hn:1", "replied", "Answered with the hooks tip", now=NOW)
    r = leads.find(NOW + 3600, force=True, sources=fake(post("hn:1", ASKER, comments=4)), pause=0)
    lead = leads.load()["leads"]["hn:1"]
    assert r["new"] == 0 and lead["status"] == "replied" and lead["note"] == "Answered with the hooks tip"
    assert lead["comments"] == 4


def test_skipped_leads_never_come_back_after_they_are_forgotten():
    leads.find(NOW, force=True, sources=fake(post("hn:1", ASKER)), pause=0)
    leads.set_status("hn:1", "skip", now=NOW)
    later = NOW + leads.KEEP + DAY
    leads.find(later, force=True, sources=fake(post("hn:1", ASKER, created=later - 3600)), pause=0)
    d = leads.load()
    assert "hn:1" not in d["leads"] and "hn:1" in d["gone"]


def test_the_first_search_does_not_buzz_the_phone(monkeypatch):
    told = []
    monkeypatch.setattr(leads, "tell", told.append)
    leads.find(NOW, force=True, sources=fake(post("hn:1", ASKER)), pause=0)
    assert told == []
    leads.find(NOW + 3600, force=True, sources=fake(post("hn:2", ASKER)), pause=0)
    assert len(told) == 1 and told[0][0]["id"] == "hn:2"


# ---------------------------------------------------------------- the real sources, parsed from saved replies

def test_hacker_news_hits_are_read():
    hits = {"hits": [
        {"objectID": "101", "_tags": ["story"], "title": "Ask HN: How do you keep track of parallel agents?",
         "story_text": "I lose track of which one is stuck.", "author": "a", "created_at_i": NOW - 100, "num_comments": 3},
        {"objectID": "102", "_tags": ["comment"], "story_title": "Agents", "comment_text": "I run <i>several agents</i>",
         "author": "b", "created_at_i": NOW - 50},
    ]}
    got = list(leads.hacker_news(NOW - DAY, lambda url, *a: hits))
    first = got[:2]
    assert first[0]["id"] == "hn:101" and first[0]["kind"] == "story" and first[0]["comments"] == 3
    assert first[1]["kind"] == "comment" and first[1]["url"].endswith("id=102") and first[1]["title"] == "Agents"


def test_github_issues_are_read_as_intel():
    items = {"items": [{"id": 9, "html_url": "https://github.com/o/r/issues/1", "title": "Dashboard for multiple agents",
                        "body": "Keep track of sessions", "user": {"login": "c"}, "created_at": "2027-01-15T08:00:00Z",
                        "comments": 2}]}
    got = list(leads.github(NOW - DAY, lambda url, *a: items))
    assert got[0]["id"] == "gh:9" and got[0]["kind"] == "issue"
    assert leads.score(got[0]["text"], got[0]["created"], got[0]["created"], kind="issue")["role"] == "intel"


def test_dev_articles_older_than_the_window_are_skipped():
    arts = [{"id": 1, "title": "Running 5 Claude Code agents in parallel", "description": "how I keep track",
             "url": "https://dev.to/x/1", "published_timestamp": "2027-01-15T08:00:00Z", "comments_count": 1,
             "user": {"username": "d"}},
            {"id": 2, "title": "old", "description": "", "url": "u", "published_timestamp": "2020-01-01T00:00:00Z",
             "user": {}}]
    got = list(leads.dev(leads.iso("2027-01-01T00:00:00Z"), lambda url, *a: arts))
    assert len(got) == len(leads.DEV_TAGS) and all(g["id"] == "dev:1" for g in got)


# ---------------------------------------------------------------- working a lead

def test_status_sets_the_follow_up_date():
    leads.find(NOW, force=True, sources=fake(post("hn:1", ASKER)), pause=0)
    lead = leads.set_status("hn:1", "replied", now=NOW)
    assert lead["follow"] == NOW + 2 * DAY
    assert leads.set_status("hn:1", "won", now=NOW)["follow"] is None
    with pytest.raises(ValueError):
        leads.set_status("hn:1", "maybe")
    with pytest.raises(ValueError):
        leads.set_status("nope", "won")


def test_adding_a_post_by_hand():
    lead = leads.add_post("https://www.reddit.com/r/ClaudeAI/comments/abc/tracking/", ASKER, "From r/ClaudeAI", now=NOW)
    assert lead["source"] == "Reddit" and lead["tier"] == "hot" and lead["note"] == "From r/ClaudeAI"
    assert lead["reasons"][0] == "You added it by hand"
    assert "subreddit" in lead["etiquette"]
    with pytest.raises(ValueError):
        leads.add_post("javascript:alert(1)", ASKER)
    with pytest.raises(ValueError):
        leads.add_post("https://x.com/a/status/1", "   ")


def test_a_hand_added_post_is_kept_even_if_it_scores_low():
    lead = leads.add_post("https://www.indiehackers.com/post/abc", "Nice launch, congrats!", now=NOW)
    assert lead["source"] == "Indie Hackers" and lead["tier"] == "warm"


def test_page_actions():
    leads.find(NOW, force=True, sources=fake(post("hn:1", ASKER)), pause=0)
    done = leads.act({"action": "set", "id": "hn:1", "status": "talking"}, now=NOW)
    assert "Talking" in done["what"]
    with pytest.raises(ValueError):
        leads.act({"action": "delete everything"})


def test_view_for_jarvis():
    leads.find(NOW, force=True, sources=fake(post("hn:1", ASKER), post("hn:2", VENTER, kind="comment"),
                                              post("hn:3", LAUNCH, title=LAUNCH)), pause=0)
    leads.set_status("hn:2", "replied", now=NOW - 3 * DAY)
    v = leads.view(NOW)
    assert [x["id"] for x in v["hot"]] == ["hn:1"]
    assert [x["id"] for x in v["follow"]] == ["hn:2"] and v["follow"][0]["due"]
    assert [x["id"] for x in v["rivals"]] == ["hn:3"]
    assert v["counts"]["places"] == 1 and v["places"] == ["Hacker News"]
    json.dumps(v)  # the page gets it as JSON
    s = {}
    leads.add(s)
    assert "hot" in s["leads"]


def test_a_crashed_search_does_not_block_the_button_forever():
    d = leads.blank()
    d.update(running=True, last_run=NOW - 3600)
    leads.save(d)
    assert leads.view(NOW)["can_find"] is True


def test_command_line(capsys):
    leads.find(NOW, force=True, sources=fake(post("hn:1", ASKER)), pause=0)
    assert leads.main(["show", "hn:1"]) == 0
    out = capsys.readouterr().out
    assert "draft reply:" in out and "hooks" in out
    assert leads.main(["set", "hn:1", "bogus"]) == 1


# ---------------------------------------------------------------- noise the live run turned up (2026-12-23)

def test_bot_digests_and_release_notes_are_noise():
    assert leads.noise(post("gh:1", ASKER, title="AI CLI Tools Digest 2026-12-23") | {"author": "someone"})
    assert leads.noise(post("gh:2", ASKER) | {"author": "github-actions[bot]"})
    assert leads.noise(post("gh:3", ASKER, title="v2026.12.23-0946 check"))
    assert not leads.noise(post("gh:4", ASKER))


def test_posts_mostly_not_in_english_are_noise():
    assert leads.noise(post("gh:5", "エージェントを複数動かすと、どれが止まっているか分からなくなります。claude code"))


def test_loose_words_without_agents_do_not_count():
    assert leads.score("I want you to keep track of the chronological issues on the dashboard.", NOW, NOW) is None
    s = leads.score("Our orchestration layer uses worktrees. Claude reviews it.", NOW, NOW)
    assert s is None or "Orchestrates agents" not in s["reasons"]


def test_need_stated_after_a_long_log_is_not_scanned():
    s = leads.score("Claude log: " + "ok " * 1000 + "I lose track of which agent is stuck.", NOW, NOW)
    assert s is None or "Says they lose track of their agents" not in s["reasons"]


def test_the_card_quotes_the_body_not_the_title_again():
    p = post("dev:9", "Running 6 Claude Code agents in parallel\nNotifications when an agent needs input saved me.",
             source="DEV", kind="article", title="Running 6 Claude Code agents in parallel")
    assert leads.best_quote(p) == "Notifications when an agent needs input saved me."
