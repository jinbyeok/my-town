#!/usr/bin/env node
// 브이월드 2D 데이터 API로 제작 대상 동의 원자료를 내려받습니다.
// 사용자 PC에서 실행합니다(에이전트 작업 환경에서는 브이월드에 접속할 수 없음).
//
//   node tools/fetch-vworld.mjs regions/<지역 ID>                 한 동
//   node tools/fetch-vworld.mjs --city regions/_cities/seongnam.json  시 전체(법정동 자동 발견)
//   node tools/fetch-vworld.mjs --national [--prefix 41]           전국 법정동 전체 (--prefix: 법정동 코드 앞자리로 좁히기)
//       --force   이미 받은 동도 다시 받기 (기본: 설정의 레이어를 모두 오류 없이 받은 동은 건너뜀)
//
// 인증키는 저장소 루트의 .env.local 에 둡니다(저장소에 올라가지 않음, SE-05).
//   VWORLD_KEY=발급받은 인증키
//   VWORLD_DOMAIN=http://localhost        # 인증키 발급 때 적은 서비스 URL
//
// 결과: data/raw/<시도>/<시군구>/<구>/<동>/vworld/*.geojson, wfs-capabilities.xml, manifest.json
//       (폴더는 region.json 의 parents·name, ADR-0024. 예: data/raw/경기도/성남시/분당구/구미동/vworld)
//       --city · --national 이면 regions/<지역 ID>/region.json 도 동마다 만들고, data/raw/_batch/<시 ID|national>.json 에 진행 기록
//       같은 명령을 다시 실행하면 이미 받은 동은 건너뛰고 이어서 받습니다.
// 인증키는 어떤 파일에도 기록하지 않습니다.

import { readFileSync, writeFileSync, mkdirSync, existsSync, readdirSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { join, dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { regionRawDir } from './region-paths.mjs';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
// VWORLD_API_BASE는 시험용 모의 서버를 가리킬 때만 씁니다.
const BASE = process.env.VWORLD_API_BASE || 'https://api.vworld.kr';
const API = `${BASE}/req/data`;
const WFS = `${BASE}/req/wfs`;
const PAGE_SIZE = 1000;
const PAUSE_MS = Number(process.env.VWORLD_PAUSE_MS ?? 80); // 서버 부담을 줄이려고 요청 사이에 쉰다
const TIMEOUT_MS = Number(process.env.VWORLD_TIMEOUT_MS ?? 60000); // 응답이 없으면 끊고 다시 시도

function loadEnv(path) {
  if (!existsSync(path)) return;
  for (const line of readFileSync(path, 'utf8').split(/\r?\n/)) {
    const m = line.match(/^\s*([A-Z0-9_]+)\s*=\s*(.*?)\s*$/);
    if (m && !line.trim().startsWith('#') && process.env[m[1]] === undefined) {
      process.env[m[1]] = m[2].replace(/^["']|["']$/g, '');
    }
  }
}

function sha256(text) {
  return createHash('sha256').update(text).digest('hex');
}

function redact(url) {
  const u = new URL(url);
  u.searchParams.delete('key');
  return u.toString();
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// 서버가 점검·과부하(5xx)이거나 응답이 없으면 기다렸다가 다시 시도한다.
// 기본 2시간까지 기다리므로, 브이월드가 내려가 있을 때 실행해 두면 복구된 뒤 이어서 받는다.
const MAX_WAIT_MS = Number(process.env.VWORLD_MAX_WAIT_MIN ?? 120) * 60000;
const BACKOFF_S = (process.env.VWORLD_BACKOFF_S ?? '10,30,60,120,300').split(',').map(Number);
let waitedMs = 0;

class ClientError extends Error {}

async function fetchText(url) {
  let attempt = 0;
  for (;;) {
    await sleep(PAUSE_MS);
    let why;
    try {
      const res = await fetch(url, { headers: { Accept: 'application/json' }, signal: AbortSignal.timeout(TIMEOUT_MS) });
      const text = await res.text();
      if (res.ok) {
        waitedMs = 0;
        return text;
      }
      if (res.status < 500) throw new ClientError(`HTTP ${res.status}: ${text.slice(0, 200)}`);
      why = `HTTP ${res.status}${res.status === 503 ? ' (점검 또는 과부하)' : ''}`;
    } catch (err) {
      if (err instanceof ClientError) throw err;
      why = err?.name === 'TimeoutError' ? `${TIMEOUT_MS / 1000}초 동안 응답 없음` : String(err?.message ?? err);
    }
    const delay = BACKOFF_S[Math.min(attempt, BACKOFF_S.length - 1)] * 1000;
    if (waitedMs + delay > MAX_WAIT_MS) {
      throw new Error(`브이월드가 ${Math.round(waitedMs / 60000)}분 넘게 응답하지 않습니다 (${why}). 나중에 다시 실행해 주세요.`);
    }
    console.log(`        브이월드 응답 없음: ${why.replaceAll(process.env.VWORLD_KEY ?? '\u0000', '<key>').slice(0, 100)}` +
      ` — ${delay / 1000}초 뒤 다시 시도 (지금까지 ${Math.round(waitedMs / 60000)}분 기다림)`);
    await sleep(delay);
    waitedMs += delay;
    attempt += 1;
  }
}

async function getJson(url) {
  return JSON.parse(await fetchText(url));
}

function dataUrl(params) {
  const u = new URL(API);
  const base = {
    service: 'data',
    version: '2.0',
    request: 'GetFeature',
    format: 'json',
    geometry: 'true',
    attribute: 'true',
    crs: 'EPSG:4326',
    size: String(PAGE_SIZE),
    key: process.env.VWORLD_KEY,
    domain: process.env.VWORLD_DOMAIN || 'http://localhost',
  };
  for (const [k, v] of Object.entries({ ...base, ...params })) u.searchParams.set(k, v);
  return u.toString();
}

// 한 레이어의 모든 페이지를 받는다. NOT_FOUND는 0건으로 본다.
async function fetchLayer(layerId, geomFilter, attrFilter) {
  const features = [];
  const requests = [];
  let page = 1;
  let total = 1;
  while (page <= total) {
    const params = { data: layerId, geomFilter, page: String(page) };
    if (attrFilter) params.attrFilter = attrFilter;
    const url = dataUrl(params);
    requests.push(redact(url));
    const body = await getJson(url);
    const r = body?.response;
    if (!r) throw new Error(`예상하지 못한 응답: ${JSON.stringify(body).slice(0, 200)}`);
    if (r.status === 'NOT_FOUND') break;
    if (r.status !== 'OK') {
      throw new Error(`${r.status}: ${r.error?.text ?? JSON.stringify(r.error ?? r).slice(0, 200)}`);
    }
    features.push(...(r.result?.featureCollection?.features ?? []));
    total = Number(r.page?.total ?? 1);
    page += 1;
  }
  return { features, requests };
}

// 데이터 API에 없는 레이어는 WFS로 받는다. 축 순서 혼동을 피하려고 EPSG:3857 로 요청한다.
const R = 6378137;
const to3857 = ([lon, lat]) => [
  (lon * Math.PI * R) / 180,
  R * Math.log(Math.tan(Math.PI / 4 + (lat * Math.PI) / 360)),
];

function parseWfsBody(text) {
  const t = text.trim();
  const json = t.startsWith('{') ? t : t.replace(/^[\w$.]+\(([\s\S]*)\);?$/, '$1');
  try {
    return JSON.parse(json);
  } catch {
    throw new Error(`WFS 응답이 JSON이 아닙니다: ${t.slice(0, 160)}`);
  }
}

async function fetchWfs(typeName, bbox4326, depth = 0) {
  const [minX, minY] = to3857([bbox4326[0], bbox4326[1]]);
  const [maxX, maxY] = to3857([bbox4326[2], bbox4326[3]]);
  const u = new URL(WFS);
  for (const [k, v] of Object.entries({
    key: process.env.VWORLD_KEY, domain: process.env.VWORLD_DOMAIN || 'http://localhost',
    SERVICE: 'WFS', VERSION: '1.1.0', REQUEST: 'GetFeature', TYPENAME: typeName,
    SRSNAME: 'EPSG:3857', OUTPUT: 'application/json', MAXFEATURES: String(PAGE_SIZE),
    BBOX: `${minX},${minY},${maxX},${maxY},EPSG:3857`,
  })) u.searchParams.set(k, v);
  const body = parseWfsBody(await fetchText(u.toString()));
  if (body.exceptions) throw new Error(`WFS 오류: ${JSON.stringify(body).slice(0, 200)}`);
  let features = body.features ?? [];
  const requests = [redact(u.toString())];
  // 상한에 닿으면 4등분해 다시 받는다(최대 4단계)
  if (features.length >= PAGE_SIZE && depth < 4) {
    const [x0, y0, x1, y1] = bbox4326;
    const mx = (x0 + x1) / 2, my = (y0 + y1) / 2;
    const seen = new Map();
    for (const q of [[x0, y0, mx, my], [mx, y0, x1, my], [x0, my, mx, y1], [mx, my, x1, y1]]) {
      const r = await fetchWfs(typeName, q, depth + 1);
      requests.push(...r.requests);
      for (const f of r.features) seen.set(f.id ?? JSON.stringify(f.properties) + JSON.stringify(f.geometry), f);
    }
    features = [...seen.values()];
  }
  return { features, requests };
}

function bboxOf(features) {
  let [minX, minY, maxX, maxY] = [Infinity, Infinity, -Infinity, -Infinity];
  const visit = (c) => {
    if (typeof c[0] === 'number') {
      minX = Math.min(minX, c[0]); maxX = Math.max(maxX, c[0]);
      minY = Math.min(minY, c[1]); maxY = Math.max(maxY, c[1]);
    } else c.forEach(visit);
  };
  features.forEach((f) => visit(f.geometry.coordinates));
  return [minX, minY, maxX, maxY];
}

function expand([minX, minY, maxX, maxY], meters) {
  const lat = (minY + maxY) / 2;
  const dLat = meters / 111320;
  const dLon = meters / (111320 * Math.cos((lat * Math.PI) / 180));
  return [minX - dLon, minY - dLat, maxX + dLon, maxY + dLat];
}

const box = (b) => `BOX(${b.map((v) => v.toFixed(7)).join(',')})`;

function regionBoundaryQuery(region) {
  // 법정동 코드가 있으면 코드로, 없으면 이름 + 상위 행정구역으로 특정한다
  if (region.code) return { attr: `emd_cd:=:${region.code}`, match: (f) => String(f.properties?.emd_cd) === region.code };
  return {
    attr: `emd_kor_nm:=:${region.name}`,
    match: (f) => String(f.properties?.full_nm ?? '').includes(region.parentMatch),
  };
}

async function fetchRegion(region, { capabilities = true, log = console.log } = {}) {
  const outDir = join(regionRawDir(ROOT, region), 'vworld');
  mkdirSync(outDir, { recursive: true });

  const manifest = {
    region: region.id,
    source: '브이월드 2D 데이터 API (국토교통부)',
    fetchedAt: new Date().toISOString(),
    files: [],
    errors: [],
  };
  const save = (name, text, extra) => {
    writeFileSync(join(outDir, name), text);
    manifest.files.push({ name, sha256: sha256(text), bytes: Buffer.byteLength(text), ...extra });
  };

  // 1. 대상 동 경계
  log(`  경계: ${region.parents.join(' ')} ${region.name}`);
  const q = regionBoundaryQuery(region);
  const b = await fetchLayer('LT_C_ADEMD_INFO', box(region.searchBox4326), q.attr);
  const boundary = b.features.filter(q.match);
  if (boundary.length !== 1) {
    throw new Error(`경계를 하나로 특정하지 못했습니다(후보 ${boundary.length}건). ${region.id}/region.json을 확인해 주세요.`);
  }
  save('boundary.geojson', JSON.stringify({ type: 'FeatureCollection', features: boundary }), {
    layer: 'LT_C_ADEMD_INFO', role: 'boundary', count: 1, via: 'data', crs: 'EPSG:4326', requests: b.requests,
  });
  const bbox = expand(bboxOf(boundary), region.bufferMeters);
  manifest.bbox4326 = bbox;
  log(`        ${boundary[0].properties.full_nm} (코드 ${boundary[0].properties.emd_cd})`);

  // 2. 레이어
  for (const layer of region.vworldLayers) {
    log(`        ${layer.id} ${layer.name} …`);
    let r = null;
    let via = 'data';
    let crs = 'EPSG:4326';
    const failures = [];
    try {
      r = await fetchLayer(layer.id, box(bbox));
    } catch (err) {
      failures.push(`데이터 API: ${err.message ?? err}`);
    }
    if (!r && layer.wfs) {
      try {
        r = await fetchWfs(layer.wfs, bbox);
        via = 'wfs';
        crs = 'EPSG:3857';
      } catch (err) {
        failures.push(`WFS: ${err.message ?? err}`);
      }
    }
    if (r) {
      save(`${layer.id}.geojson`, JSON.stringify({ type: 'FeatureCollection', features: r.features }), {
        layer: layer.id, role: layer.role, count: r.features.length, via, crs, requests: r.requests,
      });
      log(`        ${layer.id} ${layer.name}: ${r.features.length}건${via === 'wfs' ? ' (WFS)' : ''}`);
    } else {
      manifest.errors.push({ layer: layer.id, message: failures.join(' / ') });
      log(`        ${layer.id} ${layer.name}: 실패 — ${failures.join(' / ')}`);
    }
  }

  // 3. WFS 레이어 목록(다음 제작에서 쓸 레이어를 찾는 용도) — 일괄 받기에서는 처음 한 번만
  if (capabilities) {
    try {
      const u = new URL(WFS);
      for (const [k, v] of Object.entries({
        key: process.env.VWORLD_KEY, domain: process.env.VWORLD_DOMAIN || 'http://localhost',
        SERVICE: 'WFS', VERSION: '1.1.0', REQUEST: 'GetCapabilities',
      })) u.searchParams.set(k, v);
      const xml = (await fetchText(u.toString())).replaceAll(process.env.VWORLD_KEY, '<key>');
      save('wfs-capabilities.xml', xml, { role: 'catalog', requests: [redact(u.toString())] });
    } catch (err) {
      manifest.errors.push({ layer: 'WFS GetCapabilities', message: String(err.message ?? err) });
    }
  }

  writeFileSync(join(outDir, 'manifest.json'), JSON.stringify(manifest, null, 2));
  return manifest;
}

// ── 시 전체 ─────────────────────────────────────────────

/** 영문 동 이름(emd_eng_nm)으로 지역 ID 조각을 만든다. 예: 'Gumi-dong' → 'gumi' */
export function dongSlug(props) {
  const eng = String(props.emd_eng_nm ?? '').toLowerCase();
  const slug = eng.replace(/-(dong|ga|ri|eup|myeon)$/, '').replace(/[^a-z0-9]/g, '');
  return slug || String(props.emd_cd);
}

// 넓은 범위가 거절되면 4등분해 다시 받는다(기본 최대 3단계)
async function fetchLayerSplit(layerId, bbox, depth = 0, maxDepth = 3) {
  try {
    return (await fetchLayer(layerId, box(bbox))).features;
  } catch (err) {
    if (depth >= maxDepth || String(err.message).startsWith('브이월드가')) throw err;
    const [x0, y0, x1, y1] = bbox;
    const mx = (x0 + x1) / 2, my = (y0 + y1) / 2;
    const out = [];
    for (const q of [[x0, y0, mx, my], [mx, y0, x1, my], [x0, my, mx, y1], [mx, my, x1, y1]]) {
      out.push(...(await fetchLayerSplit(layerId, q, depth + 1, maxDepth)));
    }
    return out;
  }
}

function regionFromFeature(id, f, template) {
  const p = f.properties;
  const parts = String(p.full_nm).trim().split(/\s+/);
  const [minX, minY, maxX, maxY] = bboxOf([f]);
  return {
    id,
    name: String(p.emd_kor_nm ?? parts.at(-1)),
    code: String(p.emd_cd),
    parents: parts.slice(0, -1),
    parentMatch: parts.at(-2),
    searchBox4326: [minX - 0.01, minY - 0.01, maxX + 0.01, maxY + 0.01].map((v) => Number(v.toFixed(4))),
    bufferMeters: template.bufferMeters,
    vworldLayers: template.vworldLayers,
  };
}

/** 법정동 코드별로 하나씩, 코드 순으로. 나눠 받은 구역 경계에 걸린 동은 여러 번 오므로 처음 것만 쓴다. */
function uniqueByCode(features, prefix) {
  const byCode = new Map();
  for (const f of features) {
    const code = String(f.properties?.emd_cd ?? '');
    if (!code || !code.startsWith(prefix) || byCode.has(code)) continue;
    byCode.set(code, f);
  }
  return [...byCode.entries()].sort(([a], [b]) => a.localeCompare(b));
}

export function planCity(city, template, features) {
  const used = new Map();
  const regions = [];
  for (const [code, f] of uniqueByCode(features, city.codePrefix)) {
    const district = city.districts[code.slice(0, 5)];
    if (!district) throw new Error(`${f.properties.full_nm}(${code}): city 설정 districts 에 ${code.slice(0, 5)} 가 없습니다.`);
    let id = `${city.id}-${district}-${dongSlug(f.properties)}`;
    if (used.has(id)) id = `${id}-${code}`;
    used.set(id, code);
    regions.push(regionFromFeature(id, f, template));
  }
  return regions;
}

/**
 * 전국 법정동 계획. 이미 regions/ 에 같은 법정동 코드의 설정이 있으면 그 ID를 그대로 쓰고(예: 성남시),
 * 없으면 kr-<시군구 코드>-<영문 동 이름> 으로 만든다. 예: 41135114 구미동 → kr-41135-gumi
 */
export function planNational(template, features, { prefix = '', existingByCode = new Map() } = {}) {
  const used = new Set(existingByCode.values());
  const regions = [];
  for (const [code, f] of uniqueByCode(features, prefix)) {
    let id = existingByCode.get(code);
    if (!id) {
      id = `kr-${code.slice(0, 5)}-${dongSlug(f.properties)}`;
      if (used.has(id)) id = `kr-${code}`;
      used.add(id);
    }
    regions.push(regionFromFeature(id, f, template));
  }
  return regions;
}

async function discoverDongs(listPath, searchBox, maxDepth) {
  if (existsSync(listPath)) {
    console.log('      전에 찾은 목록 사용 (지우면 다시 찾음)');
    return JSON.parse(readFileSync(listPath, 'utf8')).features;
  }
  const found = uniqueByCode(await fetchLayerSplit('LT_C_ADEMD_INFO', searchBox, 0, maxDepth), '').map(([, f]) => f);
  mkdirSync(dirname(listPath), { recursive: true });
  writeFileSync(listPath, JSON.stringify({ type: 'FeatureCollection', features: found }));
  return found;
}

async function runCity(cityPath, { force }) {
  const city = JSON.parse(readFileSync(resolve(ROOT, cityPath), 'utf8'));
  const template = JSON.parse(readFileSync(resolve(ROOT, city.template), 'utf8'));
  console.log(`[1/2] ${city.name} 법정동 찾기`);
  const found = await discoverDongs(join(ROOT, 'data', 'raw', '_batch', `${city.id}-dongs.geojson`), city.searchBox4326, 3);
  const plan = planCity(city, template, found);
  if (plan.length === 0) throw new Error(`${city.name}의 법정동을 찾지 못했습니다(코드 ${city.codePrefix}…).`);
  console.log(`      ${plan.length}개 동`);
  await runPlan(plan, city.id, { force });
}

// 대한민국 전역(독도·마라도 포함)을 덮는 범위
export const KOREA_BOX_4326 = [124.5, 33.0, 132.0, 38.7];

function existingRegionsByCode() {
  const out = new Map();
  const dir = join(ROOT, 'regions');
  for (const name of readdirSync(dir).sort()) {
    const path = join(dir, name, 'region.json');
    if (!existsSync(path)) continue;
    const r = JSON.parse(readFileSync(path, 'utf8'));
    if (r.code && !out.has(String(r.code))) out.set(String(r.code), r.id);
  }
  return out;
}

async function runNational({ force, prefix, template: templatePath }) {
  const template = JSON.parse(readFileSync(resolve(ROOT, templatePath), 'utf8'));
  console.log(`[1/2] 전국 법정동 찾기`);
  const found = await discoverDongs(join(ROOT, 'data', 'raw', '_batch', 'national-dongs.geojson'), KOREA_BOX_4326, 6);
  const plan = planNational(template, found, { prefix, existingByCode: existingRegionsByCode() });
  if (plan.length === 0) throw new Error(`법정동을 찾지 못했습니다${prefix ? `(코드 ${prefix}…)` : ''}.`);
  console.log(`      ${plan.length}개 동${prefix ? ` (코드 ${prefix}…)` : ''}`);
  await runPlan(plan, prefix ? `national-${prefix}` : 'national', { force });
}

// 연속해서 이만큼 실패하면 일일 요청 한도나 인증키 문제로 보고 멈춘다(남은 동을 모두 실패로 지나치지 않도록)
const STOP_AFTER_FAILURES = Number(process.env.VWORLD_STOP_AFTER ?? 5);

async function runPlan(plan, batchId, { force }) {
  const logPath = join(ROOT, 'data', 'raw', '_batch', `${batchId}.json`);
  mkdirSync(dirname(logPath), { recursive: true });
  const batch = { batch: batchId, startedAt: new Date().toISOString(), regions: [] };
  const writeLog = () => writeFileSync(logPath, JSON.stringify(batch, null, 2));

  console.log(`[2/2] 동별 원자료`);
  let first = true;
  let streak = 0;
  let stopped = false;
  for (const [n, planned] of plan.entries()) {
    const regionDir = join(ROOT, 'regions', planned.id);
    const regionPath = join(regionDir, 'region.json');
    let region = planned;
    if (existsSync(regionPath)) {
      region = JSON.parse(readFileSync(regionPath, 'utf8')); // 사람이 고친 설정을 덮어쓰지 않는다
    } else {
      mkdirSync(regionDir, { recursive: true });
      writeFileSync(regionPath, JSON.stringify(planned, null, 2) + '\n');
    }
    const manifestPath = join(regionRawDir(ROOT, region), 'vworld', 'manifest.json');
    const head = `[${String(n + 1).padStart(String(plan.length).length)}/${plan.length}] ${planned.parents.slice(-1)[0]} ${planned.name} (${region.id})`;
    if (!force && existsSync(manifestPath)) {
      const prev = JSON.parse(readFileSync(manifestPath, 'utf8'));
      const have = new Set((prev.files ?? []).map((f) => f.layer));
      const complete = region.vworldLayers.every((l) => have.has(l.id)); // 설정에 레이어를 더하면 다시 받는다
      if ((prev.errors ?? []).length === 0 && complete) {
        console.log(`${head} — 이미 받음, 건너뜀`);
        batch.regions.push({ id: region.id, code: planned.code, status: 'skipped' });
        writeLog();
        continue;
      }
    }
    console.log(head);
    let ok = false;
    try {
      const m = await fetchRegion(region, { capabilities: first, log: (line) => { if (!line.startsWith('  경계')) console.log(line); } });
      first = false;
      if (m.errors.length) console.log(`        실패 ${m.errors.length}건 — 다시 실행하면 이 동만 다시 받습니다`);
      batch.regions.push({ id: region.id, code: planned.code, status: m.errors.length ? 'partial' : 'ok', errors: m.errors });
      ok = m.errors.length < region.vworldLayers.length;
    } catch (err) {
      const msg = String(err.message ?? err).replaceAll(process.env.VWORLD_KEY ?? '\u0000', '<key>');
      console.log(`        실패 — ${msg}`);
      batch.regions.push({ id: region.id, code: planned.code, status: 'failed', message: msg });
    }
    writeLog();
    streak = ok ? 0 : streak + 1;
    if (streak >= STOP_AFTER_FAILURES) {
      console.log(`\n${streak}개 동이 연달아 실패해 멈춥니다. 일일 요청 한도나 인증키를 확인한 뒤 같은 명령을 다시 실행하면 이어서 받습니다.`);
      stopped = true;
      break;
    }
  }
  batch.finishedAt = new Date().toISOString();
  if (stopped) batch.stopped = 'consecutive-failures';
  writeLog();
  const bad = batch.regions.filter((r) => r.status === 'failed' || r.status === 'partial');
  const left = plan.length - batch.regions.length;
  console.log(`\n${stopped ? '중단' : '완료'}: ${plan.length}개 동 중 ${batch.regions.length - bad.length}개 정상` +
    (bad.length ? `, ${bad.length}개 실패` : '') + (left ? `, ${left}개 남음` : '') +
    (bad.length || left ? ' — 같은 명령을 다시 실행하면 그 동만 받습니다.' : ''));
  console.log(`진행 기록: ${logPath}`);
}

async function main() {
  loadEnv(join(ROOT, '.env.local'));
  if (!process.env.VWORLD_KEY) {
    console.error('VWORLD_KEY가 없습니다. 저장소 루트의 .env.local 에 VWORLD_KEY=인증키 를 적어 주세요.');
    process.exit(1);
  }
  if (typeof fetch !== 'function') {
    console.error('Node.js 18 이상이 필요합니다.');
    process.exit(1);
  }
  const args = process.argv.slice(2);
  const force = args.includes('--force');
  const valueOf = (flag) => { const i = args.indexOf(flag); return i >= 0 ? args[i + 1] : undefined; };
  if (args.includes('--national')) {
    await runNational({ force, prefix: valueOf('--prefix') ?? '', template: valueOf('--template') ?? 'regions/seongnam-bundang-gumi/region.json' });
    return;
  }
  const cityAt = args.indexOf('--city');
  if (cityAt >= 0) {
    await runCity(args[cityAt + 1] ?? 'regions/_cities/seongnam.json', { force });
    return;
  }
  const regionDir = resolve(ROOT, args.find((a) => !a.startsWith('--')) ?? 'regions/seongnam-bundang-gumi');
  const region = JSON.parse(readFileSync(join(regionDir, 'region.json'), 'utf8'));
  console.log(`${region.parents.join(' ')} ${region.name}`);
  const m = await fetchRegion(region);
  console.log(`\n완료: ${join(regionRawDir(ROOT, region), 'vworld')}`);
  if (m.errors.length) console.log(`실패 ${m.errors.length}건은 manifest.json에 기록했습니다.`);
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main().catch((err) => {
    console.error(String(err.message ?? err).replaceAll(process.env.VWORLD_KEY ?? '\u0000', '<key>'));
    process.exit(1);
  });
}
