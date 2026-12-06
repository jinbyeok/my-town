#!/usr/bin/env node
// 재난안전데이터 공유플랫폼(행정안전부) '공통POI' 가로등·보안등 위치를 전국 단위로 내려받습니다 (ADR-0016).
// 사용자 PC에서 실행합니다(에이전트 작업 환경에서는 인증키로 국내 API를 호출하지 않음).
//
//   node tools/fetch-safetydata.mjs                  가로등·보안등 모두
//   node tools/fetch-safetydata.mjs streetlights     가로등만
//   node tools/fetch-safetydata.mjs securitylights   보안등만
//       --restart   이미 받은 쪽을 버리고 처음부터 다시 받기 (자료를 새로 고칠 때)
//
// 이 API는 지역으로 거르는 변수가 확인되지 않아 전국을 쪽(1,000건) 단위로 받고, 제작할 때 동마다 필요한 범위만 씁니다.
// 한 번 받아 두면 다른 지역을 추가해도 다시 받을 필요가 없습니다. 화면을 열 때 API를 부르지 않습니다(인증키 보호, SE-05).
// 인증키마다 하루 호출 한도가 있어(기본 990번에서 멈춤) 한 번에 다 받지 못하면 다음 날 같은 명령으로 이어 받습니다.
//
// 인증키는 저장소 루트의 .env.local 에 둡니다(저장소에 올라가지 않음). 자료마다 활용신청해 받은 키:
//   SAFETYDATA_STREETLIGHT_KEY=가로등 인증키
//   SAFETYDATA_SECURITYLIGHT_KEY=보안등 인증키
//   (두 자료에 같은 키를 쓰면 SAFETYDATA_KEY 하나만 적어도 됩니다)
// API 번호가 바뀌었으면 SAFETYDATA_STREETLIGHT_API=DSSP-IF-xxxxx 처럼 고쳐 적습니다.
//
// 결과: data/raw/_shared/safetydata/<자료>/pages/p00001.json.gz … (응답 본문 그대로), state.json, manifest.json
// 인증키는 어떤 파일에도 기록하지 않습니다.

import { readFileSync, writeFileSync, mkdirSync, existsSync, readdirSync, rmSync, renameSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { gunzipSync, gzipSync } from 'node:zlib';
import { join, dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
export const OUT_DIR = 'data/raw/_shared/safetydata';
// SAFETYDATA_API_BASE는 시험용 모의 서버를 가리킬 때만 씁니다.
const BASE = process.env.SAFETYDATA_API_BASE || 'https://www.safetydata.go.kr';
export const PAGE_SIZE = 1000;
const PAUSE_MS = Number(process.env.SAFETYDATA_PAUSE_MS ?? 300); // 서버 부담을 줄이려고 요청 사이에 쉰다
const TIMEOUT_MS = Number(process.env.SAFETYDATA_TIMEOUT_MS ?? 60000);
const BACKOFF_S = [10, 30, 60, 120, 300];
const FORMAT = 1;

/**
 * 받을 자료. API 번호는 공개된 사용 예(github.com/Safe-Way/safe-route)에서 확인한 값이며 공식 명세로는 아직 확인하지 못했다.
 * 활용신청 화면의 번호와 다르면 환경 변수로 바꾼다.
 */
export const DATASETS = {
  streetlights: { api: 'DSSP-IF-00084', name: '공통POI(가로등)', keyEnv: 'SAFETYDATA_STREETLIGHT_KEY',
    apiEnv: 'SAFETYDATA_STREETLIGHT_API', portal: 'https://www.data.go.kr/data/15150668/openapi.do' },
  securitylights: { api: 'DSSP-IF-00083', name: '공통POI(보안등)', keyEnv: 'SAFETYDATA_SECURITYLIGHT_KEY',
    apiEnv: 'SAFETYDATA_SECURITYLIGHT_API', portal: 'https://www.data.go.kr/data/15150674/openapi.do' },
};

// 다시 시도해도 소용없는 응답 (인증키·호출 한도). 그 밖의 오류는 일시 오류로 보고 다시 시도한다.
const FATAL_REASONS = {
  20: '서비스 접근이 거부되었습니다 (활용신청 승인 여부를 확인해 주세요)',
  22: '오늘 호출 한도를 넘었습니다 (내일 같은 명령으로 이어 받습니다)',
  30: '등록되지 않은 인증키입니다 (자료마다 활용신청한 키인지 확인해 주세요)',
  31: '기한이 끝난 인증키입니다',
  32: '등록되지 않은 IP입니다',
};

export class FatalError extends Error {}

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
export const pageName = (n) => `p${String(n).padStart(5, '0')}.json.gz`;

/** 포털의 Encoding 키(%2B, %3D 포함)를 넣어도 한 번만 인코딩되도록 원래 키로 되돌린다. */
export function normalizeKey(key) {
  const k = String(key ?? '').trim();
  if (!/%[0-9A-Fa-f]{2}/.test(k)) return k;
  try {
    return decodeURIComponent(k);
  } catch {
    return k;
  }
}

/** 오늘 날짜 (사용자 PC 시간대). 하루 호출 횟수를 세는 단위. */
export function localDate(now = new Date()) {
  const p = (n) => String(n).padStart(2, '0');
  return `${now.getFullYear()}-${p(now.getMonth() + 1)}-${p(now.getDate())}`;
}

export function pageUrl(base, api, key, pageNo, numOfRows = PAGE_SIZE) {
  const u = new URL(`${base.replace(/\/$/, '')}/V2/api/${api}`);
  // 키 이름은 대문자 K (소문자 servicekey 는 400 오류라는 사용 예가 있다)
  u.searchParams.set('serviceKey', key);
  u.searchParams.set('returnType', 'json');
  u.searchParams.set('pageNo', String(pageNo));
  u.searchParams.set('numOfRows', String(numOfRows));
  return u.toString();
}

/**
 * 응답 본문 → { records, totalCount }. 응답 모양: { header: { resultCode, resultMsg, errorMsg }, totalCount?, body: [...] }.
 * 오류 코드는 FatalError(다시 시도해도 소용없음) 또는 Error(일시 오류).
 */
export function parsePage(text) {
  let json;
  try {
    json = JSON.parse(text);
  } catch {
    throw new Error(`JSON이 아닌 응답: ${String(text).slice(0, 120)}`);
  }
  const header = json?.header ?? json?.response?.header ?? {};
  const code = header.resultCode === undefined ? '' : String(header.resultCode).replace(/^0+(?=\d)/, '');
  if (code && code !== '0') {
    const msg = `${header.resultCode} ${header.errorMsg ?? header.resultMsg ?? ''}`.trim();
    if (FATAL_REASONS[Number(code)]) throw new FatalError(`${FATAL_REASONS[Number(code)]} — ${msg}`);
    throw new Error(`오류 응답: ${msg}`);
  }
  const body = json?.body ?? json?.response?.body;
  const records = Array.isArray(body) ? body
    : Array.isArray(body?.items?.item) ? body.items.item
      : Array.isArray(body?.items) ? body.items : null;
  if (records === null) {
    if (body === null || body === undefined) throw new Error(`자료가 없는 응답: ${String(text).slice(0, 120)}`);
    throw new Error(`알 수 없는 응답 모양: ${String(text).slice(0, 120)}`);
  }
  const total = Number(json?.totalCount ?? header.totalCount ?? body?.totalCount ?? json?.response?.body?.totalCount);
  return { records, totalCount: Number.isFinite(total) ? total : null };
}

async function fetchPage(fetchImpl, url, key, log, pauseMs = PAUSE_MS, backoffS = BACKOFF_S) {
  let attempt = 0;
  for (;;) {
    await sleep(pauseMs);
    let why;
    try {
      const res = await fetchImpl(url, { headers: { Accept: 'application/json' }, signal: AbortSignal.timeout(TIMEOUT_MS) });
      const text = await res.text();
      if (res.ok) {
        const page = parsePage(text);
        return { text, ...page };
      }
      if (res.status < 500 && res.status !== 429) throw new FatalError(`HTTP ${res.status}: ${text.slice(0, 160)}`);
      why = `HTTP ${res.status}`;
    } catch (err) {
      if (err instanceof FatalError) throw err;
      why = err?.name === 'TimeoutError' ? `${TIMEOUT_MS / 1000}초 동안 응답 없음` : String(err?.message ?? err);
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
  const tmp = `${path}.tmp`;
  writeFileSync(tmp, JSON.stringify(obj, null, 2) + '\n');
  renameSync(tmp, path);
}

/** 받은 쪽들로 manifest 를 만든다 (해시·건수·항목 이름). 제작 파이프라인은 complete 인 자료만 쓴다. */
export function writeManifest(dir, dataset, state) {
  const pagesDir = join(dir, 'pages');
  const names = existsSync(pagesDir) ? readdirSync(pagesDir).filter((n) => /^p\d{5}\.json\.gz$/.test(n)).sort() : [];
  const fields = new Set();
  const files = names.map((name) => {
    const gz = readFileSync(join(pagesDir, name));
    const { records } = parsePage(gunzipSync(gz).toString('utf8'));
    for (const r of records.slice(0, 50)) for (const k of Object.keys(r ?? {})) fields.add(k);
    const n = Number(name.slice(1, 6));
    return { name: `pages/${name}`, sha256: sha256(gz), count: records.length, fetchedOn: state.pages?.[n]?.fetchedOn ?? null };
  });
  const pages = state.totalCount === null || state.totalCount === undefined ? null : Math.ceil(state.totalCount / state.numOfRows);
  const fetched = files.map((f) => f.fetchedOn).filter(Boolean).sort();
  const manifest = {
    format: FORMAT,
    source: 'mois-safetydata-poi',
    dataset,
    name: DATASETS[dataset].name,
    api: state.api,
    numOfRows: state.numOfRows,
    totalCount: state.totalCount ?? null,
    totalCountChanged: !!state.totalCountChanged,
    pages,
    complete: pages !== null && files.length === pages,
    firstFetchedOn: fetched[0] ?? null,
    lastFetchedOn: fetched.at(-1) ?? null,
    fields: [...fields].sort(),
    files,
  };
  writeJson(join(dir, 'manifest.json'), manifest);
  return manifest;
}

/**
 * 자료 하나를 받는다. 이미 받은 쪽은 건너뛰고, 하루 한도(dailyLimit)에 닿으면 멈춘다.
 * 돌려주는 값: { manifest, calls, stoppedForQuota }
 */
export async function fetchDataset({ root = ROOT, dataset, key, api, base = BASE, fetchImpl = fetch,
  dailyLimit = 990, restart = false, today = localDate(), quotaId = dataset, log = console.log,
  pauseMs = PAUSE_MS, backoffS = BACKOFF_S }) {
  if (!DATASETS[dataset]) throw new Error(`알 수 없는 자료: ${dataset}`);
  if (!key) throw new FatalError(`${dataset}: 인증키가 없습니다 (.env.local 의 ${DATASETS[dataset].keyEnv} 또는 SAFETYDATA_KEY)`);
  const dir = join(root, OUT_DIR, dataset);
  const pagesDir = join(dir, 'pages');
  if (restart) rmSync(dir, { recursive: true, force: true });
  mkdirSync(pagesDir, { recursive: true });
  const statePath = join(dir, 'state.json');
  const state = readJson(statePath, { api, numOfRows: PAGE_SIZE, totalCount: null, pages: {} });
  if (state.api !== api || state.numOfRows !== PAGE_SIZE) {
    throw new FatalError(`${dataset}: 이미 받은 쪽의 API 번호·쪽 크기(${state.api}, ${state.numOfRows})가 지금 설정과 다릅니다. --restart 로 다시 받아 주세요.`);
  }
  // 하루 호출 한도는 인증키마다 있다. 키를 적은 환경 변수 이름(quotaId)으로 센다 — 키 자체는 기록하지 않는다.
  const quotaPath = join(root, OUT_DIR, 'quota.json');
  const quota = readJson(quotaPath, {});
  if (quota[quotaId]?.date !== today) quota[quotaId] = { date: today, calls: 0 };
  const save = () => writeJson(statePath, state);
  let calls = 0;
  let stoppedForQuota = false;

  const get = async (n) => {
    if (quota[quotaId].calls >= dailyLimit) {
      stoppedForQuota = true;
      return null;
    }
    quota[quotaId].calls += 1;
    calls += 1;
    writeJson(quotaPath, quota);
    const page = await fetchPage(fetchImpl, pageUrl(base, api, key, n), key, log, pauseMs, backoffS);
    if (page.totalCount !== null) {
      if (state.totalCount !== null && state.totalCount !== page.totalCount) {
        state.totalCountChanged = true;
        log(`        전체 건수가 바뀌었습니다: ${state.totalCount} → ${page.totalCount} (받는 사이에 자료가 갱신됨, 제작 때 같은 번호는 한 번만 씀)`);
      }
      state.totalCount = page.totalCount;
    }
    writeFileSync(join(pagesDir, pageName(n)), gzipSync(Buffer.from(page.text, 'utf8')));
    state.pages[n] = { fetchedOn: today, count: page.records.length };
    save();
    return page;
  };

  try {
    if (state.totalCount === null) {
      const first = await get(1);
      if (first && first.totalCount === null) {
        throw new FatalError(`${dataset}: 응답에 전체 건수(totalCount)가 없어 몇 쪽을 받아야 할지 알 수 없습니다. 응답 모양을 확인해 주세요.`);
      }
    }
    if (state.totalCount !== null) {
      const pages = Math.ceil(state.totalCount / state.numOfRows);
      log(`  ${dataset} (${api}): 전체 ${state.totalCount.toLocaleString()}건, ${pages}쪽`);
      for (let n = 1; n <= pages && !stoppedForQuota; n++) {
        if (existsSync(join(pagesDir, pageName(n)))) continue;
        const page = await get(n);
        if (page && n % 50 === 0) log(`    ${n}/${pages}쪽`);
        if (page && page.records.length === 0) {
          log(`    ${n}쪽이 비어 있습니다 — 전체 건수가 줄어든 것으로 보고 여기서 멈춥니다.`);
          state.totalCount = (n - 1) * state.numOfRows;
          state.totalCountChanged = true;
          save();
          break;
        }
      }
    }
  } finally {
    save();
  }
  const manifest = writeManifest(dir, dataset, state);
  return { manifest, calls, stoppedForQuota };
}

async function main(argv) {
  loadEnv(join(ROOT, '.env.local'));
  const restart = argv.includes('--restart');
  const names = argv.filter((a) => !a.startsWith('--'));
  const targets = names.length ? names : Object.keys(DATASETS);
  for (const t of targets) if (!DATASETS[t]) throw new FatalError(`알 수 없는 자료: ${t} (streetlights, securitylights)`);
  const dailyLimit = Number(process.env.SAFETYDATA_DAILY_LIMIT ?? 990);
  let unfinished = false;
  for (const dataset of targets) {
    const d = DATASETS[dataset];
    const keyEnv = process.env[d.keyEnv] ? d.keyEnv : 'SAFETYDATA_KEY';
    const key = normalizeKey(process.env[keyEnv]);
    const api = process.env[d.apiEnv] || d.api;
    console.log(`${d.name} 받기 (${api})`);
    try {
      const { manifest, calls, stoppedForQuota } = await fetchDataset({ dataset, key, api, dailyLimit, restart, quotaId: keyEnv });
      const got = manifest.files.length;
      console.log(`  이번에 ${calls}번 호출 · 받은 쪽 ${got}/${manifest.pages ?? '?'} · ` +
        (manifest.complete ? '모두 받음' : stoppedForQuota ? '오늘 한도에 닿아 멈춤 — 내일 같은 명령으로 이어 받습니다' : '덜 받음'));
      if (!manifest.complete) unfinished = true;
    } catch (err) {
      if (!(err instanceof FatalError)) throw err;
      console.error(`  ${redactKeys(err.message)}`);
      unfinished = true;
    }
  }
  if (!unfinished) console.log('모두 받았습니다. 제작: python -m mytown_pipeline index-safetydata 뒤 build');
  return unfinished ? 2 : 0;
}

function redactKeys(text) {
  let out = String(text);
  for (const name of ['SAFETYDATA_KEY', ...Object.values(DATASETS).map((d) => d.keyEnv)]) {
    const k = normalizeKey(process.env[name]);
    if (k) out = out.replaceAll(k, '<key>').replaceAll(encodeURIComponent(k), '<key>');
  }
  return out;
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main(process.argv.slice(2)).then((code) => process.exit(code), (err) => {
    console.error(redactKeys(err?.message ?? err));
    process.exit(1);
  });
}
