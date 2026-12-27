// ランダム出題。一覧をひと回りするまで、同じ問題を2度出さない。

/** まだ出していない問題から1つ選ぶ。seen は出した問題の id で、ひと回りしたら空にして始め直す。 */
export function pickRandom(list, current, seen, random = Math.random) {
  let rest = list.filter((p) => p !== current && !seen.has(p.id));
  if (!rest.length) {
    seen.clear();
    rest = list.filter((p) => p !== current);
  }
  return rest[Math.floor(random() * rest.length)] ?? null;
}
