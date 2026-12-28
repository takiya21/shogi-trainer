import { GOTE, HAND_ORDER, KANJI, SENTE, applyMove, legalMoves, parseSfen, sq, sqName } from "./shogi.js";
import { MAX_DROP, isAnswer, judgeMate, judgeNextMove } from "./judge.js";
import { pickRandom } from "./order.js";
import { isDue, open } from "./review.js";
import { remember, studyUrl } from "./study-link.js";

const $ = (id) => document.getElementById(id);
const el = (tag, props = {}, ...kids) => {
  const e = Object.assign(document.createElement(tag), props);
  e.append(...kids);
  return e;
};
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

const store = open((() => { try { return window.localStorage; } catch { return { getItem: () => null, setItem() { throw 0; } }; } })());
const TABS = {
  all: ["すべて", () => true],
  next: ["次の一手", (p) => p.type === "next_move"],
  mate: ["詰み", (p) => p.type === "mate"],
  review: ["復習", (p) => isDue(store.get(p.id), Date.now())],
};

const study = remember(location, { getItem: (k) => localStorage.getItem(k), setItem: (k, v) => localStorage.setItem(k, v) });
if (location.hash.startsWith("#study=")) history.replaceState(null, "", location.pathname);

let problems = [], tab = "all", problem = null, shown = [];
let pos, side, picked, last, step, free, phase; // phase: ask(解答中) / wait(玉方の応手) / done(解説)
const RANDOM_KEY = "shogi-trainer-random", seen = new Set();   // seen: ランダム出題で、もう出した問題
let random = (() => { try { return localStorage.getItem(RANDOM_KEY) === "1"; } catch { return false; } })();
let line, at, verdict, saved = true, justNow = false;  // justNow: 今答えたばかり(駒を裏返す)

const title = (p) => p.type === "next_move" ? `次の一手（${p.ply}手目）`
  : p.class === "tsume" ? `詰将棋 ${p.mate_ply}手詰` : `実戦の詰み ${p.mate_ply}手（${p.ply}手目）`;

function start(p) {
  problem = p;
  seen.add(p.id);
  pos = parseSfen(p.sfen);
  side = pos.turn;
  picked = last = line = verdict = null;
  step = 0;
  free = false;   // 用意した手順から外れたか
  phase = "ask";
  render();
}

function setTab(name) {
  tab = name;
  shown = problems.filter(TABS[tab][1]);
  seen.clear();
  if (shown.length) start(random ? pickRandom(shown, null, seen) : shown[0]);
  else { problem = null; render(); }
}

const nextProblem = () => random ? pickRandom(shown, problem, seen) : shown[shown.indexOf(problem) + 1];

function toggleRandom() {
  random = !random;
  try { localStorage.setItem(RANDOM_KEY, random ? "1" : "0"); } catch { /* 保存できなくても、今回は使える */ }
  // 解いている途中なら、すぐランダムな問題に切り替える。解説中は「次の問題」から
  const p = random && phase === "ask" ? nextProblem() : null;
  if (p) start(p);
  else render();
}

// --- 解答 ---
const moveFrom = (from) => (from.length === 1 ? `${from}*` : from);

function pick(from) {
  picked = picked === from ? null : from;
  render();
}

async function tap(i) {
  const to = sqName(i);
  if (picked) {
    const options = legalMoves(pos).filter((m) => m.startsWith(moveFrom(picked)) && m.slice(2, 4) === to);
    if (options.length) return answer(options.length > 1 ? await askPromotion(options) : options[0]);
  }
  if (pos.board[i]?.side === side) return pick(to);
  picked = null;
  render();
}

function askPromotion(options) {
  const box = $("promote"), current = problem;
  return new Promise((resolve) => {
    const choose = (m) => { box.hidden = true; box.replaceChildren(); resolve(current === problem ? m : null); };
    const plus = options.find((m) => m.endsWith("+")), stay = options.find((m) => !m.endsWith("+"));
    box.replaceChildren(
      el("button", { className: "primary", textContent: "成る", onclick: () => choose(plus) }),
      el("button", { textContent: "成らない", onclick: () => choose(stay) }),
      el("button", { textContent: "取消", onclick: () => choose(null) }));
    box.hidden = false;
    box.firstChild.focus();
  });
}

function play(move) {
  pos = applyMove(pos, move);
  last = sq(move.slice(2, 4));
  picked = null;
}

async function answer(move) {
  if (!move || phase !== "ask") return render();
  if (problem.type === "next_move") {
    const j = judgeNextMove(problem, move);
    play(move);
    return finish(j);
  }
  const before = pos, began = performance.now();
  play(move);
  phase = "wait";
  const mine = pos;     // 待っている間に別の問題へ移ったら、続きをしない
  render();
  await wait(30);     // 指した手を先に見せてから読む
  if (pos !== mine) return;
  const j = judgeMate(problem, before, step, move, free);
  if (j.done) return finish(j);
  await wait(500 - (performance.now() - began));
  if (pos !== mine) return;
  play(j.reply);
  free = j.free;
  step += 2;
  phase = "ask";
  render();
}

function finish(j) {
  verdict = j;
  saved = store.record(problem.id, j.ok);
  phase = "done";
  line = null;
  justNow = true;
  // 次の一手は、指した手(不正解なら最善手)の局面から続きを並べられるようにしておく
  if (problem.type === "next_move") show(lines()[j.ok ? j.rank - 1 : 0], 1);
  else render();
}

// --- 解説 ---
function lines() {
  if (problem.type === "mate") {
    const g = problem.played, list = [{ name: "詰み手順", moves: problem.answer, ja: problem.answer_ja }];
    if (g && g.move !== problem.answer[0]) list.push({ name: `実戦 ${g.pv_ja[0]}`, note: evalText(g), moves: g.pv, ja: g.pv_ja });
    return list;
  }
  const list = problem.candidates.map((c, i) => ({
    name: `${i + 1}位 ${c.pv_ja[0]}`, note: evalText(c), moves: c.pv, ja: c.pv_ja, move: c.move }));
  const g = problem.played, same = list.find((l) => l.move === g.move);
  if (same) same.name += "（実戦の手）";
  else list.push({ name: `実戦の手 ${g.pv_ja[0]}`, note: evalText(g), moves: g.pv, ja: g.pv_ja });
  const real = problem.game;
  if (real?.moves.length) list.push({ name: "実際の棋譜", note: "対局の続き", moves: real.moves, ja: real.ja });
  return list;
}

const evalValue = ({ score }) => score.kind === "mate" ? (score.winning ? "勝ち（詰みあり）" : "負け（詰まされる）")
  : `${score.value > 0 ? "+" : ""}${score.value}`;
const percent = (w) => w === 0 || w === 1 ? `${w * 100}%` : `約${Math.round(w * 100)}%`;
const evalText = (e) => e.score.kind === "mate" ? evalValue(e) : `${evalValue(e)}・勝率 ${percent(e.winrate)}`;

const cell = (tag, text, scope) => { const c = el(tag, { textContent: text }); if (scope) c.scope = scope; return c; };

// 次の一手の、上位の候補と実戦の手の評価値
function ranking() {
  const g = problem.played, best = problem.candidates[0];
  const rows = problem.candidates.map((c, i) => [`${i + 1}位 ${isAnswer(problem, c) ? "○" : "×"}${c.move === g.move ? "（実戦）" : ""}`, c]);
  if (!problem.candidates.some((c) => c.move === g.move)) rows.push(["実戦 ×", g]);
  const table = el("table", {}, el("caption", { textContent: `評価値（○が正解）` }),
    el("thead", {}, el("tr", {}, el("td"), ...["指し手", "評価値", "勝率"].map((t) => cell("th", t, "col")))),
    el("tbody", {}, ...rows.map(([name, e]) => el("tr", {}, cell("th", name, "row"), cell("td", e.pv_ja[0]), cell("td", evalValue(e)), cell("td", percent(e.winrate))))));
  const wins = (e) => e.score.kind === "mate" && e.score.winning, drop = Math.round((best.winrate - g.winrate) * 100);
  const note = g.move === best.move ? "実戦でも最善手を指しています。"
    : (wins(best) && !wins(g) ? "実戦では詰みを逃しました。" : "")
    + (drop > 0 ? `実戦の手は、最善手より勝率が約${drop}ポイント低い手です。` : "実戦の手でも、勝率はほとんど変わりません。");
  return [table, el("p", { textContent: `${note}上位${problem.candidates.length}手のうち、最善手との勝率の差が${MAX_DROP * 100}ポイント未満の手を正解にしています。` })];
}

// 詰みの問題での、詰みの初手と実戦の手の比較。評価値はどれも、問題を解く側から見た値
function comparison() {
  if (problem.type === "next_move") return ranking();
  const g = problem.played, best = { ja: problem.answer_ja[0], value: `${problem.mate_ply}手で詰み`, winrate: 1 };
  const depth = (e) => e.depth ? `${e.depth}手` : "記録なし";
  const rows = [["指し手", best.ja, g?.pv_ja[0]], ["指した後の評価値", best.value, g && evalValue(g)],
    ["勝率", percent(best.winrate), g && percent(g.winrate)], ["読みの深さ", "詰みまで", g && depth(g)]];
  const table = el("table", {}, el("caption", { textContent: "最善手と実戦の手" }),
    el("thead", {}, el("tr", {}, el("td"), cell("th", "最善手", "col"), cell("th", !problem.attacker_is_me ? "相手の手" : "あなたの手", "col"))),
    el("tbody", {}, ...rows.map(([name, a, b]) => el("tr", {}, cell("th", name, "row"), cell("td", a), cell("td", b || "—")))));
  const drop = g ? Math.round((best.winrate - g.winrate) * 100) : 0;
  const note = `指す前の局面の評価値は ${evalText(problem.before)}。`
    + (!g ? "実戦はこの局面で終わりました。" : g.move === problem.answer[0] ? "実戦でも最善手を指しています。"
      : drop > 0 ? `実戦の手で勝率が約${drop}ポイント下がりました。` : "実戦の手でも勝ちは変わりません。");
  return [table, el("p", { textContent: note })];
}

let infoOpen = false;
function analysisInfo() {
  const i = problem.info, mate = problem.type === "mate", sec = (ms) => `${ms / 1000}秒`;
  const nodes = (n) => n >= 1e8 ? `${(n / 1e8).toFixed(1)}億` : `${Math.round(n / 1e4).toLocaleString("ja-JP")}万`;
  const rows = [["エンジン", i.engine], ["評価関数", i.model],
    ["考えた時間", mate ? `1局面 ${sec(i.ms)}` : `${sec(i.ms)}（候補${i.multipv}手を比較）${i.played_ms && i.played_ms !== i.ms ? `、実戦の手は${sec(i.played_ms)}` : ""}`],
    ["読みの深さ", mate ? problem.before.depth && `${problem.before.depth}手` : problem.candidates[0].depth && `${problem.candidates[0].depth}手`],
    ["読んだ局面の数", i.nodes && nodes(i.nodes)],
    ["最善手が決まった深さ", i.settled_depth && `${i.settled_depth}手`],
    ["詰みの確認", mate && "専用の詰み探索で最短手順と別解を確認"]];
  return el("details", { className: "info", open: infoOpen, ontoggle: (e) => { infoOpen = e.target.open; } }, el("summary", { textContent: "解析の情報" }),
    el("dl", {}, ...rows.filter((r) => r[1]).flatMap(([k, v]) => [el("dt", { textContent: k }), el("dd", { textContent: v })])),
    el("p", { textContent: "評価値は解く側から見た値で、プラスなら有利です。勝率は評価値から計算した目安です。" }));
}

function show(l, n) {
  line = l;
  at = Math.max(0, Math.min(n, l.ja.length));
  pos = parseSfen(problem.sfen);
  last = picked = null;
  for (const m of l.moves.slice(0, at)) play(m);
  render();
}

// --- 表示 ---
function piece(p) {
  const kind = p.kind === "K" && p.side === GOTE ? "王" : KANJI[p.kind];
  return el("span", { className: `piece${p.kind[0] === "+" ? " prom" : ""}${p.side === side ? "" : " enemy"}`, textContent: kind });
}

function hand(owner, place) {
  const row = el("div", { className: `hand ${place}` }, el("span", { className: "who", textContent: owner === side ? "あなた" : "相手" }));
  const kinds = HAND_ORDER.filter((k) => pos.hands[owner][k]);
  if (!kinds.length) row.append("持駒なし");
  for (const k of kinds) {
    const n = pos.hands[owner][k];
    const b = el("button", { className: picked === k ? "pick" : "", disabled: phase !== "ask" || owner !== side, onclick: () => pick(k) },
      piece({ kind: k, side: owner }));
    b.setAttribute("aria-label", `持駒 ${KANJI[k]} ${n}枚`);
    row.append(b);
    if (n > 1) row.append(el("span", { className: "n", textContent: n }));
  }
  return row;
}

function renderTable() {
  if (!problem) return $("table").replaceChildren();
  // 解く側が手前になるように、後手番の問題では盤を回す
  const order = [...Array(81).keys()];
  if (side === GOTE) order.reverse();
  const targets = new Set(picked ? legalMoves(pos).filter((m) => m.startsWith(moveFrom(picked))).map((m) => sq(m.slice(2, 4))) : []);
  const board = el("div", { id: "board" });
  for (const i of order) {
    const p = pos.board[i];
    const cls = ["sq", i === last && "last", picked === sqName(i) && "pick", targets.has(i) && "to", targets.has(i) && p && "full"];
    const b = el("button", { className: cls.filter(Boolean).join(" "), disabled: phase !== "ask", onclick: () => tap(i) }, ...(p ? [piece(p)] : []));
    b.dataset.sq = sqName(i);
    b.setAttribute("aria-label", `${9 - (i % 9)}${"一二三四五六七八九"[Math.floor(i / 9)]} ${p ? (p.side === side ? "自分の" : "相手の") + KANJI[p.kind] : "空き"}${targets.has(i) ? " 移動できる" : ""}`);
    board.append(b);
  }
  const files = [..."９８７６５４３２１"], ranks = [..."一二三四五六七八九"];
  if (side === GOTE) { files.reverse(); ranks.reverse(); }
  const labels = (cls, xs) => { const d = el("div", { className: cls }, ...xs.map((x) => el("span", { textContent: x }))); d.setAttribute("aria-hidden", "true"); return d; };
  $("table").replaceChildren(hand(1 - side, "top"), labels("files", files),
    el("div", { className: "mid" }, board, labels("ranks", ranks)), hand(side, "bottom"));
}

const verdictText = () => verdict.ok ? "正解" : verdict.gaveUp ? "答え" : "不正解";

function renderPrompt() {
  const who = side === SENTE ? "先手" : "後手";
  if (problem && phase === "done") {
    const mood = verdict.ok ? "good" : "bad", face = (textContent) => el("i", { className: "koma", textContent });
    const flip = el("span", { className: `flip ${mood}${justNow ? " now" : ""}` }, el("span", {}, face("歩"), face("と")));
    flip.setAttribute("aria-hidden", "true");
    justNow = false;
    return $("prompt").replaceChildren(flip, el("strong", { className: mood, textContent: verdictText() }), title(problem));
  }
  $("prompt").textContent = !problem ? (tab === "review" ? "今日復習する問題はありません。" : "問題がありません。")
    : phase === "wait" ? "相手が応じます…"
    : problem.type === "next_move" ? `${who}番です。次の一手を指してください。`
    : step ? (free ? "用意した手順とは別の進行です。詰むまで続けてください。" : "続けて詰ませてください。") : `${who}番です。${problem.mate_ply}手で詰ませてください。`;
}

function renderResult() {
  const box = $("result");
  if (!problem || phase !== "done") return box.replaceChildren();
  const kids = [];
  let text = "";
  if (problem.type === "mate") {
    if (verdict.other) text = "用意した手順とは違いますが、詰みました。";
    else if (!verdict.ok && !verdict.gaveUp) text = "その手では詰みません。";
    if (problem.class === "real_mate") text += `実戦の局面なので、${problem.reasons.join("と")}があります。`;
  } else if (!verdict.gaveUp) {
    const best = problem.candidates[0];
    text = verdict.rank === 1 ? "最善手です。" : verdict.ok ? `${verdict.rank}番目の手です。最善手は ${best.pv_ja[0]} です。`
      : verdict.rank ? `${verdict.rank}番目の手ですが、最善手より勝率が約${Math.round((best.winrate - problem.candidates[verdict.rank - 1].winrate) * 100)}ポイント低い手です。` : `上位${problem.candidates.length}手には入っていません。`;
    if (verdict.sameAsGame) text += "実戦と同じ手です。";
  }
  if (!verdict.ok) text += "復習に入れました。";
  if (!saved) text += "このブラウザでは記録を保存できません。";
  if (text) kids.push(el("p", { textContent: text }));
  kids.push(...comparison(), analysisInfo());
  box.replaceChildren(...kids);
}

// 盤のすぐ下で、手順を選んで1手ずつ並べる
function renderLines() {
  const box = $("lines");
  if (!problem || phase !== "done") return box.replaceChildren();
  const kids = [];
  const group = el("div", { className: "lines" });
  for (const l of lines()) {
    const b = el("button", { onclick: () => show(l, 1) }, el("span", { textContent: l.name }), el("small", { textContent: l.note || "" }));
    b.setAttribute("aria-pressed", line?.name === l.name);
    group.append(b);
  }
  if (line) {
    kids.push(el("div", { className: "row step" },
      el("button", { textContent: "問題の局面", disabled: at === 0, onclick: () => show(line, 0) }),
      el("button", { textContent: "1手戻る", disabled: at === 0, onclick: () => show(line, at - 1) }),
      el("button", { className: "primary", textContent: "1手進む", disabled: at === line.ja.length, onclick: () => show(line, at + 1) })));
    const moves = el("div", { className: "moves" });
    line.ja.forEach((m, i) => {
      const b = el("button", { textContent: m, onclick: () => show(line, i + 1) });
      if (at === i + 1) b.setAttribute("aria-current", "step");
      moves.append(b);
    });
    kids.push(moves);
  } else kids.push(el("p", { textContent: "手順を選ぶと、盤面で並べられます。" }));
  kids.push(group);
  if (study) kids.push(el("p", {}, el("a", { textContent: "この局面を研究サイトで調べる", target: "_blank", rel: "noopener",
    href: studyUrl(study, problem.sfen, line ? line.moves.slice(0, at) : []) })));
  box.replaceChildren(...kids);
}

function renderActions() {
  const box = $("actions");
  box.className = "row";
  if (!problem) return box.replaceChildren();
  const mix = el("button", { className: "toggle", textContent: "ランダム出題", disabled: phase === "wait", onclick: toggleRandom });
  mix.setAttribute("aria-pressed", random);
  if (phase !== "done") return box.replaceChildren(el("button", { textContent: "答えを見る", disabled: phase !== "ask", onclick: () => finish({ ok: false, gaveUp: true }) }), mix);
  const hasNext = random ? shown.length > 1 : shown.indexOf(problem) < shown.length - 1;
  box.replaceChildren(
    ...(hasNext ? [el("button", { className: "primary", textContent: "次の問題", onclick: () => { start(nextProblem()); $("prompt").scrollIntoView({ block: "nearest" }); } })] : []),
    el("button", { textContent: "もう一度解く", onclick: () => start(problem) }), mix);
}

function status(p) {
  const r = store.get(p.id);
  if (!r) return "未解答";
  if (isDue(r, Date.now())) return "復習する";
  if (r.box !== null) return `次の復習 ${new Date(r.due).toLocaleDateString("ja-JP", { month: "numeric", day: "numeric" })}`;
  return "正解済み";
}

function render() {
  // 描き直しでキーボードの位置を失わないように、同じ場所の同じボタンへ戻す
  const active = document.activeElement, area = active?.closest("[id]:not(button)")?.id;
  const key = (b) => b.dataset.sq || b.getAttribute("aria-label") || b.textContent.replace(/ \d+$/, "");
  const focus = active?.tagName === "BUTTON" && area ? key(active) : null;
  if (phase !== "ask") $("promote").hidden = true;
  $("tabs").replaceChildren(...Object.entries(TABS).map(([k, [name, test]]) => {
    const b = el("button", { textContent: `${name} ${problems.filter(test).length}`, onclick: () => setTab(k) });
    b.setAttribute("aria-pressed", k === tab);
    return b;
  }));
  $("list").replaceChildren(...shown.map((p) => {
    const b = el("button", { onclick: () => start(p) }, 
      el("span", { className: `koma${store.get(p.id)?.box !== undefined && !isDue(store.get(p.id), Date.now()) ? " solved" : ""}`, textContent: p.type === "mate" ? "詰" : "次" }),
      el("span", { textContent: p.type === "mate" ? `${p.mate_ply}手詰め` : `${p.ply}手目` }),
      el("small", { className: isDue(store.get(p.id), Date.now()) ? "due" : "", textContent: status(p) }));
    b.setAttribute("aria-label", `${title(p)} ${status(p)}`);
    b.setAttribute("aria-current", p === problem);
    return el("li", {}, b);
  }));
  renderPrompt();
  renderTable();
  renderLines();
  renderResult();
  renderActions();
  if (focus) [...$(area).querySelectorAll("button")].find((b) => key(b) === focus)?.focus({ preventScroll: true });
}

try {
  const res = await fetch("problems.json", { cache: "no-cache" });
  if (!res.ok) throw new Error(res.status);
  problems = (await res.json()).problems;
  setTab("all");
} catch (e) {
  console.error(e);
  $("prompt").textContent = "問題を読み込めませんでした。ページを再読み込みしてください。";
}
