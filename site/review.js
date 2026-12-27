// 復習の記録。間違えた問題はすぐ復習に入り、正解するたびに 1日 → 3日 → 7日 と間隔が空く。
const DAY = 86400000;
export const INTERVALS = [1, 3, 7];

/** 記録 rec に1回の結果を加えた新しい記録を返す。box: 復習中の段階、null は復習の対象外。 */
export function update(rec, correct, now) {
  const r = { tries: 0, wins: 0, box: null, due: null, ...rec };
  r.tries += 1;
  if (!correct) return { ...r, box: 0, due: now };
  r.wins += 1;
  if (r.box === null || r.due > now) return r; // 復習中でない、または予定日前の練習
  return r.box < INTERVALS.length
    ? { ...r, box: r.box + 1, due: now + INTERVALS[r.box] * DAY }
    : { ...r, box: null, due: null };          // 3回の間隔をすべて終えたら卒業
}

export const isDue = (rec, now) => rec != null && rec.box !== null && rec.due <= now;

export function open(storage, key = "shogi-trainer") {
  let data = {};
  try { data = JSON.parse(storage.getItem(key)) || {}; } catch { /* 壊れた記録は使わない */ }
  return {
    get: (id) => data[id],
    record(id, correct, now = Date.now()) {
      data[id] = update(data[id], correct, now);
      try { storage.setItem(key, JSON.stringify(data)); return true; } catch { return false; }
    },
  };
}
