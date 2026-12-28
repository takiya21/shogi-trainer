// 自分のPCで動かす研究サイトへのリンク。アドレスは公開せず、研究サイトから渡されたものをこのブラウザにだけ覚える。
const KEY = "shogi-trainer-study";

/** 受け付けるのは、自分の Tailscale のアドレスか、このPC自身だけ。 */
export function studyBase(text) {
  try {
    const u = new URL(text);
    const ok = (u.protocol === "https:" && u.hostname.endsWith(".ts.net")) || (u.protocol === "http:" && ["localhost", "127.0.0.1"].includes(u.hostname));
    return ok ? u.origin : null;
  } catch { return null; }
}

/** 「#study=アドレス」付きで開かれたら覚える。戻り値は、覚えているアドレスか null。 */
export function remember(location, storage) {
  const given = studyBase(new URLSearchParams(location.hash.slice(1)).get("study"));
  try {
    if (given) storage.setItem(KEY, given);
    return given || studyBase(storage.getItem(KEY));
  } catch { return given; }
}

export const studyUrl = (base, sfen, moves) => `${base}/study/?${new URLSearchParams({ sfen, moves: moves.join(" ") })}`;
