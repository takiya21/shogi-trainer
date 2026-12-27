// 詰みを読む。用意した手順から外れたときに、玉方の応手を選び、まだ詰むかを確かめるために使う。
// 速さのため、盤は整数の配列で持って指し手を進めたり戻したりする(shogi.js とは別の持ち方)。
import { sqName } from "./shogi.js";

const KINDS = ["", "P", "L", "N", "S", "G", "B", "R", "K", "+P", "+L", "+N", "+S", "", "+B", "+R"];
const P = 1, L = 2, N = 3, G = 5, K = 8;
// 方向は時計回りに 0=上(先手の前)。後手は4を足して裏返す
const DIRS = [[-1, 0], [-1, 1], [0, 1], [1, 1], [1, 0], [1, -1], [0, -1], [-1, -1]];
const RAY = [...Array(81).keys()].map((s) => DIRS.map(([dr, dc]) => {
  const out = [];
  for (let r = Math.floor(s / 9) + dr, c = (s % 9) + dc; r >= 0 && r < 9 && c >= 0 && c < 9; r += dr, c += dc) out.push(r * 9 + c);
  return out;
}));
const table = (def) => KINDS.map((k) => DIRS.map((_, d) => (def[k] || []).includes(d)));
const GOLD = [7, 0, 1, 2, 6, 4], DIAG = [1, 3, 5, 7], ORTH = [0, 2, 4, 6];
const STEP = table({ P: [0], S: [7, 0, 1, 3, 5], G: GOLD, "+P": GOLD, "+L": GOLD, "+N": GOLD, "+S": GOLD, K: [...DIAG, ...ORTH], "+B": ORTH, "+R": DIAG });
const SLIDE = table({ L: [0], B: DIAG, "+B": DIAG, R: ORTH, "+R": ORTH });
// 桂馬が from から跳ぶ先
const knight = (from, side) => {
  const r = Math.floor(from / 9) - 2 * side, c = from % 9;
  return r < 0 || r > 8 ? [] : [c - 1, c + 1].filter((x) => x >= 0 && x < 9).map((x) => r * 9 + x);
};
const JUMP = { 1: [...Array(81).keys()].map((s) => knight(s, 1)), [-1]: [...Array(81).keys()].map((s) => knight(s, -1)) };
const rank = (s, side) => (side > 0 ? Math.floor(s / 9) : 8 - Math.floor(s / 9)); // 0が敵陣の一番奥
const INF = 1e9;

// 局面の番号付け(同じ局面を見分けるための乱数。毎回同じ値になるように自前で作る)
let seed = 20261227;
const rnd = () => { seed ^= seed << 13; seed ^= seed >>> 17; seed ^= seed << 5; return seed | 0; };
const Z = Array.from({ length: 81 * 32 + 2 * 8 * 19 + 1 }, () => [rnd(), rnd()]);
const zPiece = (s, p) => Z[s * 32 + p + 16], zHand = (side, k, n) => Z[81 * 32 + (side > 0 ? 0 : 152) + k * 19 + n], zTurn = Z[Z.length - 1];

class Timeout extends Error {}

export class Position {
  constructor(pos) {
    this.b = new Int8Array(81);
    this.hands = { 1: new Int8Array(8), [-1]: new Int8Array(8) };
    this.king = { 1: -1, [-1]: -1 };
    this.turn = pos.turn === 0 ? 1 : -1;
    this.h1 = this.h2 = 0;
    this.log = [];
    pos.board.forEach((p, s) => { if (p) this.put(s, KINDS.indexOf(p.kind) * (p.side === 0 ? 1 : -1)); });
    pos.hands.forEach((h, i) => { for (const k in h) this.give(i ? -1 : 1, KINDS.indexOf(k), h[k]); });
    if (this.turn < 0) this.mix(zTurn);
  }
  mix([a, b]) { this.h1 ^= a; this.h2 ^= b; }
  key() { return (this.h1 >>> 0) * 0x200000 + (this.h2 & 0x1fffff); }
  put(s, p) {
    const old = this.b[s];
    if (old) this.mix(zPiece(s, old));
    if (p) this.mix(zPiece(s, p));
    if (p === K) this.king[1] = s; else if (p === -K) this.king[-1] = s;
    this.b[s] = p;
  }
  give(side, k, n) {
    this.mix(zHand(side, k, this.hands[side][k]));
    this.hands[side][k] += n;
    this.mix(zHand(side, k, this.hands[side][k]));
  }
  // 手は from(持駒は 81+種類)・to・成 を1つの数にまとめる
  push(m) {
    const from = Math.floor(m / 200), to = (m % 200) >> 1, me = this.turn;
    if (from > 80) { this.give(me, from - 81, -1); this.put(to, (from - 81) * me); this.log.push(0, 0); }
    else {
      const p = this.b[from], taken = this.b[to];
      if (taken) this.give(me, Math.abs(taken) & 7, 1);
      this.put(from, 0);
      this.put(to, m & 1 ? p + 8 * me : p);
      this.log.push(p, taken);
    }
    this.turn = -me;
    this.mix(zTurn);
  }
  pop(m) {
    const from = Math.floor(m / 200), to = (m % 200) >> 1, me = -this.turn, taken = this.log.pop(), p = this.log.pop();
    this.turn = me;
    this.mix(zTurn);
    if (from > 80) { this.put(to, 0); this.give(me, from - 81, 1); }
    else {
      this.put(to, taken);
      this.put(from, p);
      if (taken) this.give(me, Math.abs(taken) & 7, -1);
    }
  }
  usi(m) {
    const from = Math.floor(m / 200), to = sqName((m % 200) >> 1);
    return from > 80 ? `${KINDS[from - 81]}*${to}` : sqName(from) + to + (m & 1 ? "+" : "");
  }
  /** s に利いている side の駒の場所。 */
  attackers(s, side, first = false) {
    const out = [];
    for (let d = 0; d < 8; d++) {
      const ray = RAY[s][d], rel = side > 0 ? (d + 4) & 7 : d;
      for (let j = 0; j < ray.length; j++) {
        const p = this.b[ray[j]] * side;
        if (!p) continue;
        if (p > 0 && ((j === 0 && STEP[p][rel]) || SLIDE[p][rel])) { out.push(ray[j]); if (first) return out; }
        break;
      }
    }
    for (const from of JUMP[-side][s]) if (this.b[from] === N * side) out.push(from);
    return out;
  }
  hit(s, side) { return s >= 0 && this.attackers(s, side, true).length > 0; }
  /** from の駒が動ける先。 */
  *reach(from) {
    const p = Math.abs(this.b[from]), side = Math.sign(this.b[from]);
    if (p === N) { for (const to of JUMP[side][from]) if (this.b[to] * side <= 0) yield to; return; }
    for (let d = 0; d < 8; d++) {
      const rel = side > 0 ? d : (d + 4) & 7;
      if (!STEP[p][rel] && !SLIDE[p][rel]) continue;
      for (const to of RAY[from][d]) {
        if (this.b[to] * side > 0) break;
        yield to;
        if (this.b[to] || !SLIDE[p][rel]) break;
      }
    }
  }
  /** 盤上の駒の手(成・不成)を out に足す。ok は指した後の局面の条件。 */
  boardMoves(from, to, out, ok) {
    const me = this.turn, k = Math.abs(this.b[from]), r = rank(to, me);
    const stay = !((k === P || k === L) && r < 1) && !(k === N && r < 2);
    const plus = k < K && k !== G && (r < 3 || rank(from, me) < 3);
    for (const m of [plus && from * 200 + to * 2 + 1, stay && from * 200 + to * 2]) {
      if (m === false) continue;
      this.push(m);
      if (ok()) out.push(m);
      this.pop(m);
    }
  }
  canDrop(k, to, side) {
    const r = rank(to, side);
    if (((k === P || k === L) && r < 1) || (k === N && r < 2)) return false;
    if (k === P) for (let s = to % 9; s < 81; s += 9) if (this.b[s] === P * side) return false;
    return true;
  }
  /** 王手をかける合法手。 */
  checks() {
    const me = this.turn, king = this.king[-me], out = [];
    const ok = () => this.hit(king, me) && !this.hit(this.king[me], -me);
    for (let s = 0; s < 81; s++) if (this.b[s] * me > 0) for (const to of [...this.reach(s)]) this.boardMoves(s, to, out, ok);
    const drop = (k, to) => {
      if (!this.hands[me][k] || !this.canDrop(k, to, me)) return;
      const m = (81 + k) * 200 + to * 2;
      this.push(m);
      if (!this.hit(this.king[me], -me) && !(k === P && !this.evasions().length)) out.push(m); // 打ち歩詰め
      this.pop(m);
    };
    for (let d = 0; d < 8; d++) {
      const rel = me > 0 ? (d + 4) & 7 : d;
      RAY[king][d].every((to, j) => {
        if (this.b[to]) return false;
        for (let k = P; k < K; k++) if ((j === 0 && STEP[k][rel]) || SLIDE[k][rel]) drop(k, to);
        return true;
      });
    }
    for (const to of JUMP[-me][king]) if (!this.b[to]) drop(N, to);
    return out;
  }
  /** 王手を受けている側の合法手。 */
  evasions() {
    const me = this.turn, king = this.king[me], out = [], ok = () => !this.hit(this.king[me], -me);
    for (const to of [...this.reach(king)]) this.boardMoves(king, to, out, ok);
    const by = this.attackers(king, -me);
    if (by.length !== 1) return out;
    const ray = RAY[king].find((r) => r.includes(by[0])), between = ray && Math.abs(this.b[by[0]]) !== N ? ray.slice(0, ray.indexOf(by[0])) : [];
    for (const to of [by[0], ...between]) {
      for (const from of this.attackers(to, me)) if (from !== king) this.boardMoves(from, to, out, ok);
      // 空いたマスへの歩・香・桂などの「移動」も attackers で同じように見つかる
    }
    for (const to of between) for (let k = P; k < K; k++) if (this.hands[me][k] && this.canDrop(k, to, me)) out.push((81 + k) * 200 + to * 2);
    return out;
  }
  /** 無駄合: 打った合駒を盤上の駒で取って、なお詰み上がり。 */
  futile(m) {
    if (m < 81 * 200) return false;
    const to = (m % 200) >> 1;
    this.push(m);
    const yes = this.checks().some((r) => {
      if (r >= 81 * 200 || (r % 200) >> 1 !== to) return false;
      this.push(r);
      const mated = this.mated();
      this.pop(r);
      return mated;
    });
    this.pop(m);
    return yes;
  }
  /** 詰み上がりか(無駄合しかできない場合も含む)。 */
  mated() {
    return this.hit(this.king[this.turn], -this.turn) && this.evasions().sort((a, b) => a - b).every((m) => this.futile(m));
  }
}

/** df-pn で、手数を問わず詰むかを調べる。攻方の手番で true(詰む) / false(詰まない) / null(時間切れ)。 */
export function proves(q, deadline, memo) {
  const path = new Set();
  let count = 0;
  const visit = (attack, maxP, maxD) => {
    if ((++count & 63) === 0 && performance.now() > deadline) throw new Timeout();
    const key = q.key(), moves = attack ? q.checks() : q.evasions();
    if (!moves.length) { memo.set(key, attack ? [INF, 0] : [0, INF]); return; }
    const keys = moves.map((m) => { q.push(m); const k = q.key(); q.pop(m); return k; });
    path.add(key);
    for (;;) {
      // [小さい方を選ぶ数, 足し合わせる数] を、攻方と玉方で入れ替えて使う
      let min = INF + 1, second = INF + 1, sum = 0, best = 0;
      keys.forEach((k, i) => {
        const v = path.has(k) ? [INF, 0] : memo.get(k) || [1, 1], a = v[attack ? 0 : 1], b = v[attack ? 1 : 0];
        if (a < min) { second = min; min = a; best = i; } else if (a < second) second = a;
        sum = Math.min(INF, sum + b);
      });
      const now = attack ? [min, sum] : [sum, min];
      if (now[0] >= maxP || now[1] >= maxD || !now[0] || !now[1]) { memo.set(key, now); break; }
      const v = memo.get(keys[best]) || [1, 1], top = Math.min(attack ? maxP : maxD, second + 1);
      const rest = (attack ? maxD : maxP) - sum + v[attack ? 1 : 0];
      q.push(moves[best]);
      attack ? visit(false, top, rest) : visit(true, rest, top);
      q.pop(moves[best]);
    }
    path.delete(key);
  };
  const depth = q.log.length, undo = snapshot(q);
  try { visit(true, INF, INF); } catch (e) { if (!(e instanceof Timeout)) throw e; undo(depth); return null; }
  const [p] = memo.get(q.key());
  return p === 0;
}

const snapshot = (q) => {
  const s = { b: q.b.slice(), a: q.hands[1].slice(), c: q.hands[-1].slice(), k: { ...q.king }, t: q.turn, h1: q.h1, h2: q.h2 };
  return (depth) => { q.b.set(s.b); q.hands[1].set(s.a); q.hands[-1].set(s.c); q.king = s.k; q.turn = s.t; q.h1 = s.h1; q.h2 = s.h2; q.log.length = depth; };
};

/** 攻方の手番から n 手以内で詰むか。 */
export function within(q, n, deadline, memo) {
  const key = q.key(), known = memo.get(key) || [0, INF];   // [詰まないと分かった手数, 詰むと分かった手数]
  if (n <= known[0]) return false;
  if (n >= known[1]) return true;
  if (performance.now() > deadline) throw new Timeout();
  const yes = q.checks().some((m) => {
    q.push(m);
    const r = q.mated() || (n > 1 && q.evasions().every((e) => {
      if (q.futile(e)) return true;
      q.push(e);
      const x = within(q, n - 2, deadline, memo);
      q.pop(e);
      return x;
    }));
    q.pop(m);
    return r;
  });
  memo.set(key, yes ? [known[0], n] : [n, known[1]]);
  return yes;
}

export const isMated = (pos) => new Position(pos).mated();

/** 玉方の応手を選ぶ。逃れる手があればそれを、なければ分かる範囲で一番長く粘る手を返す。
 *  escapes: true(詰まない) / false(どう応じても詰む) / null(時間内に分からない)。 */
export function bestReply(pos, { ms = 700, surelyMates = false } = {}) {
  const q = new Position(pos), start = performance.now(), all = q.evasions();
  let left = all.filter((m) => !q.futile(m)), escapes = false;
  if (!left.length) left = all;
  if (!surelyMates) {
    const memo = new Map();
    for (const [i, m] of left.entries()) {
      q.push(m);
      const now = performance.now(), r = proves(q, now + (start + ms * 0.6 - now) / (left.length - i), memo);
      q.pop(m);
      if (r === false) return { move: q.usi(m), escapes: true };
      if (r === null) escapes = null;
    }
  }
  const memo = new Map(), undo = snapshot(q);
  try {
    for (let n = 1; left.length > 1 && n < 30; n += 2) {
      const longer = left.filter((m) => { q.push(m); const r = !within(q, n, start + ms, memo); q.pop(m); return r; });
      if (!longer.length) break;
      left = longer;
    }
  } catch (e) { if (!(e instanceof Timeout)) throw e; undo(0); }
  // 同じ長さなら、合駒より玉を動かす手や取る手を選ぶ
  return { move: q.usi(left.sort((a, b) => a - b)[0]), escapes };
}
