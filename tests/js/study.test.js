import assert from "node:assert/strict";
import test from "node:test";
import { START, branchedAt, go, lastMoveJa, open, play, position, toMain, view } from "../../study/line.js";
import { drops, height, segments } from "../../study/graph.js";
import { remember, studyBase, studyUrl } from "../../site/study-link.js";

test("本譜から枝分かれして、本譜に戻れる", () => {
  let l = go(open(START, ["7g7f", "3c3d", "2g2f"]), 1);
  assert.equal(branchedAt(play(l, ["3c3d"])), null);            // 本譜と同じ手なら本譜のまま
  assert.equal(play(l, ["3c3d"]).moves.length, 3);
  l = play(l, ["8c8d", "2g2f"]);
  assert.deepEqual([l.at, l.moves, branchedAt(l)], [3, ["7g7f", "8c8d", "2g2f"], 1]);
  assert.equal(go(l, 1).moves.length, 3);                       // 戻っても枝は残る
  assert.deepEqual([toMain(l).at, branchedAt(toMain(l))], [1, null]);
  assert.equal(position(l).turn, 1);
});

test("指し手の表記", () => {
  const l = open(START, ["7g7f", "3c3d", "8h2b+", "3a2b", "B*5e"], 5);
  assert.deepEqual([0, 1, 2, 3, 4, 5].map((n) => lastMoveJa(go(l, n))), ["開始局面", "▲７六歩", "△３四歩", "▲２二角成", "△同銀", "▲５五角打"]);
});

test("評価値は手前の側から見た値になる", () => {
  const cp = { score: { kind: "cp", value: 300 }, winrate: 0.62 }, mate = { score: { kind: "mate", ply: 5, winning: false }, winrate: 0 };
  assert.deepEqual(view(cp, 0), { text: "+300", winrate: 0.62 });
  assert.equal(view(cp, 1).text, "-300");
  assert.equal(view(cp, 1).winrate.toFixed(2), "0.38");
  assert.deepEqual([view(mate, 0), view(mate, 1)], [{ text: "負け 5手詰", winrate: 0 }, { text: "勝ち 5手詰", winrate: 1 }]);
});

test("研究サイトのアドレスは、自分のPCのものだけを覚える", () => {
  assert.equal(studyBase("https://pc.tail12.ts.net/x"), "https://pc.tail12.ts.net");
  assert.equal(studyBase("http://localhost:18480"), "http://localhost:18480");
  for (const bad of ["https://evil.example", "https://ts.net.evil.example", "javascript:alert(1)", "http://pc.tail12.ts.net", null]) assert.equal(studyBase(bad), null);
  const data = {}, storage = { getItem: (k) => data[k] ?? null, setItem: (k, v) => { data[k] = v; } };
  assert.equal(remember({ hash: "" }, storage), null);
  assert.equal(remember({ hash: "#study=https%3A%2F%2Fpc.tail12.ts.net" }, storage), "https://pc.tail12.ts.net");
  assert.equal(remember({ hash: "#study=https://evil.example" }, storage), "https://pc.tail12.ts.net");
  assert.equal(new URL(studyUrl("https://a.ts.net", "x b - 1", ["7g7f", "8h2b+"])).searchParams.get("moves"), "7g7f 8h2b+");
});

test("評価値グラフ: 手前の側から見た高さと、大きく損ねた手", () => {
  const cp = (value, winrate) => ({ score: { kind: "cp", value }, winrate }), mate = { score: { kind: "mate", ply: 3, winning: false }, winrate: 0 };
  assert.deepEqual([height(cp(500), 0), height(cp(500), 1), height(cp(-9000), 0), height(mate, 0), height(mate, 1)], [500, -500, -3000, -3000, 3000]);
  const evals = [cp(0, 0.5), cp(-400, 0.34), cp(0, 0.5), cp(-60, 0.48), null, cp(0, 0.5)];     // 1手目は先手の、2手目は後手の悪手
  assert.deepEqual([drops(evals, 0, 0), drops(evals, 0, 1), drops(evals, 1, 1)], [[1], [2], []]);
  assert.deepEqual(segments(evals), [[0, 1, 2, 3], [5]]);
});
