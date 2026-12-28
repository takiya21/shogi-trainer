import { bestReply, isMated } from "./mate.js";
import { applyMove, inCheck } from "./shogi.js";

export const MAX_DROP = 0.15;   // 最善手より勝率がこれ以上低い手は、上位の候補でも不正解

/** 候補の手 c を正解にするか。 */
export const isAnswer = (problem, c) => problem.candidates[0].winrate - c.winrate < MAX_DROP - 1e-9;

/** 次の一手の正誤。解析の上位の候補(3手まで)のうち、最善手との勝率の差が小さい手が正解。
 *  rank は何番目の候補か(候補外は 0)。 */
export function judgeNextMove(problem, move) {
  const i = problem.candidates.findIndex((c) => c.move === move);
  return { ok: i >= 0 && isAnswer(problem, problem.candidates[i]), rank: i + 1, sameAsGame: move === problem.played.move };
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
