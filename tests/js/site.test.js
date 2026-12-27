import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { judgeMate, judgeNextMove } from "../../site/judge.js";
import { isDue, open, update } from "../../site/review.js";
import { applyMove, isCheckmate, legalMoves, parseSfen } from "../../site/shogi.js";

const { problems } = JSON.parse(readFileSync(new URL("../../site/problems.json", import.meta.url)));
const DAY = 86400000;

test("公開中の全問題: 正解の手順も実戦の手順も合法手だけでできている", () => {
  assert.ok(problems.length);
  for (const p of problems) {
    const lines = p.type === "mate" ? [p.answer, ...(p.played ? [p.played.pv] : [])] : [...p.candidates.map((c) => c.pv), p.played.pv];
    for (const line of lines) {
      let pos = parseSfen(p.sfen);
      for (const m of line.slice(0, 30)) {
        if (!/^(\d[a-i]\d[a-i]\+?|[A-Z]\*\d[a-i])$/.test(m)) break; // resign など
        assert.ok(legalMoves(pos).includes(m), `${p.id} ${m}`);
        pos = applyMove(pos, m);
      }
      if (p.type === "mate" && p.answer.length === 1) assert.ok(isCheckmate(pos));
    }
  }
});

test("次の一手の正誤", () => {
  const p = { answer: "5d5e", candidates: [{ move: "5d5e" }, { move: "1d1e" }], played: { move: "4b5b" } };
  assert.equal(judgeNextMove(p, "5d5e").ok, true);
  assert.deepEqual(judgeNextMove(p, "4b5b"), { ok: false, sameAsGame: true, candidate: null });
  assert.equal(judgeNextMove(p, "1d1e").candidate.move, "1d1e");
});

test("3手詰: 途中・別解・最終手の別の詰まし方・間違い", () => {
  const p = { answer: ["S*2b", "1a1b", "N*2d"], other_solutions: [{ ply: 1, move: "N*2c" }], minor_duals: [] };
  const pos = parseSfen("4r1B1k/9/4r2b1/9/9/9/9/9/9 b SN4g3s3n4l18p 1");
  assert.deepEqual(judgeMate(p, pos, 0, "S*2b"), { ok: true, done: false });
  assert.deepEqual(judgeMate(p, pos, 0, "N*2c"), { ok: true, done: true, other: true });
  assert.equal(judgeMate(p, pos, 0, "S*1b").ok, false);
  const last = applyMove(applyMove(pos, "S*2b"), "1a1b");
  assert.deepEqual(judgeMate(p, last, 2, "N*2d"), { ok: true, done: true });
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
