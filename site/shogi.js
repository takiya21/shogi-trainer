// 将棋のルール。手はUSI形式("7g7f" "8h2b+" "G*5b")、マスは 段*9+(9-筋) の番号で扱う。
export const SENTE = 0, GOTE = 1;
export const KANJI = {
  P: "歩", L: "香", N: "桂", S: "銀", G: "金", B: "角", R: "飛", K: "玉",
  "+P": "と", "+L": "杏", "+N": "圭", "+S": "全", "+B": "馬", "+R": "龍",
};
export const HAND_ORDER = ["R", "B", "G", "S", "N", "L", "P"];
const RANKS = "abcdefghi";

export const sq = (name) => RANKS.indexOf(name[1]) * 9 + 9 - Number(name[0]);
export const sqName = (i) => `${9 - (i % 9)}${RANKS[Math.floor(i / 9)]}`;

export function parseSfen(sfen) {
  const [rows, turn, hands] = sfen.split(" ");
  const pos = { board: Array(81).fill(null), hands: [{}, {}], turn: turn === "b" ? SENTE : GOTE };
  let i = 0, promoted = "";
  for (const c of rows.replaceAll("/", "")) {
    if (c === "+") promoted = "+";
    else if (/\d/.test(c)) i += Number(c);
    else {
      pos.board[i++] = { kind: promoted + c.toUpperCase(), side: c === c.toUpperCase() ? SENTE : GOTE };
      promoted = "";
    }
  }
  if (hands !== "-") for (const [, n, c] of hands.matchAll(/(\d*)([A-Za-z])/g)) {
    pos.hands[c === c.toUpperCase() ? SENTE : GOTE][c.toUpperCase()] = Number(n || 1);
  }
  return pos;
}

const clone = (p) => ({ board: p.board.slice(), hands: [{ ...p.hands[0] }, { ...p.hands[1] }], turn: p.turn });

export function applyMove(pos, usi) {
  const p = clone(pos), to = sq(usi.slice(2, 4)), hand = p.hands[p.turn];
  if (usi[1] === "*") {
    hand[usi[0]] -= 1;
    if (!hand[usi[0]]) delete hand[usi[0]];
    p.board[to] = { kind: usi[0], side: p.turn };
  } else {
    const from = sq(usi.slice(0, 2)), piece = p.board[from], taken = p.board[to];
    if (taken) {
      const k = taken.kind.replace("+", "");
      hand[k] = (hand[k] || 0) + 1;
    }
    p.board[from] = null;
    p.board[to] = { kind: (usi[4] === "+" ? "+" : "") + piece.kind, side: p.turn };
  }
  p.turn = 1 - p.turn;
  return p;
}

// 先手から見た動き [段の変化, 列の変化]。後手は符号を反転する。
const GOLD = [[-1, -1], [-1, 0], [-1, 1], [0, -1], [0, 1], [1, 0]];
const DIAG = [[-1, -1], [-1, 1], [1, -1], [1, 1]], ORTH = [[-1, 0], [1, 0], [0, -1], [0, 1]];
const STEP = {
  P: [[-1, 0]], N: [[-2, -1], [-2, 1]], S: [[-1, -1], [-1, 0], [-1, 1], [1, -1], [1, 1]],
  G: GOLD, "+P": GOLD, "+L": GOLD, "+N": GOLD, "+S": GOLD, K: [...DIAG, ...ORTH], "+B": ORTH, "+R": DIAG,
};
const SLIDE = { L: [[-1, 0]], B: DIAG, "+B": DIAG, R: ORTH, "+R": ORTH };

function targets(board, from) {
  const { kind, side } = board[from], sign = side === SENTE ? 1 : -1, out = [];
  const go = (dr, dc, far) => {
    let r = Math.floor(from / 9), c = from % 9;
    do {
      r += dr * sign; c += dc * sign;
      if (r < 0 || r > 8 || c < 0 || c > 8) return;
      const t = board[r * 9 + c];
      if (t?.side === side) return;
      out.push(r * 9 + c);
      if (t) return;
    } while (far);
  };
  for (const [r, c] of STEP[kind] || []) go(r, c, false);
  for (const [r, c] of SLIDE[kind] || []) go(r, c, true);
  return out;
}

export function inCheck(pos, side) {
  const king = pos.board.findIndex((p) => p?.kind === "K" && p.side === side);
  if (king < 0) return false;
  return pos.board.some((p, i) => p && p.side !== side && targets(pos.board, i).includes(king));
}

// 敵陣の奥から数えた段(0が一番奥)
const depth = (i, side) => (side === SENTE ? Math.floor(i / 9) : 8 - Math.floor(i / 9));
const stuck = (kind, to, side) =>
  ((kind === "P" || kind === "L") && depth(to, side) < 1) || (kind === "N" && depth(to, side) < 2);

function pseudoMoves(pos) {
  const out = [], { board, turn } = pos;
  board.forEach((p, from) => {
    if (p?.side !== turn) return;
    for (const to of targets(board, from)) {
      const usi = sqName(from) + sqName(to);
      if (!stuck(p.kind, to, turn)) out.push(usi);
      if ("PLNSBR".includes(p.kind) && (depth(from, turn) < 3 || depth(to, turn) < 3)) out.push(usi + "+");
    }
  });
  for (const kind of Object.keys(pos.hands[turn])) {
    for (let to = 0; to < 81; to++) {
      if (board[to] || stuck(kind, to, turn)) continue;
      if (kind === "P" && hasPawn(board, to % 9, turn)) continue; // 二歩
      out.push(`${kind}*${sqName(to)}`);
    }
  }
  return out;
}

function hasPawn(board, col, side) {
  for (let i = col; i < 81; i += 9) if (board[i]?.kind === "P" && board[i].side === side) return true;
  return false;
}

export function legalMoves(pos) {
  return pseudoMoves(pos).filter((m) => {
    const next = applyMove(pos, m);
    if (inCheck(next, pos.turn)) return false;
    return !(m.startsWith("P*") && isCheckmate(next)); // 打ち歩詰め
  });
}

export function isCheckmate(pos) {
  // 歩を打つ応手が打ち歩詰めになることは王手を受けている側では問題にならないので、王の安全だけを見る
  return inCheck(pos, pos.turn) && pseudoMoves(pos).every((m) => inCheck(applyMove(pos, m), pos.turn));
}
