# Leads for Bot Roll Call

A leads bot that runs inside Jarvis. It finds people who say in public that they run several AI coding agents and lose track of them, which is the problem Bot Roll Call solves. It scores each one, drafts a reply for you to post, and tracks each lead until it's a sale or a no.

**It never posts, comments or sends a message to anyone.** It only reads public posts through each site's own official search. You decide what to post, and you post it yourself.

## What it does

- **Finds leads every 6 hours**, from:
  - Hacker News (Algolia search API)
  - GitHub issues (search API)
  - DEV (articles API)
  
  You can also add posts by hand from Reddit, Indie Hackers, X or anywhere else.
- **Scores each post from 0 to 100** and shows why, using these signals:
  - Do they lose track of agents?
  - Are their agents stuck waiting for input?
  - Do they run several agents at once?
  - Did they ask for a tool?
  - Are they on a Mac?
  
  It filters out job posts, big companies, bots, digests and release notes, and posts older than 30 days. Launches of similar tools are filed under "What others are building", and GitHub issues go under "What people ask for" (no pitching in issue trackers).
- **Drafts a reply that helps first.** It gives a real answer before anything else, such as Claude Code's Stop and Notification hooks. Bot Roll Call is only mentioned if the person asked for a tool. On Hacker News the draft never includes a price. Each card shows that community's rules.
- **Tracks every lead** through: New → You replied → Talking → Demo sent → Paid / Lost. It sets follow-up dates (2 days after a reply, 1 day while talking, 2 days after a demo) and keeps your notes.
- **Alerts you about new hot leads** with a phone alert (never during quiet hours, 11 PM–8 AM) and a line on the Team page.

## Use it

In Jarvis, open the Team tab. Hot leads and follow-ups show there, and the full page is at `#/leads`. From the command line:

```
python3 leads.py find [--force]                  search now (at most once every 20 minutes unless forced)
python3 leads.py list [--all]                    the leads, best first
python3 leads.py show ID                         one lead with its draft reply
python3 leads.py set ID STATUS [NOTE]            new, replied, talking, demo, won, lost, skip
python3 leads.py add URL "what they said" [NOTE] a post you found yourself
python3 leads.py stats                           counts for the stop rule
```

Leads are saved in `data/leads.json` next to Jarvis's server. To save them somewhere else, set `JARVIS_LEADS`.

## Install into Jarvis

```
python3 install.py <Jarvis app folder> add     # backs up first; changes nothing unless every patch fits
python3 install.py <Jarvis app folder> undo    # puts Jarvis back; keeps data/leads.json
```

Quit and reopen Jarvis after either one. It needs only Python 3.9's standard library. Tests: `pytest tests/test_leads.py tests/test_leads_install.py`.
