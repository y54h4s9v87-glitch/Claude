// The Leads page: people who need Bot Roll Call, found and scored by leads.py, through /api/state (leads).
// Nothing on this page posts, comments or sends a message. Replies are copied for Michael to post himself.
let H = null, S0 = null;
const form = { url: "", text: "", note: "" };
const open = new Set();          // draft replies left open survive the redraw every minute
const pad = k => String(k).padStart(2, "0");
const nowIso = () => { const d = new Date(); return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`; };
const MOVES = {
  new: [["replied", "I replied"], ["skip", "Skip"]],
  replied: [["talking", "They answered"], ["lost", "No answer"]],
  talking: [["demo", "Demo sent"], ["lost", "Lost"]],
  demo: [["won", "Paid"], ["lost", "Lost"]],
  won: [], lost: [["new", "Reopen"]], skip: [["new", "Reopen"]],
};
const STATUS = { new: "New", replied: "You replied", talking: "Talking", demo: "Demo sent", won: "Paid", lost: "Lost", skip: "Skipped" };

export function leads(S, h) {
  H = h; S0 = S;
  const L = S.leads, { hero, fig, fact, esc, n, many, when } = h;
  if (!L) return `<p class="loading">The leads file can\u2019t be read right now.</p>`;
  const c = L.counts, last = L.last, all = [...L.hot, ...L.warm, ...L.follow];
  const find = `<div class="aside"><button class="btn" data-lead-find${L.can_find ? "" : " disabled"}>${L.running ? "Searching\u2026" : "Find leads now"}</button>
    <small>${L.running ? "Reading public posts" : L.next_run ? `Next search by itself ${when(L.next_run)}` : "Searches by itself every 6 hours"}</small></div>`;
  const card = x => `<li class="lead ${esc(x.tier)}" id="lead-${esc(x.id)}">
      <div class="score"><strong>${n(x.score)}</strong><small>${x.tier === "hot" ? "Hot" : "Warm"}</small></div>
      <div class="body">
        <a class="title" href="${esc(x.url)}" target="_blank" rel="noopener">${esc(x.title || x.quote)}</a>
        <small>${esc(x.source)}${x.author ? `, ${esc(x.author)}` : ""}, posted ${esc(when(x.posted))}${x.comments ? `, ${many(x.comments, "reply", "replies")}` : ""}${x.status !== "new" ? `. ${STATUS[x.status]}` : ""}</small>
        ${x.quote && x.quote !== x.title ? `<blockquote>${esc(x.quote)}</blockquote>` : ""}
        <ul class="why">${x.reasons.map(r => `<li>${esc(r)}</li>`).join("")}</ul>
        ${x.reply ? `<details class="reply" data-lead-open="${esc(x.id)}"${open.has(x.id) ? " open" : ""}><summary>Draft reply</summary>
          <textarea readonly rows="7" data-key="r-${esc(x.id)}" aria-label="Draft reply to ${esc(x.author || x.source)}">${esc(x.reply)}</textarea></details>` : ""}
        <p class="rule">${esc(x.etiquette)}</p>
        ${x.note ? `<p class="note">${esc(x.note)}</p>` : ""}
      </div>
      <div class="acts">${x.reply ? `<button class="btn" data-lead-copy="${esc(x.id)}">Copy reply</button>` : ""}
        ${MOVES[x.status].map(([to, say]) => `<button class="btn" data-lead-set="${esc(x.id)}" data-to="${to}">${say}</button>`).join("")}</div></li>`;
  const chase = x => `<li class="chase${x.due ? " due" : ""}"><span>${x.due ? "Due now" : `Check ${esc(when(x.follow))}`}</span>
      <div><a class="link" href="${esc(x.url)}" target="_blank" rel="noopener">${esc(x.title || x.quote)}</a>
      <small>${esc(STATUS[x.status])} on ${esc(x.source)}${x.author ? ` to ${esc(x.author)}` : ""}. Next: ${esc(x.next)}${x.note ? `. ${esc(x.note)}` : ""}</small></div>
      <div class="acts">${MOVES[x.status].map(([to, say]) => `<button class="btn" data-lead-set="${esc(x.id)}" data-to="${to}">${say}</button>`).join("")}</div></li>`;
  const other = x => `<li><a class="link" href="${esc(x.url)}" target="_blank" rel="noopener">${esc(x.title || x.quote)}</a><small>${esc(x.source)}, ${esc(when(x.posted))}. ${esc(x.reasons.slice(0, 2).join(". "))}</small></li>`;
  const errs = last ? Object.values(last.errors || {}) : [];
  return hero("skyline", "Miami skyline at night", c.hot ? `${many(c.hot, "hot lead")}.` : "No hot leads right now.",
      fig("Hot leads", n(c.hot), "giant", c.hot) + fig("Follow-ups due", n(c.due), "second", c.due),
      fact("Last search", last ? when(last.at) : "Not yet", last ? `${many(last.read, "post")} read, ${n(last.new)} new` : "Press Find leads now")
      + fact("Being worked", n(c.open), `${many(c.won, "customer")}, replied in ${many(c.places, "community", "communities")}`) + find)
    + `<section class="block"><div class="head"><h2>Hot leads.</h2><p>People who said in public that they lose track of their AI agents, newest and strongest first. Read the post, copy the reply, make it yours, post it there yourself. Never as a DM. <a class="link" href="#/leads">All leads</a></p></div>
      ${L.hot.length ? `<ol class="leads">${L.hot.map(card).join("")}</ol>` : `<p class="empty">${last ? "None in the last search. Warm ones are below." : "No search has run yet."}</p>`}</section>`
    + (L.follow.length ? `<section class="block"><div class="head"><h2>Follow up.</h2><p>Leads you replied to. Check back when it says, then press what happened.</p></div><ol class="chases">${L.follow.map(chase).join("")}</ol></section>` : "")
    + (L.warm.length ? `<section class="block"><div class="head"><h2>Warm leads.</h2><p>A real need, but they didn\u2019t ask for a tool, or the post is older. A helpful answer without a pitch fits best.</p></div><ol class="leads">${L.warm.map(card).join("")}</ol></section>` : "")
    + `<section class="block"><div class="head"><h2>Add a lead by hand.</h2><p>For Reddit, Indie Hackers, X or anywhere the bot isn\u2019t allowed to read. Paste the link and what they said, and it\u2019s scored and gets a draft.</p></div>
      <form class="lead-add" id="lead-add" novalidate>
        <label>Link<input name="url" type="url" inputmode="url" autocomplete="off" data-lead-form="url" data-key="lead-url" value="${esc(form.url)}" placeholder="https://www.reddit.com/r/ClaudeAI/comments/\u2026"></label>
        <label>What they said<textarea name="text" rows="3" data-lead-form="text" data-key="lead-text">${esc(form.text)}</textarea></label>
        <label>Note, if you want<input name="note" autocomplete="off" data-lead-form="note" data-key="lead-note" value="${esc(form.note)}" placeholder="Where you saw it"></label>
        <button class="btn" type="submit">Add and score it</button></form></section>`
    + (L.intel.length ? `<section class="block"><div class="head"><h2>What people ask for.</h2><p>Feature requests on GitHub. Don\u2019t pitch in someone\u2019s issue tracker; read them to learn what buyers want.</p></div><ul class="others">${L.intel.map(other).join("")}</ul></section>` : "")
    + (L.rivals.length ? `<section class="block"><div class="head"><h2>What others are building.</h2><p>Launches of tools like Bot Roll Call. Worth knowing before a buyer brings one up.</p></div><ul class="others">${L.rivals.map(other).join("")}</ul></section>` : "")
    + `<section class="block"><div class="head"><h2>How it looks for leads.</h2><p>It reads ${esc(L.sources.slice(0, -1).join(", "))} through their own public search, and whatever you add by hand. It never posts, comments or sends a message, and it never contacts anyone.</p></div>
      ${errs.length ? `<ul class="others">${errs.map(e => `<li><small>${esc(e)}</small></li>`).join("")}</ul>` : ""}</section>`;
}

/* buttons and the form. app.js only listens for its own data- names, so these don't collide */
async function send(body, b) {
  if (b) b.setAttribute("aria-busy", "true");
  try { const d = await H.post("/api/leads", body); H.saved(d.what, d.at, false); return d; }
  catch (err) { b?.removeAttribute("aria-busy"); H.saved(err instanceof TypeError ? "The desk\u2019s server isn\u2019t answering." : err.message, "", false, true); }
}

async function copy(text) {
  try { await navigator.clipboard.writeText(text); return true; } catch (e) { /* the Mac app's window may not allow it; fall back */ }
  const t = document.createElement("textarea");
  t.value = text; t.setAttribute("readonly", ""); t.className = "sr"; document.body.append(t); t.select();
  let ok = false;
  try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
  t.remove();
  return ok;
}

const find = id => S0?.leads && [...S0.leads.hot, ...S0.leads.warm, ...S0.leads.follow].find(x => x.id === id);

document.addEventListener("click", async e => {
  const b = e.target.closest("[data-lead-find], [data-lead-set], [data-lead-copy]");
  if (!b || b.disabled || !H) return;
  if (b.matches("[data-lead-copy]")) {
    const x = find(b.dataset.leadCopy);
    if (!x?.reply) return;
    const ok = await copy(x.reply);
    H.saved(ok ? "Reply copied. Make it yours, then post it there yourself" : "Couldn\u2019t copy. Open Draft reply and copy the text by hand", nowIso(), false, !ok);
  } else if (b.matches("[data-lead-find]")) {
    if (await send({ action: "find" }, b)) for (const t of [30000, 75000]) setTimeout(() => document.dispatchEvent(new Event("visibilitychange")), t);
  } else {
    await send({ action: "set", id: b.dataset.leadSet, status: b.dataset.to }, b);
  }
});

document.addEventListener("input", e => { const k = e.target.dataset?.leadForm; if (k) form[k] = e.target.value; });
document.addEventListener("toggle", e => { const id = e.target.dataset?.leadOpen; if (id) e.target.open ? open.add(id) : open.delete(id); }, true);

document.addEventListener("submit", async e => {
  if (e.target.id !== "lead-add") return;
  e.preventDefault();
  if (!/^https?:\/\/\S+$/.test(form.url.trim())) return H.saved("Paste the post\u2019s link, starting with https://", "", false, true);
  if (!form.text.trim()) return H.saved("Paste what they said, so it can be scored", "", false, true);
  const body = { action: "add", url: form.url.trim().slice(0, 500), text: form.text.trim(), note: form.note.trim().slice(0, 300) };
  while (new TextEncoder().encode(JSON.stringify(body)).length > 4000) body.text = body.text.slice(0, -200); // the server takes 4 KB
  if (await send(body, e.target.querySelector("button"))) { form.url = form.text = form.note = ""; H.saved("Lead added. It\u2019s in Hot or Warm leads", nowIso(), false); }
});
