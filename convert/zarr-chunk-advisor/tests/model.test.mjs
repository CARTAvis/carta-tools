// This file is part of the CARTA Image Viewer: https://github.com/CARTAvis/carta-tools
// Copyright 2026- Academia Sinica Institute of Astronomy and Astrophysics (ASIAA),
// Associated Universities, Inc. (AUI) and the Inter-University Institute for Data Intensive Astronomy (IDIA)
// SPDX-License-Identifier: GPL-3.0-or-later

// Checks the cost model of zarr-chunk-advisor.html. Run with: node --test convert/zarr-chunk-advisor/tests/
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
     pow2, exp1d, range1d, hitMin1d, evaluate, fitsModel, chooseShard, parseInputs, candidates })`,
);

// The form's default values, as the page reads them.
const DEFAULTS = {
  nx: "2048", ny: "2048", nz: "80000", dtype: "4", region: "1", wxy: "1", wz: "1", minimax: false, square: false,
  lat: "1", bw: "1000", threads: "8", cmin: "0.25", cmax: "8", starget: "1024", fseek: "0.1", fblock: "4",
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
