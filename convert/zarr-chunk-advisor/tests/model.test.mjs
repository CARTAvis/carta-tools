// This file is part of the CARTA Image Viewer: https://github.com/CARTAvis/carta-tools
// Copyright 2026- Academia Sinica Institute of Astronomy and Astrophysics (ASIAA),
// Associated Universities, Inc. (AUI) and the Inter-University Institute for Data Intensive Astronomy (IDIA)
// SPDX-License-Identifier: GPL-3.0-or-later

// Checks the cost model of zarr-chunk-advisor.html. Run with: node --test convert/zarr-chunk-advisor/tests/*.test.mjs
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import vm from "node:vm";

const html = readFileSync(new URL("../zarr-chunk-advisor.html", import.meta.url), "utf8");
const model = html.slice(html.indexOf("// model:begin"), html.indexOf("// model:end"));
const m = vm.runInNewContext(
  `${model}
  let S = {};
  ({ use: (raw) => { S = parseInputs(raw); return S; }, MiB, KiB,
     pow2, exp1d, range1d, hitMin1d, cost, evaluate, fitsModel, chooseShard, parseInputs, candidates, fromQuery, toQuery, ids })`,
  { URLSearchParams }, // the browser gives the page this; a new context does not have it
);

// The form's default values, as the page reads them. The test "the defaults match the form" keeps them in step.
const DEFAULTS = {
  nx: "2048", ny: "2048", nz: "80000", dtype: "4", region: "1", wxy: "1", wz: "1", minimax: false, square: false,
  lat: "1", bw: "1000", threads: "8", sf: "1.5", cmin: "1", cmax: "8", starget: "1024", fseek: "0.1", fblock: "4",
};
const use = (over = {}) => m.use({ ...DEFAULTS, ...Object.fromEntries(Object.entries(over).map(([k, v]) => [k, typeof v === "number" ? String(v) : v])) });

// Chunk columns that a w-wide window starting at s touches along an axis of n pixels in chunks of c.
const touched = (s, w, c) => Math.floor((s + w - 1) / c) - Math.floor(s / c) + 1;

test("range1d gives the fewest and most chunks over every placement in the axis", () => {
  for (const n of [1, 4, 9, 10, 16, 37, 100]) {
    for (const c of m.pow2(n)) {
      for (let w = 1; w <= n + 2; w++) {
        const counts = [];
        for (let s = 0; s + Math.min(w, n) <= n; s++) counts.push(touched(s, Math.min(w, n), c));
        assert.deepEqual([...m.range1d(w, c, n)], [Math.min(...counts), Math.max(...counts)], `n=${n} c=${c} w=${w}`);
      }
    }
  }
});

test("exp1d and hitMin1d match every start offset within a chunk", () => {
  for (const c of [1, 2, 3, 8, 32, 100]) {
    for (let w = 1; w <= 3 * c + 1; w++) {
      const n = 10 * c + w; // long enough that no placement reaches the edge
      const counts = Array.from({ length: c }, (_, s) => touched(s, w, c));
      const mean = counts.reduce((a, b) => a + b) / c;
      assert.ok(Math.abs(m.exp1d(w, c, n) - mean) < 1e-9, `exp1d c=${c} w=${w}`);
      const r = m.range1d(w, c, n);
      const share = counts.filter((k) => k === r[0]).length / c;
      assert.ok(Math.abs(m.hitMin1d(w, c, r) - share) < 1e-9, `hitMin1d c=${c} w=${w}`);
    }
  }
});

test("exp1d counts every chunk of a region as wide as the axis, and no more chunks than the axis has", () => {
  assert.equal(m.exp1d(100, 32, 100), 4);
  assert.equal(m.exp1d(150, 32, 100), 4);
  assert.equal(m.exp1d(90, 64, 100), 2);
  assert.equal(m.exp1d(1, 64, 1024), 1);
  assert.equal(m.exp1d(2, 64, 1024), 65 / 64);
});

test("a FITS z-profile never reads more than the file holds", () => {
  for (const [nx, ny] of [[1, 1], [8, 8], [100, 20], [128, 128], [512, 512], [2048, 2048], [4096, 100]]) {
    for (const fblock of [0.5, 4, 64]) {
      for (const region of [1, 2, 31, 32, 33, 64, nx - 1, nx, nx + 10]) {
        if (region < 1) continue;
        const S = use({ nx, ny, nz: 100, region, fblock });
        const F = m.fitsModel();
        assert.ok(F.bs <= S.nz * F.pb, `${nx}x${ny} region=${region} fblock=${fblock}: ${F.bs} > ${S.nz * F.pb}`);
        assert.ok(Number.isFinite(F.ts) && F.ts > 0);
      }
    }
  }
});

test("a FITS z-profile reads whole rows once a row's read reaches the next row", () => {
  // 512 x 512 float32 rows are 2 KiB apart, so a 64 KiB read covers 32 rows.
  const read = (region) => (use({ nx: 512, ny: 512, nz: 1000, region, fblock: 64 }), m.fitsModel().bs / m.MiB);
  assert.equal(read(32), 62.5);
  assert.equal(read(33), 125);
  assert.equal(read(64), 125);
  // One pixel short of the full width costs the same as the full width.
  const time = (region) => (use({ nz: 100, region }), m.fitsModel().ts);
  assert.ok(Math.abs(time(2047) - time(2048)) < 0.01);
});

test("shards are whole numbers of chunks and stay within the shard size when a chunk fits", () => {
  for (const shape of [[2048, 2048, 80000], [512, 512, 1000], [4096, 100, 1000], [100, 20, 10], [1000, 1000, 7]]) {
    for (const starget of [1, 64, 1024]) {
      const S = use({ nx: shape[0], ny: shape[1], nz: shape[2], starget });
      const list = m.candidates();
      assert.ok(list.length > 0, `no candidate for ${shape}`);
      for (const r of list) {
        const sh = m.chooseShard(r.c);
        sh.forEach((len, i) => assert.equal(len % r.c[i], 0, `shard ${sh} chunk ${r.c}`));
        const bytes = sh[0] * sh[1] * sh[2] * S.item;
        assert.ok(bytes <= Math.max(S.starget, r.cb), `shard ${sh} is ${bytes} B`);
      }
    }
  }
});

test("candidates stay in the size window and square chunks stay within the shorter axis", () => {
  for (const square of [false, true]) {
    for (const shape of [[2048, 2048, 80000], [4096, 100, 1000], [100, 20, 10], [128, 128, 1]]) {
      const S = use({ nx: shape[0], ny: shape[1], nz: shape[2], square });
      const list = m.candidates();
      assert.ok(list.length > 0, `no candidate for ${shape}`);
      for (const r of list) {
        const [cx, cy, cz] = r.c;
        assert.ok(cx <= S.nx && cy <= S.ny && cz <= S.nz, `chunk ${r.c} in ${shape}`);
        const whole = cx === S.nx && cy === S.ny && cz === S.nz;
        if (square && !whole) assert.equal(cx, cy);
        assert.ok((r.cb >= S.cmin && r.cb <= S.cmax) || (whole && list.length === 1), `chunk ${r.c} is ${r.cb} B`);
      }
      for (let i = 1; i < list.length; i++) assert.ok(list[i - 1].score <= list[i].score);
    }
  }
});

test("a cube smaller than the size window is one chunk, and a reversed window has no candidate", () => {
  const chunks = () => JSON.stringify(m.candidates().map((r) => r.c));
  use({ nx: 128, ny: 128, nz: 1 });
  assert.equal(chunks(), "[[128,128,1]]");
  use({ nx: 100, ny: 20, nz: 10, square: true });
  assert.equal(chunks(), "[[100,20,10]]");
  use({ nx: 1024, ny: 1024, nz: 1, cmin: 8, cmax: 1 });
  assert.equal(m.candidates().length, 0);
});

test("odd inputs give finite numbers", () => {
  const odd = ["", "0", "-1", "abc", "1e400", "-1e400", "0.5"];
  for (const value of odd) {
    for (const field of Object.keys(DEFAULTS)) {
      if (typeof DEFAULTS[field] !== "string") continue;
      const S = use({ [field]: value });
      for (const [k, v] of Object.entries(S)) if (typeof v === "number") assert.ok(Number.isFinite(v), `${field}=${value}: ${k}=${v}`);
      const F = m.fitsModel();
      assert.ok(Number.isFinite(F.ts) && Number.isFinite(F.bs), `${field}=${value}: FITS`);
      for (const r of m.candidates().slice(0, 20)) {
        for (const k of ["tp", "ts", "tsMin", "tsMax", "pIn", "score"]) assert.ok(Number.isFinite(r[k]), `${field}=${value}: ${k}=${r[k]}`);
      }
    }
  }
});

const close = (actual, expected, what) => assert.ok(Math.abs(actual - expected) < 1e-12 * Math.max(1, Math.abs(expected)), `${what}: ${actual} != ${expected}`);

test("the defaults match the form", () => {
  const form = Object.fromEntries([...html.matchAll(/<input id="(\w+)" type="number"[^>]*value="([^"]*)"/g)].map((x) => [x[1], x[2]]));
  for (const [k, v] of Object.entries(form)) assert.equal(DEFAULTS[k], v, k);
  assert.equal(Object.keys(form).length + 3, Object.keys(DEFAULTS).length); // plus dtype, minimax and square
  assert.match(html, /<option value="4" selected>/);
});

// A 1024^3 float32 cube in 64^3 chunks of 1 MiB, at 1 ms per chunk, 1000 MiB/s and 8 threads.
const CUBE = { nx: 1024, ny: 1024, nz: 1024, lat: 1, bw: 1000, threads: 8, sf: 1 };

test("a plane and a one-pixel z-profile cost latency per round of threads plus bytes over bandwidth", () => {
  use(CUBE);
  const r = m.evaluate(64, 64, 64);
  assert.equal(r.cb, m.MiB);
  assert.equal(r.np, 256); // 16 x 16 chunks
  close(r.tp, 32 * 0.001 + 256 / 1000, "plane time"); // 32 rounds of 8 reads, 256 MiB
  assert.equal(r.ns, 16); // one chunk column, 16 chunks deep
  close(r.ts, 2 * 0.001 + 16 / 1000, "z-profile time");
  assert.deepEqual([r.nsMin, r.nsMax, r.pIn], [16, 16, 1]);
  close(r.score, r.tp + r.ts, "score");
});

test("a partial chunk at the edge still counts, and the data type sets the chunk size", () => {
  use({ ...CUBE, nx: 1000, ny: 1000, dtype: "8" });
  const r = m.evaluate(64, 64, 64);
  assert.equal(r.np, 256); // 1000 / 64 rounds up to 16 chunks along x and y
  assert.equal(r.cb, 2 * m.MiB);
});

test("the spectrum factor scales the bytes of a spectrum, not its latency or a plane", () => {
  use({ ...CUBE, sf: 2 });
  const r = m.evaluate(64, 64, 64);
  close(r.tp, 32 * 0.001 + 256 / 1000, "plane time");
  close(r.ts, 2 * 0.001 + (2 * 16) / 1000, "z-profile time");
  close(r.tsMax, 2 * 0.001 + (2 * 16) / 1000, "slowest placement");
  assert.equal(use({ sf: "" }).sf, 1.5);
  assert.equal(use({ sf: "0" }).sf, 1.5);
});

test("a two-pixel region averages over its placements", () => {
  use({ ...CUBE, region: 2 });
  const r = m.evaluate(64, 64, 64);
  close(r.ns, (65 / 64) ** 2 * 16, "average chunks");
  close(r.ts, 3 * 0.001 + r.ns / 1000, "z-profile time"); // 16.5 chunks take 3 rounds
  assert.deepEqual([r.nsMin, r.nsMax], [16, 64]);
  close(r.pIn, (63 / 64) ** 2, "share at the minimum");
  close(r.tsMax, 8 * 0.001 + 64 / 1000, "slowest placement");
});

test("the score weighs the two reads, or takes the slower one", () => {
  use({ ...CUBE, wxy: 2, wz: 0.5 });
  let r = m.evaluate(64, 64, 64);
  close(r.score, 2 * r.tp + 0.5 * r.ts, "weighted");
  use({ ...CUBE, minimax: true });
  r = m.evaluate(64, 64, 64);
  close(r.score, Math.max(r.tp, r.ts), "minimax");
  assert.deepEqual([use({ wxy: 0, wz: 0 }).wxy, use({ wxy: 0, wz: 0 }).wz], [1, 1]);
});

test("the defaults recommend a known chunk and shard", () => {
  use();
  const best = m.candidates()[0];
  assert.equal(JSON.stringify([best.c, m.chooseShard(best.c)]), "[[64,64,64],[256,128,8192]]");
});

test("a shard grows until another doubling would pass the shard size or the image", () => {
  use({ ...CUBE });
  assert.equal(JSON.stringify(m.chooseShard([64, 64, 64])), "[1024,512,512]");
  for (const shape of [[2048, 2048, 80000], [512, 512, 1000], [4096, 100, 1000], [1000, 1000, 7]]) {
    for (const starget of [1, 64, 1024]) {
      const S = use({ nx: shape[0], ny: shape[1], nz: shape[2], starget });
      for (const r of m.candidates()) {
        const sh = m.chooseShard(r.c);
        const d = [S.nx, S.ny, S.nz];
        sh.forEach((len, i) => {
          const cap = Math.ceil(d[i] / r.c[i]) * r.c[i];
          assert.ok(len <= cap, `shard ${sh} passes the image along axis ${i}`);
          const grown = sh.map((x, j) => (j === i ? Math.min(2 * x, cap) : x));
          const full = grown[i] === len || grown[0] * grown[1] * grown[2] * S.item > S.starget;
          assert.ok(full, `shard ${sh} for chunk ${r.c} could still grow along axis ${i}`);
        });
      }
    }
  }
});

test("a FITS plane is one read, and a narrow z-profile reads each row of the region", () => {
  // 2048 x 2048 float32 rows are 8 KiB apart, more than the 4 KiB minimum read.
  use({ nz: 100, region: 4 });
  const F = m.fitsModel();
  close(F.tp, 0.0001 + 16 / 1000, "plane time");
  assert.deepEqual([F.per, F.n, F.each], [4, 400, 4096]);
  close(F.ts, Math.ceil(400 / 8) * 0.0001 + (400 * 4096) / m.MiB / 1000, "z-profile time");
  // 100 x 100 float32 rows are 400 B apart, so one 512 B read covers both rows of a 2-pixel region.
  use({ nx: 100, ny: 100, nz: 10, region: 2, fblock: 0.5 });
  const R = m.fitsModel();
  assert.deepEqual([R.per, R.n, R.each, R.bs], [1, 10, 512, 5120]);
  // float16 has no FITS type, so the file holds it as float32.
  use({ nx: 10, ny: 10, nz: 10, dtype: "2.f" });
  const H = m.fitsModel();
  assert.deepEqual([H.fi, H.bitpix, H.size], [4, -32, 2880 + Math.ceil(4000 / 2880) * 2880]);
});

test("candidates keep the xy shape near the image's aspect ratio, and the fallback needs a cube below the window", () => {
  const S = use({ nx: 4096, ny: 100, nz: 1000 });
  for (const r of m.candidates()) {
    const ratio = r.c[0] / r.c[1] / (S.nx / S.ny);
    assert.ok(ratio >= 0.25 && ratio <= 4, `chunk ${r.c}`);
  }
  use({ cmin: 0.01, cmax: 0.02 }); // 2048 x 2048 x 80000 has no chunk this small with these shapes
  assert.ok(m.candidates().every((r) => r.cb <= 0.02 * m.MiB));
  use({ nx: 64, ny: 64, nz: 64, cmax: 0.5 }); // 1 MiB cube, above the window
  assert.ok(m.candidates().every((r) => r.cb <= 0.5 * m.MiB));
});

test("size fields keep zero for the minimum and fall back otherwise", () => {
  assert.equal(use({ cmin: 0 }).cmin, 0);
  assert.equal(use({ cmin: -1 }).cmin, 1 * m.MiB);
  assert.equal(use({ cmax: 0 }).cmax, 8 * m.MiB);
  assert.equal(use({ starget: "" }).starget, 1024 * m.MiB);
  assert.equal(use({ dtype: "constructor" }).item, 4);
});

test("a link fills the fields it names, and ignores names it does not know", () => {
  const raw = m.fromQuery("?lat=0.63&bw=2300&threads=4&dtype=float64&square=1&minimax=0&colour=red");
  assert.equal(JSON.stringify(raw), '{"dtype":"8","minimax":false,"square":true,"lat":"0.63","bw":"2300","threads":"4"}');
  assert.equal(m.fromQuery("?dtype=8").dtype, "8");
  assert.equal("dtype" in m.fromQuery("?dtype=complex64"), false);
});

test("a link written from the form reads back the same values", () => {
  const raw = { ...DEFAULTS, dtype: "2.f", square: true, lat: "0.03" };
  const query = m.toQuery(raw);
  assert.match(query, /dtype=float16/);
  assert.equal(JSON.stringify(m.fromQuery(query)), JSON.stringify(Object.fromEntries(m.ids.map((id) => [id, raw[id]]))));
});
