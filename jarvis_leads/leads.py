#!/usr/bin/env python3
"""Leads: finds people who need Bot Roll Call, scores them, drafts a reply and tracks each one to a sale.

    python3 leads.py find [--force]        search now (at most every 20 minutes unless --force)
    python3 leads.py list [--all]          hot and warm leads, best first
    python3 leads.py show ID               one lead with its reasons and draft reply
    python3 leads.py set ID STATUS [NOTE]  new, replied, talking, demo, won, lost or skip
    python3 leads.py add URL "what they said" [NOTE]   a post you found yourself (Reddit, Indie Hackers, X)
    python3 leads.py stats                 the pipeline and the stop rule in numbers

Rules it keeps, whatever it is asked:
- It never posts, comments or sends a message. Drafts are for Michael to post himself, in public, after reading.
- No cold DMs: it only finds public posts where someone already asked, so a reply in that thread is welcome.
- Only each site's own public API (Hacker News search, GitHub, DEV). Sites whose terms ban automatic
  reading (Indie Hackers, Reddit) are added by hand with `add`.
- It stores public post text, the author's public name and its own notes. Nothing private.

Python 3.9 standard library only. Writes only data/leads.json (locked, temp file, then rename).
"""
import fcntl
import html
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from urllib.parse import urlencode, urlsplit

APP = Path(__file__).resolve().parent
FILE = Path(os.environ.get("JARVIS_LEADS", APP / "data" / "leads.json"))
UA = "BotRollCall-leads/1.0 (reads public posts; never posts or messages)"
EVERY = 6 * 3600        # automatic search
GAP = 20 * 60           # "Find leads now" at most this often
MAX_AGE = 30 * 86400    # older posts are too late to answer
KEEP = 45 * 86400       # new, skipped and lost leads are forgotten after this
GONE = 120 * 86400      # but their ids are remembered this long, so they don't come back
HOT, WARM = 55, 30
QUIET = (23, 8)         # no phone alerts from 11 PM to 8 AM

OFFER = {"name": "Bot Roll Call", "price": "$250 one time", "refund": "full refund within 7 days",
         "demo": "90-second demo"}
STATUSES = ("new", "replied", "talking", "demo", "won", "lost", "skip")
FOLLOW = {"replied": 2, "talking": 1, "demo": 2}  # days until "check back"
OPEN = ("replied", "talking", "demo")
NEXT = {"new": "Read it, then reply or skip", "replied": "See if they answered",
        "talking": "Offer the 90-second demo", "demo": "Ask if they want it set up",
        "won": "Install it on their Mac", "lost": "", "skip": ""}

# ---------------------------------------------------------------- reading a post

# (pattern, what it tells Michael). Matched on lower-case plain text.
PAIN = [
    (r"\blos(?:e|es|ing|t) track of\b[^.?!]{0,60}\b(?:agents?|sessions?|terminals?|instances?|tabs?|panes?|them|which|what)\b", "Says they lose track of their agents"),
    (r"\bkeep(?:ing)? track of\b[^.?!]{0,40}\b(?:agents?|sessions?|terminals?|instances?|tabs?|panes?|them|which|what)\b", "Wants to keep track of them"),
    (r"\b(?:which|what) (?:one|agent|session|terminal|tab)s? (?:is|are|was|were) (?:stuck|done|waiting|idle|finished|blocked)",
     "Can't tell which agent is stuck or done"),
    (r"\b(?:stuck|idle|blocked|hung|frozen) (?:agent|session|terminal)s?\b|\bagents? (?:got|gets|get|is|are|was|were) stuck\b",
     "Agents get stuck without them noticing"),
    (r"\bwaiting (?:for|on) (?:my |me|your |user |human )?(?:input|approval|permission|confirmation|answer|response)",
     "Agents sit waiting for their answer"),
    (r"\bbabysit", "Has to babysit the agents"),
    (r"\bcontext[- ]switch", "Context switching between agents"),
    (r"\b(?:too many|so many|dozens of|juggl\w*) (?:terminals|tabs|sessions|agents|windows|panes)",
     "Juggling too many terminals"),
    (r"\bforg[eo]t (?:about )?(?:an? |my )?(?:agent|session|terminal)", "Forgets agents are running"),
    (r"\b(?:notif\w*|ping|alert)\b[^.?!]{0,40}\b(?:done|finish\w*|stuck|needs? (?:my )?input|waiting|complete\w*)",
     "Wants a ping when an agent finishes or needs them"),
    (r"\bcheck(?:ing)? (?:on|in on|back on) (?:each|every|all|my) (?:agent|session|terminal|tab)s?",
     "Keeps checking each agent by hand"),
    (r"\bno (?:idea|way to (?:see|tell|know)) (?:what|which|where)\b[^.?!]{0,40}\bagents?", "Can't see what the agents are doing"),
]
SETUP = [
    (r"\b(?:multiple|several|many|parallel|concurrent|simultaneous|a fleet of|a team of|a swarm of|a bunch of) "
     r"(?:(?:ai|coding|claude|code|codex|llm|cli) ){0,2}(?:agents|sessions|instances|terminals|workers)\b", "Runs several agents at once"),
    (r"\b(?:[3-9]|1\d|20|three|four|five|six|seven|eight|nine|ten|a dozen) (?:ai |coding |claude(?: code)? |codex |parallel )?"
     r"(?:agents|sessions|instances|terminals)\b", "Runs a number of agents"),
    (r"\bagents? in parallel\b|\bin parallel\b[^.?!]{0,30}\bagents?\b|\bparalleli[sz]\w*\b[^.?!]{0,30}\b(?:claude|codex|agents?)\b",
     "Runs agents in parallel"),
    (r"\bworktrees?\b", "Uses worktrees to run agents side by side"),
    (r"\btmux\b", "Runs agents in tmux panes"),
    (r"\bsub-?agents?\b|\borchestrat\w+ (?:\w+ ){0,2}(?:agents|sessions|workers)\b", "Orchestrates agents"),
]
TOOLS = [
    (r"\bclaude[ -]code\b", "Claude Code"), (r"\bcodex\b", "Codex"), (r"\bgemini cli\b", "Gemini CLI"),
    (r"\baider\b", "Aider"), (r"\bcursor\b", "Cursor"), (r"\bopen ?hands\b", "OpenHands"), (r"\bcline\b", "Cline"),
    (r"\broo code\b", "Roo Code"), (r"\bamp (?:code|agent)\b", "Amp"),
]
ASK = [
    (r"\b(?:is there|are there|does anyone know(?: of)?|anyone know(?: of)?)(?: a| an| any| some)? (?:good )?(?:tool|app|dashboard|way|ui|gui|setup)",
     "Asks if a tool exists"),
    (r"\bhow (?:do|does|are) (?:you|people|y'?all|others|everyone|folks) (?:manage|track|keep track|monitor|handle|organi[sz]e|juggle|deal with|keeping)",
     "Asks how others manage it"),
    (r"\bwhat (?:do|does|are) (?:you|everyone|people|folks) (?:use|using)\b", "Asks what people use"),
    (r"\b(?:looking for|i need|we need|want|wish (?:there was|there were|i had)|would love|i'?d love) (?:a |an |some |one )?"
     r"(?:simple |good |better |single )?(?:tool|app|dashboard|way|ui|gui|overview|view|status (?:page|board)|place)",
     "Says they're looking for a tool"),
    (r"\b(?:would|i'?d) (?:happily |gladly )?pay\b", "Says they'd pay"),
    (r"\bany recommendations\b|\brecommendations? (?:for|on)\b|\brecommend (?:a|any|me)\b", "Asks for recommendations"),
    (r"\b(?:dashboard|status (?:board|page)|single pane|one (?:screen|place|view))\b[^.?!]{0,60}\b(?:agents?|sessions?|terminals?|claude|codex)\b"
     r"|\b(?:agents?|sessions?|claude|codex)\b[^.?!]{0,60}\b(?:dashboard|status (?:board|page))\b", "Wants one screen for everything"),
]
MAC = r"\bmac(?:book|os| os| mini| studio)?\b|\bapple silicon\b|\bm[1-5] (?:pro|max|air|ultra)\b"
NOT_MAC = r"\bwindows\b|\bwsl\b|\blinux (?:only|server|box|desktop)\b"
RIVAL = (r"\bshow hn\b|\b(?:i|we) (?:just )?(?:built|made|created|wrote|launched|shipped|released|open[- ]sourced)\b"
         r"|\bintroducing\b|\blaunch(?:ing|ed)? (?:my|our)\b|\bcheck out (?:my|our)\b")
JOB = r"\b(?:we'?re hiring|hiring|job (?:opening|posting|offer)|salary|remote position|apply now|recruit\w*)\b"
BIG = r"\b(?:enterprise|our (?:company|org|organization)|team of \d{2,}|kubernetes|k8s|soc ?2)\b"
AGENTIC = r"\bagents?\b|\bclaude\b|\bcodex\b|\bsessions?\b"
BOT = r"\[bot\]$|[-_]bot$|^(?:dependabot|renovate|github-actions)"
DIGEST = r"\b(?:digest|newsletter|changelog|release notes|roundup|weekly|daily report|bản tin)\b|^v?\d{4}[.-]\d"
SCAN = 1800  # people say what they need early; long specs and logs match by accident further down

ETIQUETTE = {
    "Hacker News": "HN dislikes promotion. Lead with the tip, mention Bot Roll Call only if they asked for a tool, no price.",
    "DEV": "A comment has to add something. DEV asks you to say if AI helped write it.",
    "GitHub": "Don't pitch in someone's issue tracker. Read it to learn what people want, or help with the issue.",
    "Indie Hackers": "The comment form asks if an AI wrote it. Post it yourself, in your own words.",
    "Reddit": "Read the subreddit's rules first. Many ban self-promotion outright.",
}
DEFAULT_ETIQUETTE = "Reply in public, in the same thread. No DMs."


def clean(text):
    """Plain text from a post: HTML tags and entities out, spaces squeezed."""
    text = re.sub(r"<(?:p|br|li|div)[^>]*>", "\n", text or "", flags=re.I)
    text = html.unescape(re.sub(r"<[^>]+>", " ", text))
    return re.sub(r"[ \t\r\f\v]+", " ", text).strip()


def found(rules, text):
    """Labels of the rules that match, in order, each once."""
    out = []
    for rx, label in rules:
        if label not in out and re.search(rx, text):
            out.append(label)
    return out


def cut(text, limit):
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + "\u2026"


def quote(text, limit=240):
    """The sentence that shows the need best, plus a question right after it, trimmed to fit a card."""
    flat = " ".join(text.split())
    parts = re.split(r"(?<=[.?!])\s+", flat)
    for rules in (PAIN, ASK, SETUP):
        for rx, _ in rules:
            for i, p in enumerate(parts):
                if re.search(rx, p.lower()):
                    out = p
                    if i + 1 < len(parts) and parts[i + 1].endswith("?") and len(out) + len(parts[i + 1]) < limit:
                        out += " " + parts[i + 1]
                    return cut(out, limit)
    return cut(flat, limit)


def best_quote(post):
    """A sentence from the body when one shows the need, so the card doesn't repeat the title."""
    full, title = clean(post["text"]), clean(post.get("title"))
    body = full[len(title):].strip() if title and full.startswith(title) else ""
    if body and any(re.search(rx, body.lower()) for rules in (PAIN, ASK, SETUP) for rx, _ in rules):
        return quote(body)
    return quote(full)


def ago(seconds):
    d = int(seconds // 86400)
    return "Posted today" if d < 1 else "Posted yesterday" if d < 2 else "Posted %d days ago" % d


def score(text, created, now, comments=0, kind="story", title=""):
    """How likely this person is to buy, 0 to 100, with the reasons. None when it isn't about running agents
    or is too old to answer. `kind`: story, comment, issue, article or manual."""
    t = clean(text)[:SCAN].lower()
    age = now - (created or now)
    if age > MAX_AGE or not re.search(AGENTIC, t):
        return None
    pain, setup, ask, tools = found(PAIN, t), found(SETUP, t), found(ASK, t), found(TOOLS, t)
    if not (pain or setup or (tools and ask)):
        return None
    pts = 0
    pts += min(35, 25 + 5 * (len(pain) - 1)) if pain else 0
    pts += min(25, 18 + 4 * (len(setup) - 1)) if setup else 0
    pts += min(20, 14 + 3 * (len(ask) - 1)) if ask else 0
    pts += 10 if tools else 0
    reasons = pain + setup + ask
    mac = re.search(MAC, t)
    if mac:
        pts += 10
        reasons.append("On a Mac")
    elif re.search(NOT_MAC, t):
        pts -= 15
        reasons.append("Seems to be on Windows or Linux (Bot Roll Call is Mac only)")
    head = clean(title).lower() if title else t[:200]
    rival = bool(re.search(RIVAL, head)) and kind in ("story", "article", "issue")
    if re.search(JOB, t):
        pts -= 40
        reasons.append("Looks like a job post")
    if re.search(BIG, t):
        pts -= 10
        reasons.append("Sounds like a big company, not one person")
    if kind == "story" and comments == 0 and age < 2 * 86400:
        pts += 5
        reasons.append("No replies yet, so a good answer gets seen")
    elif comments > 150:
        pts -= 5
        reasons.append("Busy thread, a reply may get buried")
    fresh = 1.0 if age <= 2 * 86400 else .85 if age <= 7 * 86400 else .6 if age <= 14 * 86400 else .3
    total = max(0, min(100, round(pts * fresh)))
    reasons.append(ago(age))
    return {"score": total, "tier": "hot" if total >= HOT else "warm" if total >= WARM else "cold",
            "role": "rival" if rival else ("intel" if kind == "issue" else "buyer"),
            "reasons": reasons, "tools": tools, "asks": bool(ask), "pain": pain}


# ---------------------------------------------------------------- the reply

def draft(lead, offer=None):
    """A public reply for Michael to edit and post himself. None where pitching would be wrong."""
    o = dict(OFFER, **(offer or {}))
    if lead.get("role") != "buyer":
        return None
    pain, src = " ".join(lead.get("pain") or []), lead.get("source", "")
    claude = "Claude Code" in (lead.get("tools") or [])
    if "waiting" in pain or "ping" in pain or "stuck" in pain:
        tip = ("Claude Code's hooks can run a command when a session stops or needs your input (the Stop and Notification "
               "hooks), so you get a sound or a desktop notification instead of checking every terminal."
               if claude else
               "What helped me most: make every agent announce when it stops or needs you (a sound, a notification, "
               "or one line written to a shared file), so you stop checking each terminal by hand.")
    else:
        tip = ("What helped me most: have every agent write one line, what it's doing and whether it needs me, to the "
               "same place, so there's only one spot to look.")
    if lead.get("asks"):
        if src == "Hacker News":
            pitch = ("I ended up building a small Mac app for this, %s: each agent runs one short command to check in, and "
                     "one private page shows who's working, who's stuck and who's waiting on you. Happy to share a demo if "
                     "it's useful." % o["name"])
        else:
            pitch = ("I built a small Mac app for exactly this, %s: each agent runs one short command to check in, and one "
                     "private page shows who's working, who's stuck and who's waiting on you. I'm setting it up for the "
                     "first few people (%s, %s). Happy to share the %s." % (o["name"], o["price"], o["refund"], o["demo"]))
    else:
        pitch = ("I ran into the same thing and ended up building a little Mac page where every agent checks in. Happy to "
                 "share how it works if that's useful.")
    return tip + "\n\n" + pitch


# ---------------------------------------------------------------- where it looks

def http_get(url, headers=None):
    req = urllib.request.Request(url, headers=dict({"User-Agent": UA, "Accept": "application/json"}, **(headers or {})))
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def iso(stamp):
    """Epoch seconds from an ISO time such as 2026-12-22T10:00:00Z."""
    return datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()


HN_QUERIES = ["claude code agents", "parallel agents", "multiple agents", "coding agents dashboard",
              "keep track agents", "codex agents", "agents worktrees", "agents tmux"]


def hacker_news(since, get):
    """Stories and comments through HN's own search API (hn.algolia.com)."""
    for q in HN_QUERIES:
        url = "https://hn.algolia.com/api/v1/search_by_date?" + urlencode(
            {"query": q, "tags": "(story,comment)", "numericFilters": "created_at_i>%d" % since, "hitsPerPage": 50})
        for h in get(url).get("hits", []):
            story = "story" in (h.get("_tags") or [])
            body = h.get("story_text") if story else h.get("comment_text")
            yield {"id": "hn:%s" % h["objectID"], "source": "Hacker News", "kind": "story" if story else "comment",
                   "url": "https://news.ycombinator.com/item?id=%s" % h["objectID"],
                   "title": h.get("title") or h.get("story_title") or "", "text": (h.get("title") or "") + "\n" + (body or ""),
                   "author": h.get("author") or "", "created": h.get("created_at_i") or 0, "comments": h.get("num_comments") or 0}


GH_QUERIES = ['"claude code" sessions dashboard', '"multiple agents" status', 'agents "keep track"', '"parallel agents" monitor']


def github(since, get):
    """Recent issues through GitHub's public search API. Read to learn, never to pitch."""
    day = datetime.fromtimestamp(since).strftime("%Y-%m-%d")
    for q in GH_QUERIES:
        url = "https://api.github.com/search/issues?" + urlencode(
            {"q": "%s is:issue created:>%s" % (q, day), "sort": "created", "order": "desc", "per_page": 30})
        for it in get(url, {"Accept": "application/vnd.github+json"}).get("items", []):
            yield {"id": "gh:%s" % it["id"], "source": "GitHub", "kind": "issue", "url": it.get("html_url") or "",
                   "title": it.get("title") or "", "text": (it.get("title") or "") + "\n" + (it.get("body") or ""),
                   "author": (it.get("user") or {}).get("login") or "", "created": iso(it["created_at"]),
                   "comments": it.get("comments") or 0}


DEV_TAGS = ["claudecode", "aiagents", "agents", "claude"]


def dev(since, get):
    """Recent articles through DEV's public API (dev.to/api)."""
    for tag in DEV_TAGS:
        for a in get("https://dev.to/api/articles?" + urlencode({"tag": tag, "per_page": 50})) or []:
            when = a.get("published_timestamp") or a.get("published_at")
            if not when or iso(when) < since:
                continue
            yield {"id": "dev:%s" % a["id"], "source": "DEV", "kind": "article", "url": a.get("url") or "",
                   "title": a.get("title") or "", "text": (a.get("title") or "") + "\n" + (a.get("description") or ""),
                   "author": (a.get("user") or {}).get("username") or "", "created": iso(when),
                   "comments": a.get("comments_count") or 0}


SOURCES = {"Hacker News": hacker_news, "GitHub": github, "DEV": dev}
MANUAL = {"reddit.com": "Reddit", "indiehackers.com": "Indie Hackers", "x.com": "X", "twitter.com": "X",
          "linkedin.com": "LinkedIn", "news.ycombinator.com": "Hacker News", "dev.to": "DEV", "github.com": "GitHub",
          "bsky.app": "Bluesky", "threads.net": "Threads", "discord.com": "Discord", "producthunt.com": "Product Hunt"}


# ---------------------------------------------------------------- the file

def blank():
    return {"leads": {}, "gone": {}, "runs": [], "last_run": 0, "running": False}


def load():
    try:
        d = json.loads(FILE.read_text(encoding="utf-8"))
        return dict(blank(), **d) if isinstance(d, dict) else blank()
    except (OSError, ValueError):
        return blank()


def save(d):
    FILE.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix="." + FILE.name + ".", dir=str(FILE.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, 0o644)
        os.replace(tmp, str(FILE))
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


class locked:
    """`with locked() as d:` reads the file under a lock and writes it back when the block ends without an error."""

    def __enter__(self):
        FILE.parent.mkdir(parents=True, exist_ok=True)
        self.lk = open(str(FILE) + ".lock", "w")
        fcntl.flock(self.lk, fcntl.LOCK_EX)
        self.d = load()
        return self.d

    def __exit__(self, kind, *rest):
        try:
            if kind is None:
                save(self.d)
        finally:
            fcntl.flock(self.lk, fcntl.LOCK_UN)
            self.lk.close()


def stamp(now):
    return datetime.fromtimestamp(now).strftime("%Y-%m-%d %H:%M")


def noise(post):
    """Posts no person wrote for help: bots, digests, release notes, and posts mostly not in English."""
    if re.search(BOT, (post.get("author") or "").lower()) or re.search(DIGEST, clean(post.get("title")).lower()):
        return True
    letters = [c for c in clean(post.get("text"))[:SCAN] if c.isalpha()]
    return bool(letters) and sum(c.isascii() for c in letters) / len(letters) < .7


def merge(d, post, now):
    """Score one post and keep it if it's a lead. Returns the lead when it is new, else None."""
    if post["id"] in d["gone"] or noise(post):
        return None
    s = score(post["text"], post["created"], now, post.get("comments", 0), post["kind"], post.get("title", ""))
    if not s or s["score"] < WARM:
        return None
    old = d["leads"].get(post["id"])
    lead = dict(old or {"status": "new", "history": [{"at": stamp(now), "status": "new"}], "note": "", "follow": None,
                        "found": now})
    lead.update(id=post["id"], source=post["source"], kind=post["kind"], url=post["url"], title=clean(post.get("title"))[:200],
                author=post.get("author", "")[:60], created=post["created"], comments=post.get("comments", 0),
                quote=best_quote(post), **s)
    lead["etiquette"] = ETIQUETTE.get(lead["source"], DEFAULT_ETIQUETTE)
    if lead["status"] == "new":
        lead["reply"] = draft(lead)
    d["leads"][post["id"]] = lead
    return None if old else lead


def prune(d, now):
    for k, x in list(d["leads"].items()):
        if x["status"] in ("new", "skip", "lost") and now - x.get("found", now) > KEEP:
            d["gone"][k] = now
            del d["leads"][k]
    for k, t in list(d["gone"].items()):
        if now - t > GONE:
            del d["gone"][k]


# ---------------------------------------------------------------- doing things

def find(now=None, get=http_get, force=False, sources=None, pause=1.0):
    """Search every source once and keep the leads. Returns what the run did."""
    now = now or time.time()
    with locked() as d:
        if not force and now - d["last_run"] < GAP:
            raise ValueError("Leads were searched less than 20 minutes ago. Try again in %d min."
                             % max(1, round((GAP - (now - d["last_run"])) / 60 + .49)))
        first = not d["runs"]
        d["last_run"], d["running"] = now, True
    since, posts, errors, t0 = int(now - MAX_AGE), [], {}, time.time()
    for name, fn in (sources or SOURCES).items():
        try:
            for p in fn(since, get):
                posts.append(p)
        except urllib.error.HTTPError as e:
            errors[name] = "%s said %d%s" % (name, e.code, ", too many requests" if e.code in (403, 429) else "")
        except Exception as e:  # one site failing must not stop the others
            errors[name] = "%s couldn't be read (%s)" % (name, str(e)[:100])
        if pause:
            time.sleep(pause)
    with locked() as d:
        fresh = [x for x in (merge(d, p, now) for p in posts) if x]
        prune(d, now)
        hot = [x for x in fresh if x["tier"] == "hot" and x["role"] == "buyer"]
        run = {"at": stamp(now), "read": len(posts), "new": len(fresh), "hot": len(hot), "errors": errors,
               "took": round(time.time() - t0)}
        d["runs"] = (d["runs"] + [run])[-30:]
        d["running"] = False
    if hot and not first:  # the very first run would buzz for every lead in the last 30 days
        tell(hot)
    return run


def act(body, now=None):
    """One change from Jarvis's page: find, set or add. Raises ValueError with a sentence for Michael."""
    a = body.get("action")
    if a == "find":
        d = load()
        if busy(d, time.time()):
            raise ValueError("A search is already running.")
        if time.time() - d["last_run"] < GAP:
            raise ValueError("Leads were searched less than 20 minutes ago. Try again in %d min."
                             % max(1, round((GAP - (time.time() - d["last_run"])) / 60 + .49)))
        threading.Thread(target=lambda: _quiet(find), daemon=True).start()
        return {"what": "Looking for leads. They show up here in about a minute", "at": iso_now()}
    if a == "set":
        lead = set_status(str(body.get("id", "")), str(body.get("status", "")), body.get("note"), now)
        return {"what": "%s: %s" % (lead["title"][:60] or lead["source"], label(lead["status"])), "at": iso_now()}
    if a == "add":
        lead = add_post(str(body.get("url", "")), str(body.get("text", "")), str(body.get("note", "")), now)
        return {"what": "Lead added, score %d" % lead["score"], "at": iso_now()}
    raise ValueError("Unknown leads change.")


def busy(d, now):
    """A search is running. A flag older than 10 minutes is from a run that died."""
    return bool(d.get("running")) and now - d["last_run"] < 600


def _quiet(fn):
    try:
        fn()
    except Exception as e:
        with locked() as d:
            d["running"] = False
            d["runs"] = (d["runs"] + [{"at": stamp(time.time()), "read": 0, "new": 0, "hot": 0,
                                       "errors": {"Search": str(e)[:160]}, "took": 0}])[-30:]


def iso_now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def label(status):
    return {"new": "New", "replied": "You replied", "talking": "Talking", "demo": "Demo sent", "won": "Paid",
            "lost": "Lost", "skip": "Skipped"}[status]


def set_status(lid, status, note=None, now=None):
    now = now or time.time()
    if status not in STATUSES:
        raise ValueError("Status must be one of: " + ", ".join(STATUSES))
    with locked() as d:
        lead = d["leads"].get(lid)
        if not lead:
            raise ValueError("No lead with that id.")
        lead["status"] = status
        lead["follow"] = now + FOLLOW[status] * 86400 if status in FOLLOW else None
        if note:
            lead["note"] = " ".join(str(note).split())[:500]
        lead["history"] = (lead.get("history", []) + [{"at": stamp(now), "status": status}])[-20:]
        return dict(lead)


def add_post(url, text, note="", now=None):
    """A post Michael found himself. Always kept, because he chose it."""
    now = now or time.time()
    url, text = url.strip(), " ".join(text.split())
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise ValueError("That link doesn't start with http:// or https://.")
    if not text:
        raise ValueError("Paste what they said, so the lead can be scored.")
    host = parts.netloc.lower().split(":")[0]
    host = host[4:] if host.startswith("www.") else host
    source = next((v for k, v in MANUAL.items() if host == k or host.endswith("." + k)), host)
    lid = "by-hand:" + re.sub(r"[^a-z0-9]+", "-", (host + parts.path).lower()).strip("-")[:90]
    s = score(text, now, now, 0, "manual") or {"score": 0, "tier": "warm", "role": "buyer", "reasons": [], "tools": [],
                                               "asks": False, "pain": []}
    s["tier"] = "hot" if s["score"] >= HOT else "warm"
    s["role"] = "buyer"
    s["reasons"] = ["You added it by hand"] + [r for r in s["reasons"] if r != "Posted today"]
    with locked() as d:
        d["gone"].pop(lid, None)
        old = d["leads"].get(lid, {})
        lead = dict(old or {"status": "new", "history": [{"at": stamp(now), "status": "new"}], "follow": None, "found": now})
        lead.update(id=lid, source=source, kind="manual", url=url, title=text[:90], author="", created=now, comments=0,
                    quote=quote(text), note=" ".join(note.split())[:500] or old.get("note", ""), **s)
        lead["etiquette"] = ETIQUETTE.get(source, DEFAULT_ETIQUETTE)
        lead["reply"] = draft(lead) if lead["status"] == "new" else old.get("reply")
        d["leads"][lid] = lead
        return dict(lead)


def tell(hot):
    """Phone alert for new hot leads, through Jarvis's alerts if they're set up. Public post titles only."""
    hour = datetime.now().hour
    if QUIET[0] <= hour or hour < QUIET[1]:
        return
    best = max(hot, key=lambda x: x["score"])
    title = "%d new hot lead%s" % (len(hot), "" if len(hot) == 1 else "s")
    body = "%s, score %d: %s" % (best["source"], best["score"], best["title"][:90] or best["quote"][:90])
    try:
        import alerts  # Jarvis's ntfy sender, when this file sits in the app folder
        for name in ("send", "push", "notify"):
            fn = getattr(alerts, name, None)
            if callable(fn):
                try:
                    fn(title, body, best["url"])
                except TypeError:
                    fn(title + ". " + body)
                break
    except Exception:
        pass
    report = APP / "report.py"
    if report.is_file():
        subprocess.run([sys.executable, str(report), "leads", "done", "Michael, %s. Best: %s" % (title.lower(), body),
                        "--name", "Leads", "--job", "Find people who need Bot Roll Call"],
                       capture_output=True, timeout=30)


def loop():
    """Jarvis's server runs this in the background: one search every 6 hours."""
    while True:
        time.sleep(60)
        try:
            d = load()
            if time.time() - d["last_run"] >= EVERY:
                find()
        except Exception as e:
            print("leads:", e, flush=True)


# ---------------------------------------------------------------- what Jarvis shows

def view(now=None, customers=None):
    now = now or time.time()
    d = load()
    leads = sorted(d["leads"].values(), key=lambda x: (-x["score"], -x["created"]))
    buyers = [x for x in leads if x["role"] == "buyer"]
    new = [x for x in buyers if x["status"] == "new"]
    follow = sorted([x for x in buyers if x["status"] in OPEN], key=lambda x: x.get("follow") or now)
    week = [x for x in buyers if now - x.get("found", 0) < 7 * 86400]
    won = [x for x in buyers if x["status"] == "won"]
    places = sorted({x["source"] for x in buyers if x["status"] in OPEN + ("won", "lost")})
    last = d["runs"][-1] if d["runs"] else None
    slim = lambda x: dict((k, x.get(k)) for k in (
        "id", "source", "kind", "url", "title", "author", "quote", "score", "tier", "reasons", "status", "note", "reply",
        "etiquette", "comments")) | {"posted": stamp(x["created"]), "follow": stamp(x["follow"]) if x.get("follow") else None,
                                     "due": bool(x.get("follow") and x["follow"] <= now), "next": NEXT[x["status"]]}
    return {
        "hot": [slim(x) for x in new if x["tier"] == "hot"][:20],
        "warm": [slim(x) for x in new if x["tier"] == "warm"][:20],
        "follow": [slim(x) for x in follow][:20],
        "rivals": [slim(x) for x in leads if x["role"] == "rival" and x["status"] != "skip"][:8],
        "intel": [slim(x) for x in leads if x["role"] == "intel" and x["status"] != "skip"][:8],
        "counts": {"hot": sum(x["tier"] == "hot" for x in new), "warm": sum(x["tier"] == "warm" for x in new),
                   "open": len(follow), "due": sum(1 for x in follow if x.get("follow") and x["follow"] <= now),
                   "week": len(week), "won": len(won), "places": len(places)},
        "places": places, "last": last, "running": busy(d, now),
        "next_run": stamp(d["last_run"] + EVERY) if d["last_run"] else None,
        "can_find": now - d["last_run"] >= GAP and not busy(d, now),
        "sources": list(SOURCES) + ["By hand"],
    }


def add(s):
    """Jarvis's server calls this while it builds /api/state, like the other pages."""
    try:
        s["leads"] = view()
    except Exception:  # a file that can't be read must not take the whole desk down
        s["leads"] = None


# ---------------------------------------------------------------- command line

def show(x, full=False):
    kind = x["tier"] if x["role"] == "buyer" else x["role"]
    head = "%3d  %-5s %-12s %-8s %s" % (x["score"], kind, x["source"][:12], label(x["status"]), x["title"][:70] or x["quote"][:70])
    if not full:
        return head + "\n     " + x["id"]
    out = [head, "id: " + x["id"], "link: " + x["url"], "said: " + x["quote"], "why: " + "; ".join(x["reasons"])]
    if x.get("note"):
        out.append("note: " + x["note"])
    out.append("etiquette: " + x["etiquette"])
    out.append("draft reply:\n" + (x.get("reply") or "(none: don't pitch here)"))
    return "\n".join(out)


def main(argv):
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        return 0
    cmd, rest = argv[0], argv[1:]
    try:
        if cmd == "find":
            r = find(force="--force" in rest)
            print("Read %d posts: %d new leads, %d hot. Took %ds." % (r["read"], r["new"], r["hot"], r["took"]))
            for e in r["errors"].values():
                print("  " + e)
        elif cmd == "list":
            d = load()
            xs = sorted(d["leads"].values(), key=lambda x: -x["score"])
            xs = xs if "--all" in rest else [x for x in xs if x["status"] not in ("skip", "lost")]
            print("\n".join(show(x) for x in xs) or "No leads yet. Run: python3 leads.py find")
        elif cmd == "show":
            x = load()["leads"].get(rest[0]) if rest else None
            print(show(x, True) if x else "No lead with that id.")
        elif cmd == "set":
            x = set_status(rest[0], rest[1], " ".join(rest[2:]) or None)
            print("%s is now %s." % (x["id"], label(x["status"])))
        elif cmd == "add":
            x = add_post(rest[0], rest[1], " ".join(rest[2:]))
            print(show(x, True))
        elif cmd == "stats":
            v = view()
            c = v["counts"]
            print("Hot %d, warm %d, being worked %d (%d due), found this week %d, paid %d, communities replied in %d."
                  % (c["hot"], c["warm"], c["open"], c["due"], c["week"], c["won"], c["places"]))
            if v["last"]:
                print("Last search %s: read %d, %d new, %d hot." % (v["last"]["at"], v["last"]["read"], v["last"]["new"], v["last"]["hot"]))
        else:
            print(__doc__)
            return 1
    except (ValueError, IndexError) as e:
        print(str(e) or __doc__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
