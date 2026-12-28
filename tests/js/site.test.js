import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { judgeMate, judgeNextMove } from "../../site/judge.js";
import { isMated } from "../../site/mate.js";
import { pickRandom } from "../../site/order.js";
import { isDue, open, update } from "../../site/review.js";
import { applyMove, isCheckmate, legalMoves, parseSfen } from "../../site/shogi.js";

const { problems } = JSON.parse(readFileSync(new URL("../../site/problems.json", import.meta.url)));
const DAY = 86400000;

test("公開中の全問題: 正解の手順も実戦の手順も合法手だけでできている", () => {
  assert.ok(problems.length);
  for (const p of problems) {
    const lines = p.type === "mate" ? [p.answer, ...(p.played ? [p.played.pv] : [])] : [...p.candidates.map((c) => c.pv), p.played.pv, ...(p.game ? [p.game.moves] : [])];
    for (const line of lines) {
      let pos = parseSfen(p.sfen);
      for (const m of line.slice(0, 30)) {
        if (!/^(\d[a-i]\d[a-i]\+?|[A-Z]\*\d[a-i])$/.test(m)) break; // resign など
        assert.ok(legalMoves(pos).includes(m), `${p.id} ${m}`);
        pos = applyMove(pos, m);
      }
      if (line === p.answer && line.length === 1) assert.ok(isCheckmate(pos));
    }
  }
});

test("次の一手の正誤", () => {
  const p = { answer: "5d5e", candidates: [{ move: "5d5e", winrate: 0.6 }, { move: "1d1e", winrate: 0.451 }, { move: "9d9e", winrate: 0.45 }], played: { move: "4b5b" } };
  assert.deepEqual(judgeNextMove(p, "5d5e"), { ok: true, rank: 1, sameAsGame: false });
  assert.deepEqual(judgeNextMove(p, "1d1e"), { ok: true, rank: 2, sameAsGame: false });
  assert.deepEqual(judgeNextMove(p, "9d9e"), { ok: false, rank: 3, sameAsGame: false });  // 勝率がちょうど15ポイント低い
  assert.deepEqual(judgeNextMove(p, "4b5b"), { ok: false, rank: 0, sameAsGame: true });
});

test("3手詰: 途中・最終手の別の詰まし方・間違い", () => {
  const p = { answer: ["S*2b", "1a1b", "N*2d"], other_solutions: [], minor_duals: [] };
  const pos = parseSfen("4r1B1k/9/4r2b1/9/9/9/9/9/9 b SN4g3s3n4l18p 1");
  assert.deepEqual(judgeMate(p, pos, 0, "S*2b"), { ok: true, done: false, reply: "1a1b", free: false });
  assert.equal(judgeMate(p, pos, 0, "S*1b").ok, false);
  const last = applyMove(applyMove(pos, "S*2b"), "1a1b");
  assert.deepEqual(judgeMate(p, last, 2, "N*2d"), { ok: true, done: true, other: false });
});

test("公開中の全問題: 別の詰まし方は、実際に詰むまで正解で終わらない", () => {
  let lines = 0;
  for (const p of problems.filter((x) => x.type === "mate")) {
    for (const s of [...p.other_solutions, ...p.minor_duals]) {
      let pos = parseSfen(p.sfen);
      for (const m of p.answer.slice(0, s.ply - 1)) pos = applyMove(pos, m);
      const j = judgeMate(p, pos, s.ply - 1, s.move), next = applyMove(pos, s.move);
      assert.equal(j.ok, true, `${p.id} ${s.move}`);
      assert.equal(j.done, isMated(next), `${p.id} ${s.move}`);
      if (!j.done) { lines++; assert.ok(legalMoves(next).includes(j.reply)); }
    }
  }
  assert.ok(lines);
});

test("別の手順に入った後: 王手でない手と、詰みを逃す手は不正解", () => {
  // 頭金の形。▲５三歩がなければ△同玉と取れるので詰まない
  const mate = parseSfen("4k4/9/4P4/9/9/9/9/9/9 b 2G 1"), escape = parseSfen("4k4/9/9/9/9/9/9/9/9 b 2G 1"), p = {};
  assert.deepEqual(judgeMate(p, mate, 2, "G*5b", true), { ok: true, done: true, other: true });
  assert.equal(judgeMate(p, mate, 2, "G*9i", true).ok, false);
  assert.equal(judgeMate(p, escape, 2, "G*5b", true).ok, false);
});

test("復習: 間違えると即日、正解で1→3→7日、その後は卒業", () => {
  let t = 1000, r = update(undefined, true, t);
  assert.equal(isDue(r, t), false);                 // 初回正解は復習に入らない
  r = update(r, false, t);
  assert.ok(isDue(r, t));
  for (const days of [1, 3, 7]) {
    r = update(r, true, t);
    assert.equal(r.due, t + days * DAY);
    assert.equal(isDue(r, t), false);
    assert.equal(update(r, true, t).due, r.due);    // 予定日前の正解では進まない
    t = r.due;
  }
  r = update(r, true, t);
  assert.equal(r.box, null);
  assert.ok(isDue(update(r, false, t), t));         // 卒業後も間違えれば戻る
});

test("記録が壊れていても、保存できなくても動く", () => {
  const s = open({ getItem: () => "{こわれた", setItem() { throw new Error(); } });
  assert.equal(s.record("a", false, 1), false);
  assert.ok(isDue(s.get("a"), 1));
});

test("ランダム出題: ひと回りするまで同じ問題を出さず、続けて同じ問題も出さない", () => {
  const list = [..."abcdef"].map((id) => ({ id })), seen = new Set();
  let p = null;
  const next = () => { const q = pickRandom(list, p, seen); assert.notEqual(q, p); seen.add(q.id); return (p = q); };
  for (let lap = 0; lap < 50; lap++) {
    if (lap) seen.clear();
    assert.equal(new Set(list.map(() => next().id)).size, list.length);
  }
  assert.ok(next());                                     // 全部出したら、また始める
  assert.equal(pickRandom([list[0]], list[0], new Set()), null);
});
