// 棋譜全体の評価値グラフ。evals[n] は n 手指した後の、先手から見た値(まだ調べていなければ null)。
import { SENTE } from "../site/shogi.js";

export const LIMIT = 3000, DROP = 0.15;   // 縦の端。これより大きい値と詰みは端に描く / 悪手の印を付ける勝率の低下

/** グラフの高さに使う値。side(手前の側)から見て、-LIMIT〜LIMIT に収める。 */
export function height({ score }, side) {
  const s = side === SENTE ? 1 : -1;
  if (score.kind === "mate") return score.winning ? s * LIMIT : -s * LIMIT;
  return s * Math.max(-LIMIT, Math.min(LIMIT, score.value)) || 0;
}

/** 手前の側が、勝率を DROP 以上下げた手の手数。first は開始局面の手番。 */
export function drops(evals, first, side) {
  const out = [];
  for (let n = 1; n < evals.length; n++) {
    const a = evals[n - 1], b = evals[n], mover = (first + n - 1) % 2;
    if (!a || !b || mover !== side) continue;
    const fall = (a.winrate - b.winrate) * (side === SENTE ? 1 : -1);
    if (fall >= DROP - 1e-9) out.push(n);
  }
  return out;
}

/** 調べ終わった所だけを線にする。途切れた所は別の線に分ける。 */
export function segments(evals) {
  const out = [];
  evals.forEach((e, n) => { if (e) { if (!evals[n - 1]) out.push([]); out.at(-1).push(n); } });
  return out;
}

const NS = "http://www.w3.org/2000/svg";
const svg = (tag, attrs, text) => {
  const e = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  if (text) e.textContent = text;
  return e;
};

const H = 132, TOP = 8, BOTTOM = 18, LEFT = 40, RIGHT = 8;

/** グラフを描き、横の位置から手数を求める関数を返す。 */
export function draw(box, { evals, first, side, at, onMain }) {
  const W = box.clientWidth, last = Math.max(1, evals.length - 1);
  const x = (n) => LEFT + (W - LEFT - RIGHT) * n / last, y = (v) => TOP + (H - TOP - BOTTOM) * (LIMIT - v) / (2 * LIMIT);
  const at0 = (n) => `${x(n).toFixed(1)},${y(height(evals[n], side)).toFixed(1)}`;
  const root = svg("svg", { width: W, height: H, viewBox: `0 0 ${W} ${H}`, "aria-hidden": "true" });
  for (const v of [LIMIT, 1000, 0, -1000, -LIMIT]) {
    root.append(svg("line", { class: v ? "grid" : "zero", x1: LEFT, x2: W - RIGHT, y1: y(v), y2: y(v) }),
      svg("text", { x: LEFT - 5, y: y(v) + 4, "text-anchor": "end" }, v > 0 ? `+${v}` : `${v}`));
  }
  const step = [10, 20, 30, 50, 100].find((s) => last / s <= 6) || 200;
  for (let n = 0; n <= last; n += step) root.append(svg("text", { x: x(n), y: H - 3, "text-anchor": "middle" }, n || "0手"));
  for (const seg of segments(evals)) {
    const pts = seg.map(at0).join(" ");
    root.append(svg("polygon", { class: "area", points: `${x(seg[0])},${y(0)} ${pts} ${x(seg.at(-1))},${y(0)}` }), svg("polyline", { class: "curve", points: pts }));
  }
  for (const n of drops(evals, first, side)) {
    const cx = x(n), cy = y(height(evals[n], side));
    root.append(svg("path", { class: "drop", d: `M${cx} ${cy - 5}L${cx + 5} ${cy}L${cx} ${cy + 5}L${cx - 5} ${cy}Z` }));
  }
  if (at <= last) {
    root.append(svg("line", { class: onMain ? "now" : "now off", x1: x(at), x2: x(at), y1: TOP, y2: H - BOTTOM }));
    if (evals[at]) root.append(svg("circle", { class: "dot", cx: x(at), cy: y(height(evals[at], side)), r: 4.5 }));
  }
  box.replaceChildren(root);
  return (px) => Math.max(0, Math.min(evals.length - 1, Math.round((px - LEFT) / (W - LEFT - RIGHT) * last)));
}
