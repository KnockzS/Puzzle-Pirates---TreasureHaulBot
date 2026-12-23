// In-browser reader for public Treasure Haul recordings (run inside the video page; nothing is downloaded).
// Classifies the 8x8 board on every presented frame from canvas reads of the playing <video>, using
// sprite-derived templates (tools/expert_templates.py), and keeps run-length segments of identical boards.
// Usage (browser developer console): paste this file, then THB.setup(tpl, {ox, oy, cs}); THB.fit(); THB.run(t0, t1, rate);
// later THB.stable(minFrames) -> compact text lines "t0 t1 n board". In a hidden tab use THB.scan (seek-
// stepping). For a recording that does not match the sprites well: THB.thr = 15; await THB.selftrain([times]);
// THB.fit(3, 0.6) (the lair recordings DVLWiHJgZRg and SfTsyytIeN4 were read this way).
(function () {
  const THB = window.THB = window.THB || {};
  const CH = "0123RE#.";
  THB.setup = function (tpl, geom) {
    THB.g = tpl.grid; THB.lo = tpl.lo; THB.hi = tpl.hi;
    THB.T = tpl.templates.map(t => ({ c: t.cls, v: Float32Array.from(t.v) }));
    THB.geom = Object.assign({}, geom);
    THB.thr = THB.thr || 30;
    THB.v = document.querySelector('video');
    THB.cv = THB.cv || document.createElement('canvas');
    THB.segs = []; THB.cur = null; THB.frames = 0;
    return THB.T.length + ' templates';
  };
  function grabRegion(x0, y0, w, h) {
    const v = THB.v, cv = THB.cv;
    if (cv.width !== w || cv.height !== h) { cv.width = w; cv.height = h; }
    const ctx = cv.getContext('2d', { willReadFrequently: true });
    ctx.drawImage(v, x0, y0, w, h, 0, 0, w, h);
    const d = ctx.getImageData(0, 0, w, h).data;
    // integral image per channel, (w+1)x(h+1)
    const W1 = w + 1, S = [new Float64Array(W1 * (h + 1)), new Float64Array(W1 * (h + 1)), new Float64Array(W1 * (h + 1))];
    for (let y = 0; y < h; y++) {
      let a0 = 0, a1 = 0, a2 = 0;
      for (let x = 0; x < w; x++) {
        const p = (y * w + x) * 4;
        a0 += d[p]; a1 += d[p + 1]; a2 += d[p + 2];
        const q = (y + 1) * W1 + x + 1;
        S[0][q] = S[0][q - W1] + a0; S[1][q] = S[1][q - W1] + a1; S[2][q] = S[2][q - W1] + a2;
      }
    }
    return { x0, y0, w, h, W1, S };
  }
  function rectMean(I, ch, xa, ya, xb, yb) {
    xa = Math.max(0, Math.min(I.w, Math.round(xa - I.x0))); xb = Math.max(0, Math.min(I.w, Math.round(xb - I.x0)));
    ya = Math.max(0, Math.min(I.h, Math.round(ya - I.y0))); yb = Math.max(0, Math.min(I.h, Math.round(yb - I.y0)));
    const n = (xb - xa) * (yb - ya);
    if (n <= 0) return 0;
    const S = I.S[ch], W1 = I.W1;
    return (S[yb * W1 + xb] - S[ya * W1 + xb] - S[yb * W1 + xa] + S[ya * W1 + xa]) / n;
  }
  function classify(I, gm) {
    const g = THB.g, lo = THB.lo, hi = THB.hi, T = THB.T;
    const desc = new Float32Array(g * g * 3);
    const out = new Array(64), dist = new Float32Array(64);
    for (let r = 0; r < 8; r++) for (let c = 0; c < 8; c++) {
      const x0 = gm.ox + c * gm.cs + lo * gm.cs, y0 = gm.oy + r * gm.cs + lo * gm.cs, sz = (hi - lo) * gm.cs;
      let k = 0;
      for (let a = 0; a < g; a++) for (let b = 0; b < g; b++) {
        const ya = y0 + sz * a / g, yb = y0 + sz * (a + 1) / g, xa = x0 + sz * b / g, xb = x0 + sz * (b + 1) / g;
        desc[k++] = rectMean(I, 0, xa, ya, xb, yb); desc[k++] = rectMean(I, 1, xa, ya, xb, yb); desc[k++] = rectMean(I, 2, xa, ya, xb, yb);
      }
      let best = 1e18, bc = 7;
      for (const t of T) {
        let s = 0; const v = t.v;
        for (let i = 0; i < v.length; i++) { const e = desc[i] - v[i]; s += e * e; if (s >= best) break; }
        if (s < best) { best = s; bc = t.c; }
      }
      const d = Math.sqrt(best / desc.length);
      dist[r * 8 + c] = d;
      out[r * 8 + c] = d > THB.thr ? '?' : CH[bc];
    }
    return { b: out.join(''), dist };
  }
  THB.read = function (gm) {
    gm = gm || THB.geom;
    const pad = 2;
    const I = grabRegion(Math.floor(gm.ox - pad), Math.floor(gm.oy - pad), Math.ceil(8 * gm.cs + 2 * pad), Math.ceil(8 * gm.cs + 2 * pad));
    return classify(I, gm);
  };
  // geometry search around THB.geom: maximise how well the cells match templates (sum of min distances)
  THB.fit = function (span = 6, csSpan = 1.5) {
    const g0 = THB.geom;
    const I = grabRegion(Math.floor(g0.ox - span - 4), Math.floor(g0.oy - span - 4),
      Math.ceil(8 * (g0.cs + csSpan) + 2 * span + 8), Math.ceil(8 * (g0.cs + csSpan) + 2 * span + 8));
    let best = null;
    const score = gm => { const r = classify(I, gm); let s = 0; for (const d of r.dist) s += Math.min(d, 60); return s; };
    for (let cs = g0.cs - csSpan; cs <= g0.cs + csSpan + 1e-9; cs += 0.25)
      for (let dy = -span; dy <= span; dy += 1) for (let dx = -span; dx <= span; dx += 1) {
        const gm = { ox: g0.ox + dx, oy: g0.oy + dy, cs };
        const s = score(gm);
        if (!best || s < best.s) best = { s, gm };
      }
    // refine at half pixels
    const b = best.gm;
    for (let cs = b.cs - 0.2; cs <= b.cs + 0.2 + 1e-9; cs += 0.05)
      for (let dy = -1; dy <= 1; dy += 0.5) for (let dx = -1; dx <= 1; dx += 0.5) {
        const gm = { ox: b.ox + dx, oy: b.oy + dy, cs };
        const s = score(gm);
        if (s < best.s) best = { s, gm };
      }
    THB.geom = best.gm;
    return { geom: best.gm, meanDist: best.s / 64 };
  };
  function onFrame(now, meta) {
    if (!THB.running) return;
    const t = meta.mediaTime;
    if (t > THB.t1) { THB.stop(); return; }
    const r = THB.read();
    THB.frames++;
    const c = THB.cur;
    if (c && c.b === r.b) { c.t1 = t; c.n++; }
    else { if (c) THB.segs.push(c); THB.cur = { t0: t, t1: t, n: 1, b: r.b }; }
    THB.v.requestVideoFrameCallback(onFrame);
  }
  THB.run = async function (t0, t1, rate = 1) {
    const v = THB.v;
    v.pause();
    THB.t1 = t1;
    v.currentTime = t0;
    await new Promise(r => v.addEventListener('seeked', r, { once: true }));
    v.playbackRate = rate;
    v.muted = true;
    THB.running = true;
    v.requestVideoFrameCallback(onFrame);
    await v.play();
    return 'running';
  };
  THB.stop = function () {
    THB.running = false;
    THB.v.pause();
    if (THB.cur) { THB.segs.push(THB.cur); THB.cur = null; }
    return THB.segs.length;
  };
  // stable segments (>= minFrames frames, at most maxUnk '?' cells), merged when consecutive ones agree
  THB.stable = function (minFrames = 3, maxUnk = 0, from = 0) {
    const out = [];
    for (let i = from; i < THB.segs.length; i++) {
      const s = THB.segs[i];
      if (s.n < minFrames) continue;
      let u = 0; for (const ch of s.b) if (ch === '?') u++;
      if (u > maxUnk) continue;
      const last = out[out.length - 1];
      if (last && last.b === s.b) { last.t1 = s.t1; last.n += s.n; continue; }
      out.push({ t0: s.t0, t1: s.t1, n: s.n, b: s.b });
    }
    return out;
  };
  THB.lines = function (arr) {
    return arr.map(s => s.t0.toFixed(2) + ' ' + s.t1.toFixed(2) + ' ' + s.n + ' ' + s.b).join('\n');
  };
  // Seek-stepping scan (works in a hidden tab, where requestVideoFrameCallback never fires): one read per
  // `step` seconds into THB.samples[tag] as [t, board]; progress in THB.scanState; THB.scanAbort = true stops.
  // Export: THB.samples[tag].map(x => x[0].toFixed(2) + ' ' + x[1]).join('\n') -> tools/expert_replay.py.
  THB.scan = async function (t0, t1, step, tag) {
    // robust to ads: an ad can replace the <video> element (seeked never fires on the old one), so every
    // seek re-acquires the element, waits while an ad plays (the reader does not interact with the ad) and
    // times out after 3 s
    THB.scanState = { t0, t1, step, tag, done: false, n: 0, retries: 0, started: performance.now() };
    THB.samples = THB.samples || {};
    const out = THB.samples[tag] = THB.samples[tag] || [];
    for (let t = t0; t <= t1 + 1e-9; t += step) {
      if (THB.scanAbort) { THB.scanAbort = false; break; }
      let got = false;
      for (let k = 0; k < 30 && !got; k++) {
        const v = document.querySelector('video');
        if (document.querySelector('.ad-showing')) {
          await new Promise(r => setTimeout(r, 2000)); THB.scanState.retries++; continue;
        }
        THB.v = v; v.pause(); v.muted = true;
        const p = Promise.race([new Promise(r => v.addEventListener('seeked', () => r(true), { once: true })),
          new Promise(r => setTimeout(() => r(false), 3000))]);
        v.currentTime = t;
        got = await p;
        if (!got) THB.scanState.retries++;
      }
      const r = THB.read();
      out.push([Math.round(THB.v.currentTime * 1000) / 1000, r.b]);
      THB.scanState.n++;
      THB.scanState.t = t;
    }
    THB.scanState.done = true;
    THB.scanState.ms = performance.now() - THB.scanState.started;
  };
  // Self-training for a recording whose rendering differs from the sprites (scale, compression, effects):
  // at the given times, cells that match a template within `maxDist` add their class mean as a new
  // template. Lair recordings went from mean distance 12-27 to 3-6 on readable frames (0.4 development).
  THB.selftrain = async function (times, maxDist = 11) {
    const acc = {};
    for (const t of times) {
      const v = THB.v = document.querySelector('video');
      const p = new Promise(r => v.addEventListener('seeked', r, { once: true }));
      v.currentTime = t; await p;
      const gm = THB.geom, g = THB.g, lo = THB.lo, hi = THB.hi;
      const I = grabRegion(Math.floor(gm.ox - 2), Math.floor(gm.oy - 2), Math.ceil(8 * gm.cs + 4), Math.ceil(8 * gm.cs + 4));
      const r = classify(I, gm);
      for (let i = 0; i < 64; i++) {
        if (r.b[i] === '?' || r.dist[i] >= maxDist) continue;
        const rr = Math.floor(i / 8), cc = i % 8;
        const x0 = gm.ox + cc * gm.cs + lo * gm.cs, y0 = gm.oy + rr * gm.cs + lo * gm.cs, sz = (hi - lo) * gm.cs;
        const desc = [];
        for (let a = 0; a < g; a++) for (let b = 0; b < g; b++) {
          const ya = y0 + sz * a / g, yb = y0 + sz * (a + 1) / g, xa = x0 + sz * b / g, xb = x0 + sz * (b + 1) / g;
          desc.push(rectMean(I, 0, xa, ya, xb, yb), rectMean(I, 1, xa, ya, xb, yb), rectMean(I, 2, xa, ya, xb, yb));
        }
        (acc[r.b[i]] = acc[r.b[i]] || []).push(desc);
      }
    }
    const counts = {};
    for (const k in acc) {
      const L = acc[k]; counts[k] = L.length;
      THB.T.push({ c: CH.indexOf(k), v: Float32Array.from(L[0].map((_, j) => L.reduce((s, x) => s + x[j], 0) / L.length)) });
    }
    return counts;
  };
})();
