import { applyMove, isCheckmate } from "./shogi.js";

/** 次の一手の正誤。 */
export function judgeNextMove(problem, move) {
  if (move === problem.answer) return { ok: true };
  return {
    ok: false,
    sameAsGame: move === problem.played.move,
    candidate: problem.candidates.find((c) => c.move === move) || null,
  };
}

/** 詰みの正誤。step は何手目か(0始まり)。done なら終わり、そうでなければ玉方が応じる。 */
export function judgeMate(problem, pos, step, move) {
  if (isCheckmate(applyMove(pos, move))) return { ok: true, done: true };
  if (move === problem.answer[step]) return { ok: true, done: step >= problem.answer.length - 1 };
  const other = [...problem.other_solutions, ...problem.minor_duals]
    .some((s) => s.ply === step + 1 && s.move === move);
  return other ? { ok: true, done: true, other: true } : { ok: false, done: true };
}
