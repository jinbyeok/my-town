#!/usr/bin/env node
// 브이월드 3차원 지형(DEM) 15레벨 타일을 받습니다 (ADR-0032).
// 이용약관은 승낙 없는 저장을 막습니다. 운영기관의 승낙을 받은 운영자만 씁니다 (자료 대장 vworld-3d-dem).
//
//   node tools/fetch-vworld-dem.mjs --city regions/_cities/seongnam.json   시 전체 (경계를 받은 동)
//   node tools/fetch-vworld-dem.mjs regions/<지역 ID> [...]                 동을 골라서
//
// 먼저 tools/fetch-vworld.mjs 로 동 경계를 받아야 합니다. 인증키는 .env.local 의 VWORLD_KEY·VWORLD_DOMAIN 을 쓰고
// 인증키와 3D 키는 파일·화면 어디에도 남기지 않습니다.
// 결과: data/raw/_shared/vworld-dem/15_<IDX>_<IDY>.bin (65×65 float32, 북쪽 행 먼저)과 manifest.json.
//       다시 실행하면 받은 타일과 '자료 없음'으로 확인한 칸은 건너뛰고 이어서 받습니다.

import { existsSync, mkdirSync, readFileSync, readdirSync, writeFileSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { regionRawDirById } from './region-paths.mjs';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
export const LEVEL = 15;
export const TILE_DEG = 36 / 2 ** LEVEL;
const TILE_BYTES = 65 * 65 * 4;
const MARGIN_M = 260; // 동 경계 밖으로 더 받는 폭: 경계 칸·법선과 지면 그림이 쓰는 범위보다 넓게
const WORKERS = Number(process.env.VWORLD_DEM_WORKERS ?? 3);
const PAUSE_MS = Number(process.env.VWORLD_PAUSE_MS ?? 80);
const TIMEOUT_MS = 30000;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

/** GeoJSON(경위도) 다각형들의 고리 목록 */
export function ringsOf(geojson) {
  return geojson.features.flatMap(({ geometry: g }) =>
    g.type === 'Polygon' ? [g.coordinates] : g.type === 'MultiPolygon' ? g.coordinates : []).flat();
}

/** 고리들에서 marginM 안에 걸치는 타일 'i_j' 집합 (가장자리는 넉넉하게) */
export function tilesFor(rings, marginM = MARGIN_M) {
  const out = new Set();
  const col = (lon) => Math.floor((lon + 180) / TILE_DEG);
  const row = (lat) => Math.floor((lat + 90) / TILE_DEG);
  const add = (w, s, e, n) => {
    for (let i = col(w); i <= col(e); i++) for (let j = row(s); j <= row(n); j++) out.add(`${i}_${j}`);
  };
  const edges = rings.flatMap((r) => r.slice(1).map((q, k) => [r[k], q]));
  for (const [[ax, ay], [bx, by]] of edges) { // 둘레: 타일 반 칸마다 찍어 margin 만큼 넓힌다
    const n = Math.max(1, Math.ceil(Math.max(Math.abs(bx - ax), Math.abs(by - ay)) / (TILE_DEG / 2)));
    for (let k = 0; k <= n; k++) {
      const x = ax + ((bx - ax) * k) / n;
      const y = ay + ((by - ay) * k) / n;
      const dy = marginM / 110900;
      const dx = marginM / (111320 * Math.cos((y * Math.PI) / 180));
      add(x - dx, y - dy, x + dx, y + dy);
    }
  }
  const ys = edges.flatMap(([a, b]) => [a[1], b[1]]);
  for (let j = row(Math.min(...ys)); j <= row(Math.max(...ys)); j++) { // 안쪽: 줄마다 교차점 사이
    const y = (j + 0.5) * TILE_DEG - 90;
    const xs = edges.filter(([a, b]) => a[1] > y !== b[1] > y)
      .map(([a, b]) => a[0] + ((y - a[1]) / (b[1] - a[1])) * (b[0] - a[0])).sort((p, q) => p - q);
    for (let k = 0; k + 1 < xs.length; k += 2) add(xs[k], y, xs[k + 1], y);
  }
  return out;
}

/** 타일 묶음의 지문: 이름순 '<이름>=<sha256>\n' 의 sha256. 파이프라인 vworlddem.py 의 tiles_digest 와 같은 규칙 */
export function tilesDigest(entries) {
  const h = createHash('sha256');
  for (const [name, sha] of [...entries].sort(([a], [b]) => (a < b ? -1 : 1))) h.update(`${name}=${sha}\n`);
  return h.digest('hex');
}

function loadEnv(path) {
  if (!existsSync(path)) return;
  for (const line of readFileSync(path, 'utf8').split(/\r?\n/)) {
    const m = line.match(/^\s*([A-Z0-9_]+)\s*=\s*(.*?)\s*$/);
    if (m && process.env[m[1]] === undefined) process.env[m[1]] = m[2].replace(/^["']|["']$/g, '');
  }
}

async function get(url, what) {
  for (let k = 0; k < 5; k++) {
    await sleep(k ? 5000 * 2 ** k : PAUSE_MS);
    try {
      const res = await fetch(url, { headers: { Referer: process.env.VWORLD_DOMAIN || 'http://localhost' }, signal: AbortSignal.timeout(TIMEOUT_MS) });
      if (res.ok) return Buffer.from(await res.arrayBuffer());
      if (res.status < 500) throw Object.assign(new Error(`${what}: HTTP ${res.status}`), { fatal: true });
    } catch (err) {
      if (err.fatal) throw err;
    }
  }
  throw new Error(`${what}: 응답이 없습니다. 나중에 다시 실행하면 이어서 받습니다.`);
}

async function main(argv) {
  loadEnv(join(ROOT, '.env.local'));
  if (!process.env.VWORLD_KEY) throw new Error('.env.local 에 VWORLD_KEY 가 없습니다.');
  let ids;
  if (argv[0] === '--city' && argv[1]) {
    const city = JSON.parse(readFileSync(resolve(ROOT, argv[1]), 'utf8'));
    ids = readdirSync(join(ROOT, 'regions')).filter((d) => existsSync(join(ROOT, 'regions', d, 'region.json'))
      && String(JSON.parse(readFileSync(join(ROOT, 'regions', d, 'region.json'), 'utf8')).code ?? '').startsWith(city.codePrefix));
  } else ids = argv.map((a) => a.replace(/[\\/]+$/, '').split(/[\\/]/).pop());
  if (!ids.length) throw new Error('쓰는 법: node tools/fetch-vworld-dem.mjs --city regions/_cities/<시>.json | regions/<지역 ID>');

  const need = new Set();
  for (const id of ids) {
    const p = join(regionRawDirById(ROOT, id), 'vworld', 'boundary.geojson');
    for (const t of tilesFor(ringsOf(JSON.parse(readFileSync(p, 'utf8'))))) need.add(t);
  }
  const out = join(ROOT, 'data', 'raw', '_shared', 'vworld-dem');
  mkdirSync(out, { recursive: true });
  const mf = join(out, 'manifest.json');
  const state = join(out, 'missing.json'); // 이어 받기용 (Git 에 올리지 않음)
  const missing = new Set(existsSync(state) ? JSON.parse(readFileSync(state, 'utf8')) : existsSync(mf) ? JSON.parse(readFileSync(mf, 'utf8')).missing : []);
  const todo = [...need].sort().filter((t) => !missing.has(t) && !existsSync(join(out, `${LEVEL}_${t}.bin`)));
  console.log(`동 ${ids.length}개 · 타일 ${need.size}개 · 받을 것 ${todo.length}개`);

  const { apiKey } = JSON.parse(await get(`https://map.vworld.kr/dtkmap/selectApiKeyJson.do?${new URLSearchParams({ apiKey: process.env.VWORLD_KEY, output: 'json' })}`, '3D 키'));
  if (!apiKey) throw new Error('3D 키를 받지 못했습니다.');
  let done = 0;
  let stop = null;
  await Promise.all(Array.from({ length: WORKERS }, async () => {
    while (todo.length && !stop) {
      const t = todo.shift();
      const [i, j] = t.split('_');
      try {
        const b = await get(`https://xdworld.vworld.kr/XDServer/3DData?${new URLSearchParams({ Version: '2.0.0.0', Request: 'GetLayer', Layer: 'dem', Level: LEVEL, IDX: i, IDY: j, Key: apiKey })}`, `타일 ${t}`);
        if (b.length === TILE_BYTES) writeFileSync(join(out, `${LEVEL}_${t}.bin`), b);
        else if (b.includes('ERROR_SERVICE_FILE_NOTTHING')) missing.add(t);
        else throw new Error(`타일 ${t}: 예상 밖 응답 (${b.length} 바이트) ${/code="(\w+)"/.exec(b.toString('latin1'))?.[1] ?? ''}`);
      } catch (err) {
        stop = err;
      }
      if (++done % 500 === 0) {
        writeFileSync(state, JSON.stringify([...missing].sort()));
        console.log(`${done}개 확인 · 남은 것 ${todo.length}개`);
      }
    }
  }));
  writeFileSync(state, JSON.stringify([...missing].sort()));
  if (stop) throw stop;

  const names = readdirSync(out).filter((n) => n.endsWith('.bin'));
  const entries = names.map((n) => [n, createHash('sha256').update(readFileSync(join(out, n))).digest('hex')]);
  writeFileSync(mf, `${JSON.stringify({
    source: 'vworld-3d-dem', layer: 'dem', level: LEVEL, tileDegrees: TILE_DEG, grid: [65, 65], format: 'float32 little-endian, 북쪽 행 먼저',
    fetchedAt: new Date().toISOString().slice(0, 10), regions: ids.sort(), marginM: MARGIN_M,
    tiles: names.length, digest: tilesDigest(entries), missing: [...missing].sort(),
  }, null, 1)}\n`);
  console.log(`받은 타일 ${names.length}개 · 자료 없는 칸 ${missing.size}개 → ${mf}`);
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main(process.argv.slice(2)).catch((err) => {
    console.error(err.message);
    process.exit(1);
  });
}
