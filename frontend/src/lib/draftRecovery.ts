// sessionStorage is separate for each browser tab. A shared key in localStorage
// would let an older tab overwrite a newer copy on the same classroom computer.
export type Draft = { code: string; revision: number };
const format = 'arena-draft-v2\n';
export function readCopy(key: string): Draft | undefined {
  try {
    const raw = sessionStorage.getItem(key);
    if (raw === null) return;
    if (!raw.startsWith(format)) return { code: raw, revision: -1 };
    const saved = JSON.parse(raw.slice(format.length));
    if (typeof saved?.code === 'string' && Number.isInteger(saved.revision)) return saved;
  } catch { /* A restricted browser can still save to the server. */ }
}

export function storeCopy(key: string, value?: Draft) {
  try {
    if (value) sessionStorage.setItem(key, format + JSON.stringify(value));
    else sessionStorage.removeItem(key);
    return true;
  } catch {
    return false;
  }
}

// A bounded longest-common-subsequence diff. Large pasted drafts fall back to
// two changed blocks between the common prefix and suffix, never a huge matrix.
export function draftDiff(remote: string, local: string) {
  const split = (s: string) => s ? s.replace(/\r\n?/g, '\n').split('\n') : [];
  const a = split(remote), b = split(local);
  let i = 0, j = 0, n = a.length, m = b.length;
  const lines: { remote?: number; local?: number; text: string }[] = [];
  function equal() { lines.push({ text: a[i], remote: ++i, local: ++j }); }
  function removed() { lines.push({ text: a[i], remote: ++i }); }
  function added() { lines.push({ text: b[j], local: ++j }); }
  while (i < n && j < m && a[i] === b[j]) equal();
  while (i < n && j < m && a[n - 1] === b[m - 1]) { n--; m--; }
  const stride = m - j + 1, size = (n - i + 1) * stride;
  if (size <= 250_000) {
    const dp = new Uint32Array(size);
    const at = (x: number, y: number) => (n - x) * stride + m - y;
    for (let x = n - 1; x >= i; x--)
      for (let y = m - 1; y >= j; y--)
        dp[at(x, y)] = a[x] === b[y] ? 1 + dp[at(x + 1, y + 1)] : Math.max(dp[at(x + 1, y)], dp[at(x, y + 1)]);
    while (i < n && j < m) {
      if (a[i] === b[j]) equal();
      else if (dp[at(i + 1, j)] >= dp[at(i, j + 1)]) removed();
      else added();
    }
  }
  while (i < n) removed();
  while (j < m) added();
  while (i < a.length) equal();
  return lines;
}
