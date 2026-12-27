import { bestReply, isMated } from "./mate.js";
import { applyMove, inCheck } from "./shogi.js";

/** 次の一手の正誤。 */
export function judgeNextMove(problem, move) {
  if (move === problem.answer) return { ok: true };
  return {
    ok: false,
    sameAsGame: move === problem.played.move,
    candidate: problem.candidates.find((c) => c.move === move) || null,
  };
}

/** 詰みの正誤。実際に詰ますまで正解にしない。
 *  step は何手目か(0始まり)、free は用意した手順から外れているか。
 *  done なら終わり、そうでなければ玉方が reply と応じる。 */
export function judgeMate(problem, pos, step, move, free = false) {
  const next = applyMove(pos, move), main = !free && move === problem.answer[step];
  if (isMated(next)) return { ok: true, done: true, other: !main };
  if (main) return step >= problem.answer.length - 1 ? { ok: true, done: true, other: false } : { ok: true, done: false, reply: problem.answer[step + 1], free: false };
  const known = !free && [...problem.other_solutions, ...problem.minor_duals].some((s) => s.ply === step + 1 && s.move === move);
  if (!(known || free) || !inCheck(next, next.turn)) return { ok: false, done: true };
  const { move: reply, escapes } = bestReply(next, { surelyMates: known });
  return escapes ? { ok: false, done: true } : { ok: true, done: false, reply, free: true };
}
