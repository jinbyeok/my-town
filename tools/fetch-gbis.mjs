#!/usr/bin/env node
// 경기버스정보(GBIS) '경기도_정류소 조회'의 주변정류소 목록조회로 제작 대상 동의 버스 정류소 위치를 받습니다 (ADR-0020).
// 사용자 PC에서 실행합니다(에이전트 작업 환경에서는 인증키로 국내 API를 호출하지 않음).
//
//   node tools/fetch-gbis.mjs --region seongnam-bundang-gumi   구미동을 덮는 칸
//   node tools/fetch-gbis.mjs --region gumi,jeongja            여러 동 (regions/ 의 ID, 앞의 '시-구-' 는 줄여도 됨)
//   node tools/fetch-gbis.mjs --all-regions                    브이월드 경계를 받아 둔 모든 동
//       --refresh   이미 받은 칸도 다시 받기 (자료를 새로 고칠 때)
//
// 이 API는 좌표(WGS84) 반경 500 m 안의 정류소만 주고 지역으로 거르는 변수가 없습니다. 그래서 경위도를
// 1/160° × 1/200° (성남에서 약 552 × 556 m) 칸으로 나누고, 동 경계와 겹치는 칸마다 칸 중심에서 한 번 조회합니다.
// 칸 모서리에서 중심까지 약 391 m라 칸 전체가 조회 반경 안에 듭니다. 칸은 전역 격자라 이웃 동이 함께 씁니다
// (이미 받은 칸은 다시 부르지 않음). 화면을 열 때 API를 부르지 않습니다(인증키 보호, SE-05).
//
// 인증키는 저장소 루트의 .env.local 에 둡니다(저장소에 올라가지 않음).
//   DATA_GYEONGGI_BUS_STOP_KEY=공공데이터포털에서 '경기도_정류소 조회'를 활용신청해 받은 인증키
//   (없으면 DATA_GO_KR_KEY 를 씁니다 — 공공데이터포털 일반 인증키는 계정에 하나라 값이 같습니다)
//
// 결과: data/raw/_shared/gbis/stations/cells/<i>_<j>.json.gz (응답 본문 그대로), manifest.json (칸별 해시·건수·받은 날,
//       동별 칸 목록). 제작 파이프라인은 자기 동의 칸을 모두 받은 동에만 정류소를 놓습니다.
// 인증키는 어떤 파일에도 기록하지 않습니다.

import { readFileSync, writeFileSync, mkdirSync, existsSync, renameSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { gunzipSync, gzipSync } from 'node:zlib';
import { join, dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { FatalError, allRegionIds, localDate, normalizeKey, resolveRegions } from './fetch-safetydata.mjs';

export { FatalError };

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
export const OUT_DIR = 'data/raw/_shared/gbis/stations';
export const SOURCE_ID = 'gg-bus-stations';
export const API = 'busstationservice/v2/getBusStationAroundListv2';
// GBIS_API_BASE는 시험용 모의 서버를 가리킬 때만 씁니다.
const BASE = process.env.GBIS_API_BASE || 'https://apis.data.go.kr/6410000';
const PAUSE_MS = Number(process.env.GBIS_PAUSE_MS ?? 200); // 서버 부담을 줄이려고 요청 사이에 쉰다
const TIMEOUT_MS = Number(process.env.GBIS_TIMEOUT_MS ?? 30000);
const BACKOFF_S = [5, 15, 30, 60, 120];
const FORMAT = 1;
const SAVE_EVERY = 20; // 이만큼 칸을 받을 때마다 manifest 를 쓴다 (중간에 멈춰도 받은 칸을 잃지 않게)

/** 조회 격자: 경도 1°를 160칸, 위도 1°를 200칸으로. 조회 반경은 API가 정한 500 m (2026-12-08 응답의 최대 거리 499 m로 확인). */
export const GRID = { lonCellsPerDeg: 160, latCellsPerDeg: 200, radiusM: 500 };
// 칸이 조회 반경보다 이만큼 안쪽이어야 한다 (API의 거리 계산이 조금 달라도 칸 모서리가 빠지지 않게)
const COVER_MARGIN_M = 50;
// 반경 끝까지 오지 않았는데 정류소가 이보다 많으면 API가 건수를 잘랐을 수 있다고 보고 알린다 (지금까지 본 최대는 27곳·494 m)
const SUSPECT_COUNT = 40;
// 동 경계에서 이만큼 바깥까지 칸을 고른다 (약 30 m — 경계선 위 정류소)
const EDGE_DEG = 0.0003;

// 공공데이터포털 관문이 주는 오류 (returnReasonCode). 다시 시도해도 소용없다.
const GATEWAY_FATAL = {
  20: '서비스 접근이 거부되었습니다 (활용신청 승인 여부를 확인해 주세요)',
  22: '오늘 호출 한도를 넘었습니다 (내일 같은 명령으로 이어 받거나 포털에서 트래픽 증가를 신청해 주세요)',
  30: "등록되지 않은 인증키입니다 (공공데이터포털에서 '경기도_정류소 조회'를 활용신청했는지 확인해 주세요)",
  31: '기한이 끝난 인증키입니다',
  32: '등록되지 않은 IP입니다',
};
// 경기버스정보가 주는 결과 코드 (msgHeader.resultCode). 0 정상, 4 결과 없음(빈 칸)은 오류가 아니다.
const GBIS_FATAL = {
  2: '필수 요청 변수가 없습니다',
  3: '요청 변수가 잘못되었습니다',
  5: '인증키가 없습니다',
  6: '등록되지 않은 인증키입니다',
  7: '사용이 중지된 인증키입니다',
  8: '요청 제한 횟수를 넘었습니다 (내일 같은 명령으로 이어 받습니다)',
  20: '잘못된 위치로 요청했습니다',
};

function loadEnv(path) {
  if (!existsSync(path)) return;
  for (const line of readFileSync(path, 'utf8').split(/\r?\n/)) {
    const m = line.match(/^\s*([A-Z0-9_]+)\s*=\s*(.*?)\s*$/);
    if (m && !line.trim().startsWith('#') && process.env[m[1]] === undefined) {
      process.env[m[1]] = m[2].replace(/^["']|["']$/g, '');
    }
  }
}

const sha256 = (buf) => createHash('sha256').update(buf).digest('hex');
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
export const cellName = (i, j) => `${i}_${j}`;
const cellFile = (name) => `cells/${name}.json.gz`;

/** 칸의 경위도 범위 [minLon, minLat, maxLon, maxLat] */
export function cellRect(i, j) {
  return [i / GRID.lonCellsPerDeg, j / GRID.latCellsPerDeg, (i + 1) / GRID.lonCellsPerDeg, (j + 1) / GRID.latCellsPerDeg];
}

/** 칸 중심 [경도, 위도] — 조회하는 자리 */
export function cellCenter(i, j) {
  return [(i + 0.5) / GRID.lonCellsPerDeg, (j + 0.5) / GRID.latCellsPerDeg];
}

/** 칸 모서리에서 중심까지 거리 (m, 구면 근사). 조회 반경보다 작아야 칸 전체가 조회에 든다. */
export function cellCoverM(lat) {
  const dx = (0.5 / GRID.lonCellsPerDeg) * 111320 * Math.cos((lat * Math.PI) / 180);
  const dy = (0.5 / GRID.latCellsPerDeg) * 110574;
  return Math.hypot(dx, dy);
}

function pointInRing(x, y, ring) {
  let inside = false;
  for (let a = 0, b = ring.length - 1; a < ring.length; b = a++) {
    const [xa, ya] = ring[a];
    const [xb, yb] = ring[b];
    if ((ya > y) !== (yb > y) && x < ((xb - xa) * (y - ya)) / (yb - ya) + xa) inside = !inside;
  }
  return inside;
}

/** 선분이 사각형에 닿는지 (Liang–Barsky) */
function segmentTouchesRect([x0, y0], [x1, y1], [minx, miny, maxx, maxy]) {
  let t0 = 0;
  let t1 = 1;
  const dx = x1 - x0;
  const dy = y1 - y0;
  for (const [p, q] of [[-dx, x0 - minx], [dx, maxx - x0], [-dy, y0 - miny], [dy, maxy - y0]]) {
    if (p === 0) {
      if (q < 0) return false;
    } else {
      const r = q / p;
      if (p < 0) {
        if (r > t1) return false;
        if (r > t0) t0 = r;
      } else {
        if (r < t0) return false;
        if (r < t1) t1 = r;
      }
    }
  }
  return true;
}

const ringTouchesRect = (ring, rect) => ring.some((p, k) => segmentTouchesRect(ring[(k || ring.length) - 1], p, rect));

/** 사각형이 다각형(바깥 고리 + 구멍)과 겹치는지 */
export function rectIntersectsPolygon(rect, rings) {
  const [outer, ...holes] = rings;
  if (ringTouchesRect(outer, rect)) return true;
  const cx = (rect[0] + rect[2]) / 2;
  const cy = (rect[1] + rect[3]) / 2;
  if (!pointInRing(cx, cy, outer)) return false;
  // 바깥 고리 안에 통째로 든 사각형: 구멍 하나에 통째로 들어 있을 때만 겹치지 않는다
  return !holes.some((h) => pointInRing(cx, cy, h) && !ringTouchesRect(h, rect));
}

/** GeoJSON Polygon·MultiPolygon(EPSG:4326)과 겹치는 칸 이름 목록 (정렬됨) */
export function cellsForGeometry(geometry) {
  const polygons = geometry?.type === 'Polygon' ? [geometry.coordinates]
    : geometry?.type === 'MultiPolygon' ? geometry.coordinates : null;
  if (!polygons?.length) throw new FatalError(`동 경계가 면이 아닙니다: ${geometry?.type ?? '(없음)'}`);
  const out = new Set();
  for (const rings of polygons) {
    const xs = rings[0].map((p) => p[0]);
    const ys = rings[0].map((p) => p[1]);
    const lat = (Math.min(...ys) + Math.max(...ys)) / 2;
    if (cellCoverM(lat) > GRID.radiusM - COVER_MARGIN_M) {
      throw new FatalError(`위도 ${lat.toFixed(2)}°에서는 칸이 조회 반경(${GRID.radiusM} m)에 다 들지 않습니다 — 격자를 더 잘게 해야 합니다`);
    }
    const i0 = Math.floor((Math.min(...xs) - EDGE_DEG) * GRID.lonCellsPerDeg);
    const i1 = Math.floor((Math.max(...xs) + EDGE_DEG) * GRID.lonCellsPerDeg);
    const j0 = Math.floor((Math.min(...ys) - EDGE_DEG) * GRID.latCellsPerDeg);
    const j1 = Math.floor((Math.max(...ys) + EDGE_DEG) * GRID.latCellsPerDeg);
    for (let i = i0; i <= i1; i++) {
      for (let j = j0; j <= j1; j++) {
        const [a, b, c, d] = cellRect(i, j);
        if (rectIntersectsPolygon([a - EDGE_DEG, b - EDGE_DEG, c + EDGE_DEG, d + EDGE_DEG], rings)) out.add(cellName(i, j));
      }
    }
  }
  return [...out].sort((p, q) => {
    const [pi, pj] = p.split('_').map(Number);
    const [qi, qj] = q.split('_').map(Number);
    return pi - qi || pj - qj;
  });
}

export function cellUrl(base, key, name) {
  const [i, j] = name.split('_').map(Number);
  const [lon, lat] = cellCenter(i, j);
  const u = new URL(`${base.replace(/\/$/, '')}/${API}`);
  u.searchParams.set('serviceKey', key);
  u.searchParams.set('format', 'json');
  u.searchParams.set('x', lon.toFixed(7));
  u.searchParams.set('y', lat.toFixed(7));
  return u.toString();
}

/**
 * 응답 본문 → { stations }. 오류는 FatalError(다시 시도해도 소용없음) 또는 Error(일시 오류).
 * 응답 모양: { response: { msgHeader: { resultCode, resultMessage }, msgBody: { busStationAroundList: [...] } } }.
 * 공공데이터포털 관문의 오류는 { OpenAPI_ServiceResponse: { cmmMsgHeader: { returnReasonCode, … } } } 또는 같은 내용의 XML.
 */
export function parseStations(text) {
  const t = String(text).trim();
  const gateway = (reason, msg) => {
    const fatal = GATEWAY_FATAL[Number(reason)];
    if (fatal) throw new FatalError(`${fatal} — ${reason} ${msg}`.trim());
    throw new Error(`공공데이터포털 오류 ${reason} ${msg}`.trim());
  };
  if (!t.startsWith('{')) {
    const tag = (name) => t.match(new RegExp(`<${name}>([^<]*)<`))?.[1]?.trim() || '';
    const reason = tag('returnReasonCode');
    if (reason) gateway(reason, tag('returnAuthMsg') || tag('errMsg'));
    throw new Error(`JSON이 아닌 응답: ${t.replace(/\s+/g, ' ').slice(0, 120) || '빈 응답'}`);
  }
  let json;
  try {
    json = JSON.parse(t);
  } catch {
    throw new Error(`응답이 끝까지 오지 않았습니다 (${t.length}자)`);
  }
  const gw = json?.OpenAPI_ServiceResponse?.cmmMsgHeader;
  if (gw) gateway(gw.returnReasonCode, gw.returnAuthMsg ?? gw.errMsg ?? '');
  const header = json?.response?.msgHeader;
  if (!header) throw new Error(`알 수 없는 응답 모양: ${t.slice(0, 120)}`);
  const code = Number(header.resultCode);
  if (code === 4) return { stations: [] }; // 결과 없음: 반경 안에 정류소가 없는 칸
  if (code !== 0) {
    const msg = `${header.resultCode} ${header.resultMessage ?? ''}`.trim();
    if (GBIS_FATAL[code]) throw new FatalError(`${GBIS_FATAL[code]} — ${msg}`);
    throw new Error(`경기버스정보 오류: ${msg}`);
  }
  const list = json.response.msgBody?.busStationAroundList;
  const stations = Array.isArray(list) ? list : list && typeof list === 'object' ? [list] : [];
  return { stations };
}

async function fetchCell(fetchImpl, url, key, log, pauseMs, backoffS) {
  let attempt = 0;
  for (;;) {
    await sleep(pauseMs);
    let why;
    try {
      const res = await fetchImpl(url, { headers: { Accept: 'application/json' }, signal: AbortSignal.timeout(TIMEOUT_MS) });
      const text = await res.text();
      if (res.ok) return { text, ...parseStations(text) };
      // 관문은 인증키·한도 오류를 HTTP 403 등과 함께 본문에 적는다 — 본문의 사유를 먼저 본다
      try {
        parseStations(text);
      } catch (err) {
        if (err instanceof FatalError) throw err;
      }
      if (res.status < 500 && res.status !== 429) throw new FatalError(`HTTP ${res.status}: ${text.replace(/\s+/g, ' ').slice(0, 160)}`);
      why = `HTTP ${res.status}`;
    } catch (err) {
      if (err instanceof FatalError) throw err;
      why = err?.name === 'TimeoutError' ? `${TIMEOUT_MS / 1000}초 동안 응답 없음` : String(err?.cause?.message ?? err?.message ?? err);
    }
    if (attempt >= backoffS.length) throw new Error(`여러 번 다시 시도했지만 받지 못했습니다: ${why}`);
    const delay = backoffS[attempt] * 1000;
    log(`        응답 오류: ${why.replaceAll(key, '<key>').slice(0, 120)} — ${delay / 1000}초 뒤 다시 시도`);
    await sleep(delay);
    attempt += 1;
  }
}

function readJson(path, fallback) {
  return existsSync(path) ? JSON.parse(readFileSync(path, 'utf8')) : fallback;
}

function writeJson(path, obj) {
  const tmp = `${path}.${process.pid}.tmp`;
  writeFileSync(tmp, JSON.stringify(obj, null, 2) + '\n');
  renameSync(tmp, path);
}

const sortKeys = (obj) => Object.fromEntries(Object.entries(obj).sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0)));

function emptyManifest() {
  return {
    format: FORMAT,
    source: SOURCE_ID,
    name: '경기도_정류소 조회 — 주변정류소 목록조회',
    api: API,
    grid: { crs: 'EPSG:4326', ...GRID, query: '칸 중심에서 한 번 조회' },
    fields: [],
    cells: {},
    regions: {},
  };
}

/** 동 경계 (브이월드에서 받아 둔 boundary.geojson, EPSG:4326) */
function regionGeometry(root, id) {
  const dir = join(root, 'data', 'raw', id, 'vworld');
  const path = join(dir, 'boundary.geojson');
  if (!existsSync(path)) return null;
  const crs = readJson(join(dir, 'manifest.json'), {})?.files?.find((f) => f.name === 'boundary.geojson')?.crs ?? 'EPSG:4326';
  if (crs !== 'EPSG:4326') throw new FatalError(`${id}: 경계 파일 좌표계가 EPSG:4326 이 아닙니다 (${crs})`);
  return JSON.parse(readFileSync(path, 'utf8'))?.features?.[0]?.geometry ?? null;
}

/**
 * 동들을 덮는 칸을 받는다. 이미 받은 칸은 건너뛰고, 하루 한도(dailyLimit)에 닿으면 멈춘다.
 * regions: [{ id, name, code, geometry }]. 돌려주는 값: { manifest, calls, stoppedForQuota, regions: [{ id, cells, missing, stations }] }
 */
export async function fetchStations({ root = ROOT, regions, key, base = BASE, fetchImpl = fetch, dailyLimit = 950,
  refresh = false, today = localDate(), log = console.log, pauseMs = PAUSE_MS, backoffS = BACKOFF_S }) {
  if (!key) throw new FatalError('인증키가 없습니다 (.env.local 의 DATA_GYEONGGI_BUS_STOP_KEY 또는 DATA_GO_KR_KEY)');
  const dir = join(root, OUT_DIR);
  mkdirSync(join(dir, 'cells'), { recursive: true });
  const manifestPath = join(dir, 'manifest.json');
  const manifest = { ...emptyManifest(), ...readJson(manifestPath, {}) };
  if (manifest.format !== FORMAT || manifest.grid?.lonCellsPerDeg !== GRID.lonCellsPerDeg
    || manifest.grid?.latCellsPerDeg !== GRID.latCellsPerDeg) {
    throw new FatalError('이미 받은 자료의 형식·격자가 지금 도구와 다릅니다. data/raw/_shared/gbis/stations 를 지우고 다시 받아 주세요.');
  }
  const quotaPath = join(dir, 'quota.json');
  const quota = readJson(quotaPath, {});
  if (quota.date !== today) Object.assign(quota, { date: today, calls: 0 });
  const fields = new Set(manifest.fields);
  const save = () => {
    manifest.fields = [...fields].sort();
    manifest.cells = sortKeys(manifest.cells);
    manifest.regions = sortKeys(manifest.regions);
    writeJson(manifestPath, manifest);
  };
  const done = new Set(); // 이번 실행에서 받은 칸 (--refresh 로 같은 칸을 두 번 받지 않게)
  let calls = 0;
  let stoppedForQuota = false;
  const out = [];
  try {
    for (const region of regions) {
      const cells = cellsForGeometry(region.geometry);
      manifest.regions[region.code] = { id: region.id, name: region.name, cells };
      for (const name of cells) {
        const have = manifest.cells[name] && existsSync(join(dir, cellFile(name)));
        if (stoppedForQuota || done.has(name) || (have && !refresh)) continue;
        if (quota.calls >= dailyLimit) {
          stoppedForQuota = true;
          continue;
        }
        quota.calls += 1;
        calls += 1;
        writeJson(quotaPath, quota);
        const cell = await fetchCell(fetchImpl, cellUrl(base, key, name), key, log, pauseMs, backoffS);
        const gz = gzipSync(Buffer.from(cell.text, 'utf8'));
        writeFileSync(join(dir, cellFile(name)), gz);
        for (const s of cell.stations.slice(0, 50)) for (const k of Object.keys(s ?? {})) fields.add(k);
        const far = Math.max(0, ...cell.stations.map((s) => Number(s.distance) || 0));
        const [, j] = name.split('_').map(Number);
        const suspect = cell.stations.length >= SUSPECT_COUNT && far < cellCoverM(cellCenter(0, j)[1]);
        manifest.cells[name] = { sha256: sha256(gz), count: cell.stations.length, maxDistanceM: far, fetchedOn: today,
          ...(suspect ? { suspect: true } : {}) };
        if (suspect) {
          log(`        칸 ${name}: 정류소 ${cell.stations.length}곳인데 가장 먼 것이 ${far} m — API가 건수를 잘랐을 수 있습니다 (격자를 더 잘게 해야 할 수 있음)`);
        }
        done.add(name);
        if (calls % SAVE_EVERY === 0) save();
      }
      const missing = cells.filter((name) => !manifest.cells[name] || !existsSync(join(dir, cellFile(name))));
      const ids = new Set();
      for (const name of cells) {
        if (missing.includes(name)) continue;
        for (const s of parseStations(gunzipSync(readFileSync(join(dir, cellFile(name)))).toString('utf8')).stations) {
          ids.add(String(s.stationId));
        }
      }
      out.push({ id: region.id, name: region.name, code: region.code, cells: cells.length, missing: missing.length, stations: ids.size });
    }
  } finally {
    save();
  }
  return { manifest, calls, stoppedForQuota, regions: out };
}

/** 명령줄: --region a,b (여러 번), --all-regions, --refresh */
export function parseArgs(argv) {
  const out = { regions: [], allRegions: false, refresh: false };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === '--refresh') out.refresh = true;
    else if (a === '--all-regions') out.allRegions = true;
    else if (a === '--region' || a.startsWith('--region=')) {
      const v = a.includes('=') ? a.slice(a.indexOf('=') + 1) : argv[++i];
      if (!v) throw new FatalError(`${a} 뒤에 값이 필요합니다`);
      out.regions.push(...v.split(',').map((s) => s.trim()).filter(Boolean));
    } else throw new FatalError(`알 수 없는 인자: ${a}`);
  }
  if (!out.allRegions && !out.regions.length) throw new FatalError('--region <지역> 또는 --all-regions 가 필요합니다');
  return out;
}

const KEY_ENVS = ['DATA_GYEONGGI_BUS_STOP_KEY', 'DATA_GO_KR_KEY'];

function redactKeys(text) {
  let out = String(text);
  for (const name of KEY_ENVS) {
    const k = normalizeKey(process.env[name]);
    if (k) out = out.replaceAll(k, '<key>').replaceAll(encodeURIComponent(k), '<key>');
  }
  return out;
}

async function main(argv) {
  loadEnv(join(ROOT, '.env.local'));
  const opts = parseArgs(argv);
  const key = normalizeKey(process.env[KEY_ENVS.find((n) => process.env[n]) ?? KEY_ENVS[0]]);
  const regions = [];
  for (const r of resolveRegions(ROOT, opts.allRegions ? allRegionIds(ROOT) : opts.regions)) {
    const geometry = regionGeometry(ROOT, r.id);
    if (geometry) regions.push({ ...r, geometry });
    else console.log(`  ${r.name}(${r.code}): 동 경계가 없어 건너뜁니다 — 먼저 node tools/fetch-vworld.mjs regions/${r.id}`);
  }
  if (!regions.length) throw new FatalError('받을 동이 없습니다');
  console.log(`버스 정류소 받기 (${API}) — 동 ${regions.length}개`);
  const dailyLimit = Number(process.env.GBIS_DAILY_LIMIT ?? 950);
  const { calls, stoppedForQuota, regions: got } = await fetchStations({
    regions, key, dailyLimit, refresh: opts.refresh, log: (m) => console.log(redactKeys(m)) });
  for (const r of got) {
    console.log(`  ${r.name}(${r.code}): 칸 ${r.cells - r.missing}/${r.cells} · 정류소 ${r.stations}곳(칸 범위, 동 밖 포함)`
      + (r.missing ? ' · 덜 받음' : ''));
  }
  const unfinished = got.some((r) => r.missing);
  console.log(`이번에 ${calls}번 호출` + (stoppedForQuota ? ' · 오늘 한도에 닿아 멈춤 — 내일 같은 명령으로 이어 받습니다' : ''));
  if (!unfinished) console.log('모두 받았습니다. 제작: python -m mytown_pipeline build --region regions/<지역 ID>');
  return unfinished ? 2 : 0;
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main(process.argv.slice(2)).then((code) => process.exit(code), (err) => {
    console.error(redactKeys(err?.message ?? err));
    process.exit(1);
  });
}
