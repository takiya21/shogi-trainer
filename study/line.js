// 今見ている手順。main は開いた棋譜(本譜)、moves は今の枝、at は何手目まで進めたか。
import { KANJI, SENTE, applyMove, parseSfen, sq } from "../site/shogi.js";

export const START = "lnsgkgsnl/1r5b1/ppppppppp/9/9/9/PPPPPPPPP/1B5R1/LNSGKGSNL b - 1";

export const open = (sfen, moves, at = 0) => ({ sfen, main: moves, moves, at });
export const go = (l, n) => ({ ...l, at: Math.max(0, Math.min(n, l.moves.length)) });

/** 今の局面から moves を指し進める。同じ手順の上なら枝を変えない。 */
export function play(l, moves) {
  const next = [...l.moves.slice(0, l.at), ...moves];
  const same = (list) => next.every((m, i) => m === list[i]);
  return { ...l, moves: same(l.moves) ? l.moves : same(l.main) ? l.main : next, at: next.length };
}

/** 本譜と分かれた手数。本譜の上なら null。 */
export function branchedAt(l) {
  if (l.moves === l.main) return null;
  let i = 0;
  while (i < l.main.length && l.main[i] === l.moves[i]) i++;
  return i;
}
export const toMain = (l) => ({ ...l, moves: l.main, at: branchedAt(l) ?? l.at });

export const position = (l) => l.moves.slice(0, l.at).reduce(applyMove, parseSfen(l.sfen));

/** 直前の手の表記。 */
export function lastMoveJa(l) {
  if (!l.at) return "開始局面";
  const before = position(go(l, l.at - 1)), m = l.moves[l.at - 1], to = m.slice(2, 4);
  const mark = before.turn === SENTE ? "▲" : "△";
  const kind = m[1] === "*" ? m[0] : before.board[sq(m.slice(0, 2))].kind;
  const same = l.at > 1 && l.moves[l.at - 2].slice(2, 4) === to;
  const place = same ? "同" : "１２３４５６７８９"[to[0] - 1] + "一二三四五六七八九"["abcdefghi".indexOf(to[1])];
  return mark + place + KANJI[kind] + (m[1] === "*" ? "打" : m[4] === "+" ? "成" : "");
}

/** 先手から見た候補の値を、side(手前の側)から見た表示にする。 */
export function view({ score, winrate }, side) {
  const mine = side === SENTE, w = mine ? winrate : 1 - winrate;
  if (score.kind === "mate") {
    const win = score.winning === mine;
    return { text: `${win ? "勝ち" : "負け"}${score.ply ? ` ${score.ply}手詰` : ""}`, winrate: win ? 1 : 0 };
  }
  const v = mine ? score.value : -score.value;
  return { text: `${v > 0 ? "+" : ""}${v || 0}`, winrate: w };
}
