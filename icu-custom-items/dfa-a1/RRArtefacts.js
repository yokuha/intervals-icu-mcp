{
// Share of missing/artefact beats (%) in the 2-min window used by "DFA a1 (RR)".
// Artefacts: RR > 15 % off the running median (11 beats); plus beats lost without a trace.
const WIN = 120, STEP = 10
function analyse(time, hrv) {
  let R = [], T = []
  for (let i = 0; i < time.length; i++) {
    let h = hrv[i]
    if (h == null) continue
    if (typeof h === 'number') h = [h]
    for (let j = 0; j < h.length; j++) {
      let v = h[j]
      if (v > 0 && v < 60000) { R.push(v < 10 ? v * 1000 : v); T.push(time[i]) }
    }
  }
  let n = R.length, bad = new Array(n)
  for (let i = 0; i < n; i++) {
    let s = R.slice(Math.max(0, i - 5), i + 6).sort((a, b) => a - b), m = s[s.length >> 1]
    bad[i] = Math.abs(R[i] - m) > 0.15 * m
  }
  let out = [], lo = 0, hi = 0, a = 0, b = 0, end = time[time.length - 1]
  for (let t = time[0] + WIN / 2; t <= end - WIN / 2; t += STEP) {
    while (lo < n && T[lo] <= t - WIN / 2) lo++
    while (hi < n && T[hi] <= t + WIN / 2) hi++
    while (a < time.length && time[a] <= t - WIN / 2) a++
    while (b < time.length && time[b] <= t + WIN / 2) b++
    let o = { t: t, art: null }, rec = b - a // recorded seconds, pauses excluded
    out.push(o)
    if (rec < WIN * 0.75) continue
    if (hi - lo < 60) { o.art = 100; continue }
    let good = []
    for (let i = lo; i < hi; i++) if (!bad[i]) good.push(R[i])
    good.sort((p, q) => p - q)
    if (!good.length) { o.art = 100; continue }
    let M = good[good.length >> 1], gaps = 0, sum = 0
    for (let i = lo; i < hi;) {
      if (!bad[i]) { sum += R[i]; i++; continue }
      let s = 0
      while (i < hi && bad[i]) s += R[i++]
      gaps += Math.max(1, Math.round(s / M)); sum += s
    }
    let lost = Math.max(0, rec - sum / 1000 - 2) * 1000 / M // silently lost beats, 2 s timing tolerance
    o.art = Math.min(100, 100 * (gaps + lost) / (good.length + gaps + lost))
  }
  return out
}
let st = icu.streams.get('time'), sh = icu.streams.get('hrv')
if (st && sh) {
  let time = st.data, r = analyse(time, sh.data), k = 0
  for (let i = 0; i < data.length && r.length; i++) {
    while (k < r.length - 1 && r[k + 1].t - time[i] <= time[i] - r[k].t) k++
    let o = r[k]
    data[i] = Math.abs(o.t - time[i]) <= STEP ? o.art : null
  }
}
}

