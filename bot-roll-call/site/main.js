// Page logic: the team, the roll call itself, the board, and the sound. The 3D lives in stage.js.
import { createStage } from "./stage.js";

// Sample team. s: here (working or done), ask (needs an answer), stuck (went quiet: said it was working, then sent nothing for 20 minutes or more).
const SAMPLE = ["Researcher", "Writer", "Inbox", "Builder", "Tester", "Scheduler", "Bookkeeper", "Night shift"];
const REPLIES = [
  { s: "here", state: "Working", text: "Reading the last 3 of 12 sources.", ago: "1 min ago" },
  { s: "here", state: "Working", text: "Drafting the pricing page.", ago: "2 min ago" },
  { s: "ask", state: "Needs you", text: "Can I send the reply to the supplier?", ago: "6 min ago" },
  { s: "here", state: "Done", text: "The signup form is finished.", ago: "9 min ago" },
  { s: "here", state: "Working", text: "Running the checks again.", ago: "Just now" },
  { s: "stuck", state: "Went quiet", text: "Started the export. No word since.", ago: "42 min ago" },
  { s: "here", state: "Done", text: "All 31 receipts are filed.", ago: "14 min ago" },
  { s: "here", state: "Working", text: "Backing up today's files.", ago: "3 min ago" },
];
const KEY = "botrollcall.names";
const $ = id => document.getElementById(id);
const still = matchMedia("(prefers-reduced-motion: reduce)");
const wait = ms => new Promise(r => setTimeout(r, ms));

const parse = text => [...new Set(text.split(",").map(n => n.trim().slice(0, 18)).filter(Boolean))].slice(0, 8);

// Short teams still get one agent that asks and one that is silent, so the demo keeps its point.
export function cast(names) {
  const order = { 1: [5], 2: [0, 5], 3: [0, 2, 5], 4: [0, 2, 3, 5], 5: [0, 1, 2, 5, 3] }[names.length] || REPLIES.keys();
  const picks = [...order];
  return names.map((name, i) => ({ name, ...REPLIES[picks[i]] }));
}

let team = [], stage = null, run = 0, audio = null;

function load() {
  try { const n = parse(localStorage.getItem(KEY) || ""); if (n.length) return n; } catch { /* storage may be blocked */ }
  return SAMPLE;
}

function drawBoard() {
  const rank = { ask: 0, stuck: 1, here: 2 };
  $("rows").replaceChildren(...[...team].sort((a, b) => rank[a.s] - rank[b.s]).map(a => {
    const li = document.createElement("li");
    li.className = a.s;
    for (const [tag, text] of [["b", a.name], ["span", a.state], ["p", a.text], ["time", a.ago]]) {
      const el = document.createElement(tag); el.textContent = text; li.append(el);
    }
    return li;
  }));
}

const tally = () => {
  const n = s => team.filter(a => a.s === s).length;
  const ok = n("here"), stuck = team.filter(a => a.s === "stuck").map(a => a.name), ask = team.filter(a => a.s === "ask").map(a => a.name);
  return [`${ok} of ${team.length} ${ok === 1 ? "is" : "are"} fine.`, stuck.length && `${stuck.join(", ")} went quiet.`, ask.length && `${ask.join(", ")} needs an answer.`].filter(Boolean).join(" ");
};
const line = a => a.s === "stuck" ? `${a.name}? No answer.` : a.s === "ask" ? `${a.name}: Here. ${a.text}` : `${a.name}: Here. ${a.text}`;

/* Sound: the browser's own voice calls the names, and each bot answers with a short chirp. */
function speak(text) {
  if (!window.speechSynthesis) return wait(500);
  return Promise.race([wait(1800), new Promise(done => {
    const u = new SpeechSynthesisUtterance(text);
    u.rate = 1.05; u.pitch = .8; u.onend = u.onerror = done;
    speechSynthesis.speak(u);
  })]);
}
function chirp(i, s) {
  if (!audio) return;
  const notes = s === "stuck" ? [[70, .5]] : s === "ask" ? [[440, .12], [660, .2]] : [[330 + i * 40, .09], [495 + i * 60, .14]];
  let t = audio.currentTime + .02;
  for (const [f, d] of notes) {
    const o = audio.createOscillator(), g = audio.createGain();
    o.type = s === "stuck" ? "triangle" : "sine"; o.frequency.value = f;
    g.gain.setValueAtTime(0, t); g.gain.linearRampToValueAtTime(.12, t + .015); g.gain.exponentialRampToValueAtTime(.001, t + d + .12);
    o.connect(g).connect(audio.destination); o.start(t); o.stop(t + d + .15); t += d;
  }
}

function finish() {
  team.forEach((a, i) => stage?.answer(i, a.s, true));
  stage?.focus(-1);
  $("caption").textContent = "";
  $("tally").textContent = tally();
}

async function callRoll(loud) {
  const me = ++run, live = () => me === run;
  window.speechSynthesis?.cancel();
  if (loud) try { audio ||= new AudioContext(); audio.resume(); } catch { audio = null; }
  if (!stage || (still.matches && !loud)) return finish();
  stage.sleep(); $("tally").textContent = ""; $("caption").textContent = "";
  await wait(700);
  for (let i = 0; i < team.length; i++) {
    if (!live()) return;
    const a = team[i];
    stage.focus(i, a.s === "stuck");
    $("caption").textContent = `${a.name}?`;
    await (loud ? speak(a.name) : wait(330));
    if (!live()) return;
    if (a.s === "stuck") await wait(900); // the silence is the point
    if (!live()) return;
    stage.answer(i, a.s);
    if (loud) chirp(i, a.s);
    $("caption").textContent = line(a);
    await wait(a.s === "here" ? (loud ? 750 : 520) : 1700);
  }
  if (live()) finish();
}

function setTeam(names, save) {
  team = cast(names);
  $("names").value = names.join(", ");
  if (save) try { localStorage.setItem(KEY, names.join(",")); } catch { /* demo still works */ }
  drawBoard();
  stage?.setTeam(team.map(a => a.name));
}

try {
  stage = createStage($("scene"), $("labels"), still, i => {
    run++; window.speechSynthesis?.cancel();
    finish(); stage.focus(i, team[i].s === "stuck"); $("caption").textContent = line(team[i]);
  });
} catch (e) { // no WebGL: the page still works as a normal page
  console.warn("3D is unavailable:", e.message);
  document.body.classList.add("nogl");
}
setTeam(load());
$("loud").addEventListener("click", () => callRoll(true));
$("quiet").addEventListener("click", () => callRoll(false));
$("team").addEventListener("submit", e => {
  e.preventDefault();
  const names = parse($("names").value);
  if (!names.length) return $("names").focus();
  setTeam(names, true);
  document.querySelector(".hero").scrollIntoView();
  callRoll(false);
});
$("reset").addEventListener("click", () => {
  setTeam(SAMPLE); try { localStorage.removeItem(KEY); } catch { /* nothing saved */ }
  finish();
});
callRoll(false);
