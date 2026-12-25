{
// DFA a1 from the recorded RR intervals (Garmin "Log HRV"), streaming, one value per second.
// Window: the last 120 s of beats; value written at the window centre (t - 60 s).
// Box sizes 4-16 beats, linear detrending per box (classic DFA, no smoothness priors yet).
// Per beat, the boxes of all sizes ending there are built from running sums and added to
// cumulative sums per size; window sums are differences of those cumulative sums (no removals).
// Artefacts: RR > 15 % off the median of the previous 7 beats; boxes never span an artefact or a dropout.
// Windows with > 5 % artefact/lost beats or < 20 boxes per size stay empty.
// SD (OUT 'sd'): block jackknife over 8 equal parts of the window (x 1.1), every 5 s.
const OUT = '__OUT__', WIN = 120, MAX_ART = 5, SDCAL = 1.1, NR = 512, G = 8, STEP = __STEP__
let rr = new Array(NR), bt = new Array(NR), run = new Array(NR)
let CR = new Array(NR * 13) // cumulative residual sums per size up to beat b (box counts come from run[])
let D = new Array(13), med = new Array(7), F = new Array(13), L = new Array(13), lx = new Array(13), VV = new Array(17), A = new Array(13), B = new Array(13)
for (let k = 0; k < 13; k++) lx[k] = Math.log(k + 4)
for (let m = 1; m <= 16; m++) VV[m] = m * (m * m - 1) / 12
// box counts per size for box ends in [lo, hi]: a box of size k+4 ends at beat b if run[b] >= k+4 and b >= head+k+3
function counts(lo, hi, head) {
  for (let k = 0; k < 13; k++) D[k] = 0
  for (let b = Math.max(lo, head + 3); b <= hi; b++) {
    let r = run[b & (NR - 1)], j = Math.min((r < 16 ? r : 16) - 4, b - head - 3)
    if (j >= 0) D[j]++
  }
  for (let k = 11; k >= 0; k--) D[k] += D[k + 1]
}
function slope(Y) {
  let sx = 0, sy = 0, sxx = 0, sxy = 0
  for (let k = 0; k < 13; k++) { let x = lx[k], y = 0.5 * Math.log(Y[k]); sx += x; sy += y; sxx += x * x; sxy += x * y }
  return (13 * sxy - sx * sy) / (13 * sxx - sx * sx)
}
let st = icu.streams.get('time'), sh = icu.streams.get('hrv')
for (let i = 0; i < data.length; i++) data[i] = null
if (st && sh) {
  let time = st.data, hrv = sh.data, N = time.length
  let nb = 0, head = 0, last = -1, tFirst = time[0], CB = 0, CS = 0 // cumulative bad count, cumulative good RR sum
  let cbH = new Array(NR), csH = new Array(NR), out = null, tOut = -1e9
  for (let i = 0; i < N; i++) {
    let t = time[i], h = hrv[i]
    if (h != null) {
      let cnt = typeof h === 'number' ? 1 : h.length
      for (let j = 0; j < cnt; j++) {
        let v = typeof h === 'number' ? h : h[j]
        if (!(v > 0 && v < 60000)) continue
        if (v < 10) v *= 1000
        let b = nb++, p = b & (NR - 1), pp = (b - 1) & (NR - 1)
        let n = 0
        for (let q = Math.max(0, b - 7); q < b; q++) { let w = rr[q & (NR - 1)], k = n++; while (k > 0 && med[k - 1] > w) { med[k] = med[k - 1]; k-- } med[k] = w }
        let good = n < 3 || Math.abs(v - med[n >> 1]) <= 0.15 * med[n >> 1]
        rr[p] = v; bt[p] = t
        run[p] = good ? ((b > 0 && t - last <= 5) ? run[pp] + 1 : 1) : 0
        last = t
        if (good) CS += v; else CB++
        cbH[p] = CB; csH[p] = CS
        let z = 0, sz = 0, sjz = 0, szz = 0, maxm = run[p] < 16 ? run[p] : 16
        for (let m = 1; m <= 16; m++) {
          let jj = m - 1
          if (m <= maxm) {
            if (jj > 0) z += rr[(b - jj + 1) & (NR - 1)] - v
            sz += z; sjz += jj * z; szz += z * z
          }
          if (m < 4) continue
          let ix = p * 13 + m - 4, pr = b > 0 ? CR[pp * 13 + m - 4] : 0
          if (m <= maxm) {
            let xy = sjz - (m - 1) / 2 * sz
            CR[ix] = pr + Math.max(0, szz - sz * sz / m - xy * xy / VV[m]) / m
          } else CR[ix] = pr
        }
      }
    }
    while (head < nb && bt[head & (NR - 1)] <= t - WIN) head++
    if (t - tFirst < WIN || nb - head < 60) continue
    if (t - tOut < STEP) { let ic = i - WIN / 2; if (ic >= 0 && out != null) data[ic] = out; continue }
    tOut = t; out = null
    let e = nb - 1, pe = e & (NR - 1), ph = (head - 1) & (NR - 1)
    let nBad = cbH[pe] - (head > 0 ? cbH[ph] : 0), sumG = csH[pe] - (head > 0 ? csH[ph] : 0), nGood = nb - head - nBad
    if (nGood < 1) continue
    let M = sumG / nGood, lost = Math.max(0, WIN - (sumG + nBad * M) / 1000 - 2) * 1000 / M
    if (100 * (nBad + lost) / (nGood + nBad + lost) > MAX_ART) continue
    // window sums per size m = k + 4: boxes ending in [head+m-1, e]
    let ok = true
    counts(head, e, head)
    for (let k = 0; k < 13; k++) {
      let s0 = head + k + 2, ps = s0 & (NR - 1) // last box end that starts before the window
      A[k] = CR[pe * 13 + k] - CR[ps * 13 + k]; B[k] = D[k]
      if (B[k] < 20) { ok = false; break }
      F[k] = A[k] / B[k]
    }
    if (!ok) continue
    let v
    if (OUT == 'sd') {
      let len = e - head + 1, sum = 0, sum2 = 0, nj = 0
      for (let g = 0; g < G; g++) {
        let lo = head + Math.floor(g * len / G), hi = head + Math.floor((g + 1) * len / G) - 1 // box end beats in [lo, hi]
        let pl = (lo - 1) & (NR - 1), ph2 = hi & (NR - 1), fine = true
        counts(lo, hi, head)
        for (let k = 0; k < 13; k++) {
          let gr = CR[ph2 * 13 + k] - CR[pl * 13 + k], gk = D[k]
          if (lo < head + k + 3) { // part of this group is before the first valid box end: recount from the valid start
            let s0 = head + k + 2, ps = s0 & (NR - 1)
            gr = hi <= s0 ? 0 : CR[ph2 * 13 + k] - CR[ps * 13 + k]
          }
          let kk = B[k] - gk
          if (kk < 1) { fine = false; break }
          L[k] = (A[k] - gr) / kk
        }
        if (!fine) continue
        let s = slope(L)
        if (isFinite(s)) { sum += s; sum2 += s * s; nj++ }
      }
      if (nj < 2) continue
      let mean = sum / nj
      v = SDCAL * Math.sqrt((nj - 1) / nj * Math.max(0, sum2 - nj * mean * mean))
    } else v = slope(F)
    out = Math.round(v * 1000) / 1000
    let ic = i - WIN / 2
    if (ic >= 0) data[ic] = out
  }
}
}
