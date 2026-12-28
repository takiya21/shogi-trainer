import { GOTE, HAND_ORDER, KANJI, SENTE, legalMoves, parseSfen, sq, sqName } from "../site/shogi.js";
import { draw } from "./graph.js";
import { START, branchedAt, go, lastMoveJa, open, play, position, toMain, view } from "./line.js";

const $ = (id) => document.getElementById(id);
const el = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };
const KEY = "shogi-study";

let line = open(START, []), side = SENTE, picked = null, running = true;
let stream = null, info = null, message = "", model = "";
let pos = position(line);
let record = null;   // 開いた棋譜の、自分の側・勝敗・日時。問題を作るときに使う
let evals = [], scanning = false, plyAt = null;   // evals: 本譜の各局面の評価値(先手から見た値) / plyAt: グラフの横位置→手数

// --- 解析。画面を見ている間だけつなぐ。つなぎを切ると、PCのエンジンも止まる ---
function disconnect() { stream?.close(); stream = null; }

function analyze() {
  disconnect();
  info = null;
  message = "";
  if (!(running || scanning) || document.hidden) return renderInfo();
  message = "PCにつないでいます…";
  const s = stream = new EventSource(scanning
    ? `../api/scan?${new URLSearchParams({ sfen: line.sfen, moves: line.main.join(" "), from: evals.indexOf(null) })}`
    : `../api/analyze?${new URLSearchParams({ sfen: line.sfen, moves: line.moves.slice(0, line.at).join(" ") })}`);
  const stop = (text) => { s.close(); stream = null; running = scanning = false; message = text; };
  s.onmessage = (e) => {
    if (s !== stream) return;
    const m = JSON.parse(e.data);
    if (m.lines?.length) info = m;
    if (m.state === "scan") evals[m.ply] = { score: m.score, winrate: m.winrate };
    // 時間をかけて読んだ局面は、グラフの値もその結果に置き換える
    if (m.lines?.length && m.ms >= 3000 && onMain()) evals[line.at] = { score: m.lines[0].score, winrate: m.lines[0].winrate };
    if (scanning && m.state === "done") { scanning = false; running = true; save(); return analyze(); }
    message = m.state === "starting" ? "エンジンを起動しています…" : "";
    if (m.state === "mated") stop("詰みの局面です。");
    if (m.state === "done") stop("読み終わりました。");
    if (m.state === "taken") stop("別の画面で解析を始めたので、ここでは止めました。");
    if (m.state === "error") stop(m.message);
    renderInfo();
  };
  s.onerror = () => { if (s === stream) { stop("PCにつながりません。PCの電源と、研究サイトが動いているかを確かめてください。"); renderInfo(); } };
  renderInfo();
}
document.addEventListener("visibilitychange", () => {
  if (document.hidden) disconnect();
  else if (running || scanning) analyze();
});

const onMain = () => line.moves === line.main || line.at <= branchedAt(line);
function save() { try { localStorage.setItem(KEY, JSON.stringify({ line, side, evals, record })); } catch { /* 覚えられなくても使える */ } }

// --- 局面を動かす ---
function move(next, restart = false) {
  const moved = restart || next.at !== line.at || next.moves !== line.moves;
  line = next;
  pos = position(line);
  picked = null;
  $("promote").hidden = true;
  save();
  render();
  if (moved && !scanning) { running = true; schedule(); }
}
// つまみを動かしている間など、続けて動いたときは最後の局面だけを解析する
let timer = 0;
function schedule() { disconnect(); info = null; message = ""; renderInfo(); clearTimeout(timer); timer = setTimeout(analyze, 150); }

function load(g, at) {
  side = g.side === "w" ? GOTE : SENTE;
  scanning = false;
  record = g.moves.length ? { side: g.linked ? null : g.side, winner: g.winner, date: g.date, made: !!g.evals } : null;
  $("make-side").hidden = true;
  $("make-note").textContent = "";
  evals = g.evals || Array(g.moves.length + 1).fill(null);
  move(open(g.sfen, g.moves, at ?? 0), true);
}

async function tap(i) {
  const to = sqName(i);
  if (picked) {
    const from = picked.length === 1 ? `${picked}*` : picked;
    const options = legalMoves(pos).filter((m) => m.startsWith(from) && m.slice(2, 4) === to);
    const m = options.length > 1 ? await askPromotion(options) : options[0];
    if (m) return move(play(line, [m]));
    if (options.length) return;
  }
  picked = pos.board[i]?.side === pos.turn && picked !== to ? to : null;
  render();
}

function askPromotion(options) {
  const box = $("promote"), before = line;
  return new Promise((resolve) => {
    const choose = (m) => { box.hidden = true; resolve(before === line ? m : null); };
    box.replaceChildren(
      el("button", { className: "primary", textContent: "成る", onclick: () => choose(options.find((m) => m.endsWith("+"))) }),
      el("button", { textContent: "成らない", onclick: () => choose(options.find((m) => !m.endsWith("+"))) }),
      el("button", { textContent: "取消", onclick: () => { choose(null); picked = null; render(); } }));
    box.hidden = false;
    box.firstChild.focus();
  });
}

// --- 表示 ---
const piece = (p) => el("span", { className: `piece${p.kind[0] === "+" ? " prom" : ""}${p.side === side ? "" : " enemy"}`,
  textContent: p.kind === "K" && p.side === GOTE ? "王" : KANJI[p.kind] });
const pick = (k) => { picked = picked === k ? null : k; render(); };

function hand(owner, place) {
  const row = el("div", { className: `hand ${place}` }, el("span", { className: "who", textContent: owner === SENTE ? "▲先手" : "△後手" }));
  const kinds = HAND_ORDER.filter((k) => pos.hands[owner][k]);
  if (!kinds.length) row.append("持駒なし");
  for (const k of kinds) {
    const n = pos.hands[owner][k], mine = owner === pos.turn;
    const b = el("button", { className: mine && picked === k ? "pick" : "", disabled: !mine, onclick: () => pick(k) }, piece({ kind: k, side: owner }));
    b.setAttribute("aria-label", `持駒 ${KANJI[k]} ${n}枚`);
    row.append(b);
    if (n > 1) row.append(el("span", { className: "n", textContent: n }));
  }
  return row;
}

function render() {
  const order = [...Array(81).keys()];
  if (side === GOTE) order.reverse();
  const from = picked?.length === 1 ? `${picked}*` : picked;
  const targets = new Set(picked ? legalMoves(pos).filter((m) => m.startsWith(from)).map((m) => sq(m.slice(2, 4))) : []);
  const last = line.at ? sq(line.moves[line.at - 1].slice(2, 4)) : null;
  const board = el("div", { id: "board" }, ...order.map((i) => {
    const p = pos.board[i], cls = ["sq", i === last && "last", picked === sqName(i) && "pick", targets.has(i) && "to", targets.has(i) && p && "full"];
    const b = el("button", { className: cls.filter(Boolean).join(" "), onclick: () => tap(i) }, ...(p ? [piece(p)] : []));
    b.dataset.sq = sqName(i);
    b.setAttribute("aria-label", `${9 - (i % 9)}${"一二三四五六七八九"[Math.floor(i / 9)]} ${p ? (p.side === SENTE ? "先手の" : "後手の") + KANJI[p.kind] : "空き"}`);
    return b;
  }));
  const files = [..."９８７６５４３２１"], ranks = [..."一二三四五六七八九"];
  if (side === GOTE) { files.reverse(); ranks.reverse(); }
  const labels = (c, xs) => { const d = el("div", { className: c }, ...xs.map((x) => el("span", { textContent: x }))); d.setAttribute("aria-hidden", "true"); return d; };
  $("table").replaceChildren(hand(1 - side, "top"), labels("files", files), el("div", { className: "mid" }, board, labels("ranks", ranks)), hand(side, "bottom"));

  $("where").replaceChildren(`${line.at}手目`, el("br"), lastMoveJa(line));
  $("first").disabled = $("prev").disabled = line.at === 0;
  $("next").disabled = $("last").disabled = line.at === line.moves.length;
  Object.assign($("seek"), { max: line.moves.length, value: line.at, disabled: !line.moves.length });
  const b = branchedAt(line);
  $("back").hidden = b === null || !line.main.length;
  renderMake();
  $("back").textContent = `本譜に戻る（${b}手目）`;
  renderInfo();
}

function renderGraph() {
  $("graph").hidden = !line.main.length;
  if ($("graph").hidden) return;
  const left = evals.filter((e) => !e).length;
  $("graph-title").textContent = `評価値グラフ（${side === SENTE ? "先手" : "後手"}から見た値）`;
  plyAt = draw($("plot"), { evals, first: parseSfen(line.sfen).turn, side, at: onMain() ? line.at : branchedAt(line), onMain: onMain() });
  $("scan").hidden = !left && !scanning;
  $("scan").textContent = scanning ? `止める（残り${left}局面）` : `全局面を調べてグラフを作る（約${Math.ceil(left * 0.55)}秒）`;
}

const count = (n) => n >= 1e8 ? `${(n / 1e8).toFixed(1)}億` : `${Math.round(n / 1e4).toLocaleString("ja-JP")}万`;

function renderInfo() {
  renderGraph();
  const known = info?.lines[0] || (onMain() && evals[line.at]) || null;     // 読み始める前は、グラフの値を出しておく
  const who = side === SENTE ? "先手" : "後手", top = known && view(known, side);
  $("meter").firstElementChild.style.width = `${top ? top.winrate * 100 : 50}%`;
  $("meter").lastElementChild.textContent = top ? `${who} ${top.text}　勝率 ${Math.round(top.winrate * 100)}%` : `${who} —`;
  $("meter").setAttribute("aria-label", $("meter").lastElementChild.textContent);
  const depth = info ? `深さ ${info.lines[0].depth}　${count(info.nodes)}局面　${Math.round(info.ms / 1000)}秒` : "";
  $("status").textContent = [depth, scanning ? "グラフを作っています…" : message || (running ? (info ? "" : "読んでいます…") : info ? "" : "解析を止めています。")].filter(Boolean).join("　");
  $("toggle").textContent = running ? "止める" : "解析する";
  $("toggle").disabled = scanning;
  $("note").textContent = `評価値と勝率は、手前の${who}から見た値です。${model ? `評価関数は${model}。` : ""}`;
  const at = [...$("cands").children].indexOf(document.activeElement);
  $("cands").replaceChildren(...[0, 1, 2].map((i) => {
    const l = info?.lines[i], v = l && view(l, side);
    return l ? el("button", { onclick: () => move(play(line, l.pv.slice(0, 1))) }, el("b", { textContent: l.pv_ja[0] }),
      el("span", { textContent: `${v.text}　${Math.round(v.winrate * 100)}%` })) : el("button", { textContent: "—", disabled: true });
  }));
  if (at >= 0) $("cands").children[at].focus({ preventScroll: true });
  const box = $("lines"), scrolls = [...box.querySelectorAll(".pv")].map((x) => x.scrollLeft);
  const focus = box.contains(document.activeElement) ? [...box.querySelectorAll("button")].indexOf(document.activeElement) : -1;
  box.replaceChildren(...(info?.lines || []).map((l) => {
    const v = view(l, side);
    return el("div", { className: "line" },
      el("div", { className: "value" }, v.text, el("small", { textContent: `${Math.round(v.winrate * 100)}%` })),
      el("div", { className: "pv" }, ...l.pv_ja.map((ja, i) => el("button", { textContent: ja, onclick: () => move(play(line, l.pv.slice(0, i + 1))) }))));
  }));
  box.querySelectorAll(".pv").forEach((x, i) => { x.scrollLeft = scrolls[i] || 0; });
  if (focus >= 0) box.querySelectorAll("button")[focus]?.focus({ preventScroll: true });
}

// --- 操作 ---
$("first").onclick = () => move(go(line, 0));
$("prev").onclick = () => move(go(line, line.at - 1));
$("next").onclick = () => move(go(line, line.at + 1));
$("last").onclick = () => move(go(line, line.moves.length));
$("seek").oninput = (e) => move(go(line, Number(e.target.value)));
$("scan").onclick = () => { scanning = !scanning; running = !scanning; analyze(); };
let dragging = false;
const seekTo = (e) => { const n = plyAt(e.clientX - $("plot").getBoundingClientRect().left); if (!onMain() || n !== line.at) move({ ...line, moves: line.main, at: n }); };
$("plot").onpointerdown = (e) => { dragging = true; $("plot").setPointerCapture(e.pointerId); seekTo(e); };
$("plot").onpointermove = (e) => { if (dragging) seekTo(e); };
$("plot").onpointerup = $("plot").onpointercancel = () => { dragging = false; };
window.addEventListener("resize", renderGraph);
$("back").onclick = () => move(toMain(line));
$("flip").onclick = () => { side = 1 - side; move(line); };
$("reset").onclick = () => load({ sfen: START, moves: [], side: "b" });
$("toggle").onclick = () => { running = !running; if (running) analyze(); else { const keep = info; disconnect(); info = keep; message = ""; renderInfo(); } };
document.addEventListener("keydown", (e) => {
  if ($("dialog").open || e.target.matches("input, textarea")) return;
  if (e.key === "ArrowLeft") move(go(line, line.at - 1));
  if (e.key === "ArrowRight") move(go(line, line.at + 1));
});

const api = async (path, options) => {
  const r = await fetch(`../api/${path}`, options), j = await r.json();
  if (!r.ok) throw new Error(j.error);
  return j;
};
const attempt = (f) => async () => { $("problem").textContent = ""; try { await f(); } catch (e) { $("problem").textContent = e instanceof TypeError ? "PCにつながりません。" : e.message; } };
$("open").onclick = attempt(async () => {
  $("dialog").showModal();
  const { games } = await api("games");
  $("games").replaceChildren(...games.map((g) => el("li", {}, el("button", { onclick: attempt(async () => { load(await api(`game?id=${g.id}`)); $("dialog").close(); }) },
    el("span", { textContent: g.date }), el("span", { textContent: `${g.side === "b" ? "先手" : "後手"}　${g.plies}手　${{ win: "勝ち", loss: "負け" }[g.result] || "引き分け"}` })))));
});
$("read").onclick = attempt(async () => {
  load(await api("parse", { method: "POST", body: $("text").value }));
  $("text").value = "";
  $("dialog").close();
});
$("close").onclick = () => $("dialog").close();

// --- 開いた棋譜から問題を作る。解析はPCで続くので、画面を閉じてもよい ---
let jobs = { jobs: [], busy: false, unpublished: 0 }, publishing = false, polling = 0;
function renderMake() {
  const usable = line.main.length >= 10 && line.sfen.split(" ").slice(0, 3).join(" ") === START.split(" ").slice(0, 3).join(" ");
  $("make-start").hidden = !usable || !!record?.made || !$("make-side").hidden;
  $("jobs").replaceChildren(...jobs.jobs.map((j) => el("li", { textContent: j.label }, el("small", { textContent: j.message }))));
  $("publish").hidden = !jobs.unpublished;
  $("publish").disabled = publishing || jobs.busy;
  $("publish").textContent = publishing ? "送っています…" : `公開サイトに載せる（${jobs.unpublished}問）`;
  $("make").hidden = $("make-start").hidden && $("make-side").hidden && !jobs.jobs.length && !jobs.unpublished && !$("make-note").textContent;
}
async function poll() {
  clearTimeout(polling);
  if (document.hidden) return;
  try { jobs = await api("make"); } catch { /* つながらないことは、盤の解析の側で知らせる */ }
  renderMake();
  if (jobs.busy) polling = setTimeout(poll, 3000);
}
document.addEventListener("visibilitychange", poll);
const say = (text) => { $("make-note").textContent = text; renderMake(); };
async function make(mine) {
  $("make-side").hidden = true;
  say("");
  try {
    jobs = await api("make", { method: "POST", body: JSON.stringify({ sfen: line.sfen, moves: line.main, side: mine, winner: record?.winner, date: record?.date }) });
    record = { ...record, side: mine, made: true };
    save();
    if (running || scanning) { running = scanning = false; disconnect(); message = ""; renderInfo(); }     // 盤の解析が動いていると、問題作りが進まない
    say("PCで作り始めました。画面を閉じても続きます。盤で解析している間は、止まって待ちます。");
  } catch (e) { say(e instanceof TypeError ? "PCにつながりません。" : e.message); }
  poll();
}
$("make-start").onclick = () => {
  if (record?.side) return make(record.side);
  $("make-side").hidden = false;
  renderMake();
  $("make-b").focus();
};
$("make-b").onclick = () => make("b");
$("make-w").onclick = () => make("w");
$("publish").onclick = async () => {
  publishing = true;
  say("");
  try { const { count } = await api("publish", { method: "POST", body: "{}" }); publishing = false; say(`${count}問を送りました。1〜2分で「実戦から次の一手」に出ます。`); }
  catch (e) { publishing = false; say(e instanceof TypeError ? "PCにつながりません。" : e.message); }
  poll();
};

// --- 始まり。リンクで渡された局面、なければ前回の続き ---
const q = new URLSearchParams(location.search);
try {
  if (q.get("sfen")) {
    const g = { linked: true, sfen: q.get("sfen"), moves: (q.get("moves") || "").split(" ").filter(Boolean), side: parseSfen(q.get("sfen")).turn === SENTE ? "b" : "w" };
    history.replaceState(null, "", location.pathname);
    load(g);
  } else {
    const s = JSON.parse(localStorage.getItem(KEY));
    if (s) { side = s.side; line = s.line; evals = s.evals || Array(line.main.length + 1).fill(null); record = s.record || null; if (JSON.stringify(line.moves) === JSON.stringify(line.main)) line.moves = line.main; }
    move(line, true);
  }
} catch (e) {
  console.error(e);
  load({ sfen: START, moves: [], side: "b" });
}
$("link").href = `https://takiya21.github.io/shogi-trainer/#study=${encodeURIComponent(location.origin)}`;
poll();
api("games").then((g) => { model = g.model || ""; renderInfo(); }, () => {});
