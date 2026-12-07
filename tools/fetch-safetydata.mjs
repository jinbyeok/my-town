#!/usr/bin/env node
// 재난안전데이터 공유플랫폼(행정안전부) '공통POI' 가로등·보안등 위치를 전국 단위로 내려받습니다 (ADR-0016).
// 사용자 PC에서 실행합니다(에이전트 작업 환경에서는 인증키로 국내 API를 호출하지 않음).
//
//   node tools/fetch-safetydata.mjs --region seongnam-bundang-gumi   구미동의 가로등·보안등 (동별, 몇 번만 호출)
//   node tools/fetch-safetydata.mjs --region gumi,jeongja            여러 동 (regions/ 의 ID, 앞의 '시-구-' 는 줄여도 됨)
//   node tools/fetch-safetydata.mjs --all-regions                    regions/ 의 모든 동
//   node tools/fetch-safetydata.mjs streetlights --emd 41135114      자료 하나, 읍면동코드(법정동 8자리)로
//   node tools/fetch-safetydata.mjs                                  전국 한 벌 (며칠 걸림 — 동별 받기를 쓸 수 없을 때만)
//       --restart   이미 받은 쪽을 버리고 처음부터 다시 받기 (자료를 새로 고칠 때)
//
// 공식 명세(재난안전데이터 공유플랫폼 자료 상세, 2026-12-08 확인)의 요청 변수 emdCd(읍면동코드)로 동마다 받습니다.
// 응답의 STDG_EMD_CD 가 요청한 코드와 맞는지 검사해, API가 emdCd 를 무시하면 멈춥니다(그때는 전국 받기).
// 받은 동은 제작할 때 함께 색인되고, 동 빌드는 자기 동 코드를 받은 자료만 씁니다. 화면을 열 때 API를 부르지 않습니다
// (인증키 보호, SE-05). 인증키마다 하루 호출 한도가 있어(기본 990번에서 멈춤) 넘으면 다음 날 같은 명령으로 이어 받습니다.
//
// 인증키는 저장소 루트의 .env.local 에 둡니다(저장소에 올라가지 않음). 자료마다 활용신청해 받은 키:
//   SAFETYDATA_STREETLIGHT_KEY=가로등 인증키
//   SAFETYDATA_SECURITYLIGHT_KEY=보안등 인증키
//   (두 자료에 같은 키를 쓰면 SAFETYDATA_KEY 하나만 적어도 됩니다)
// API 번호가 바뀌었으면 SAFETYDATA_STREETLIGHT_API=DSSP-IF-xxxxx 처럼 고쳐 적습니다.
//
// 결과: data/raw/_shared/safetydata/<자료>/emd/<읍면동코드>/pages/p00001.json.gz … (응답 본문 그대로), state.json, manifest.json
//       전국 받기는 data/raw/_shared/safetydata/<자료>/pages/ …
// '등록되지 않은 IP'(오류 32)가 나면 활용신청의 IP를 지금 공인 IP로 고치거나 *.*.*.* 로 적습니다(포털 FAQ).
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
// 동 하나의 등이 이보다 많으면 emdCd 가 걸러지지 않은 것으로 본다 (전국 가로등은 수백만 건, 동 하나는 수천 건)
const MAX_EMD_COUNT = 50000;

/**
 * 받을 자료. API 번호는 재난안전데이터 공유플랫폼 자료 상세(dataSn 75·74)의 'URL 주소'로 확인했다(2026-12-08).
 * 바뀌면 환경 변수로 바꾼다. emdFilter: 요청 변수 emdCd 로 동마다 거를 수 있는지. 보안등은 명세에 없고, 2026-12-08 시험에서
 * emdCd·STDG_EMD_CD·STDG_SGG_CD 등 어떤 이름으로 보내도 전국(950,629건)이 그대로 와서 전국으로 받는다(1,000건씩 약 951번, 하루 안).
 */
export const DATASETS = {
  streetlights: { api: 'DSSP-IF-00084', name: '공통POI(가로등)', keyEnv: 'SAFETYDATA_STREETLIGHT_KEY',
    apiEnv: 'SAFETYDATA_STREETLIGHT_API', portal: 'https://www.safetydata.go.kr/disaster-data/view?dataSn=75', emdFilter: true },
  securitylights: { api: 'DSSP-IF-00083', name: '공통POI(보안등)', keyEnv: 'SAFETYDATA_SECURITYLIGHT_KEY',
    apiEnv: 'SAFETYDATA_SECURITYLIGHT_API', portal: 'https://www.safetydata.go.kr/disaster-data/view?dataSn=74', emdFilter: false },
};

// 다시 시도해도 소용없는 응답 (인증키·호출 한도). 그 밖의 오류는 일시 오류로 보고 다시 시도한다.
const FATAL_REASONS = {
  20: '서비스 접근이 거부되었습니다 (활용신청 승인 여부를 확인해 주세요)',
  22: '오늘 호출 한도를 넘었습니다 (내일 같은 명령으로 이어 받습니다)',
  30: '등록되지 않은 인증키입니다 (자료마다 활용신청한 키인지 확인해 주세요)',
  31: '기한이 끝난 인증키입니다',
  32: '등록되지 않은 IP입니다 (재난안전데이터 공유플랫폼 마이페이지의 활용신청에 지금 PC의 공인 IP를 적거나 *.*.*.* 로 적어 주세요.'
    + ' 공유기·와이파이 환경에서는 PC에 보이는 사설 IP가 아니라 공인 IP여야 하며, 가정용 회선은 공인 IP가 바뀔 수 있습니다)',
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
// 0건이어도 첫 쪽(빈 응답)은 받아 둔다 — 등이 없는 동도 '받았음'으로 남기기 위해
const pageCount = (total, rows) => Math.max(1, Math.ceil(total / rows));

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

export function pageUrl(base, api, key, pageNo, numOfRows = PAGE_SIZE, emd = null) {
  const u = new URL(`${base.replace(/\/$/, '')}/V2/api/${api}`);
  // 키 이름은 대문자 K (소문자 servicekey 는 400 오류라는 사용 예가 있다)
  u.searchParams.set('serviceKey', key);
  u.searchParams.set('returnType', 'json');
  u.searchParams.set('pageNo', String(pageNo));
  u.searchParams.set('numOfRows', String(numOfRows));
  if (emd) u.searchParams.set('emdCd', emd);
  return u.toString();
}

/** 행의 법정동 읍면동코드 (응답 항목 STDG_EMD_CD, 8자리). 없으면 null. */
export function recordEmd(r) {
  const v = r?.STDG_EMD_CD ?? r?.stdg_emd_cd;
  const s = v === undefined || v === null ? '' : String(v).trim();
  return s ? s : null;
}

/** 이 행이 요청한 읍면동(8자리 또는 10자리 코드)의 것인지. 코드가 없는 행은 판단하지 않는다(null). */
export function emdMatches(r, emd) {
  const c = recordEmd(r);
  if (c === null) return null;
  const want = String(emd).slice(0, 8);
  return c.slice(0, 8) === want;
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
  const tmp = `${path}.${process.pid}.tmp`;
  writeFileSync(tmp, JSON.stringify(obj, null, 2) + '\n');
  renameSync(tmp, path);
}

/** 받은 쪽들로 manifest 를 만든다 (해시·건수·항목 이름). 제작 파이프라인은 complete 인 자료만 쓴다. */
export function writeManifest(dir, dataset, state) {
  const pagesDir = join(dir, 'pages');
  const names = existsSync(pagesDir) ? readdirSync(pagesDir).filter((n) => /^p\d{5}\.json\.gz$/.test(n)).sort() : [];
  const fields = new Set();
  const ids = new Set();
  const emdCounts = {};
  const files = names.map((name) => {
    const gz = readFileSync(join(pagesDir, name));
    const { records } = parsePage(gunzipSync(gz).toString('utf8'));
    for (const r of records.slice(0, 50)) for (const k of Object.keys(r ?? {})) fields.add(k);
    for (const r of records) {
      if (r?.SN !== undefined && r?.SN !== null) ids.add(String(r.SN));
      const c = recordEmd(r) ?? '(없음)';
      emdCounts[c] = (emdCounts[c] ?? 0) + 1;
    }
    const n = Number(name.slice(1, 6));
    return { name: `pages/${name}`, sha256: sha256(gz), count: records.length, fetchedOn: state.pages?.[n]?.fetchedOn ?? null };
  });
  const pages = state.totalCount === null || state.totalCount === undefined ? null : pageCount(state.totalCount, state.numOfRows);
  const fetched = files.map((f) => f.fetchedOn).filter(Boolean).sort();
  const manifest = {
    format: FORMAT,
    source: 'mois-safetydata-poi',
    dataset,
    name: DATASETS[dataset].name,
    api: state.api,
    // 동별 받기: 요청 변수 emdCd. 전국 받기면 null
    emdCd: state.emdCd ?? null,
    numOfRows: state.numOfRows,
    totalCount: state.totalCount ?? null,
    totalCountChanged: !!state.totalCountChanged,
    pages,
    complete: pages !== null && files.length === pages,
    firstFetchedOn: fetched[0] ?? null,
    lastFetchedOn: fetched.at(-1) ?? null,
    fields: [...fields].sort(),
    // 서로 다른 일련번호 수. 이 API는 정렬을 보장하지 않아(포털 FAQ) 여러 쪽이면 쪽 사이에 겹치거나 빠질 수 있다
    uniqueIds: ids.size,
    // 받은 행의 법정동 읍면동코드별 건수 (동별 받기가 제대로 걸렀는지 확인용)
    emdCounts: Object.fromEntries(Object.entries(emdCounts).sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))),
    files,
  };
  writeJson(join(dir, 'manifest.json'), manifest);
  return manifest;
}

/**
 * 동별 받기의 첫 쪽 검사: API가 emdCd 로 거르지 않으면(다른 동 행이 섞이면) 받은 것을 버리고 멈춘다.
 * 행에 STDG_EMD_CD 가 없으면 판단할 수 없어 그대로 둔다(manifest 의 emdCounts 로 확인).
 */
function checkEmdFilter(records, totalCount, emd, dataset, dir) {
  const judged = records.map((r) => emdMatches(r, emd)).filter((v) => v !== null);
  const foreign = judged.filter((v) => v === false).length;
  if (totalCount !== null && totalCount > MAX_EMD_COUNT) {
    rmSync(dir, { recursive: true, force: true });
    throw new FatalError(`${dataset}: emdCd=${emd} 로 요청했는데 전체 ${totalCount.toLocaleString()}건이라 동 하나로 보기 어렵습니다 — `
      + '이 API는 읍면동코드로 거르지 않는 것으로 보입니다. 전국 받기(--region 없이)로 받아 주세요.');
  }
  if (judged.length && foreign) {
    rmSync(dir, { recursive: true, force: true });
    throw new FatalError(`${dataset}: emdCd=${emd} 로 요청했는데 다른 동의 행이 ${foreign}/${judged.length}건 섞여 왔습니다 — `
      + '이 API는 읍면동코드로 거르지 않는 것으로 보입니다. 전국 받기(--region 없이)로 받아 주세요.');
  }
}

/**
 * 자료 하나를 받는다. 이미 받은 쪽은 건너뛰고, 하루 한도(dailyLimit)에 닿으면 멈춘다.
 * 돌려주는 값: { manifest, calls, stoppedForQuota }
 */
export async function fetchDataset({ root = ROOT, dataset, key, api, base = BASE, fetchImpl = fetch,
  dailyLimit = 990, restart = false, today = localDate(), quotaId = dataset, log = console.log,
  pauseMs = PAUSE_MS, backoffS = BACKOFF_S, emd = null }) {
  if (!DATASETS[dataset]) throw new Error(`알 수 없는 자료: ${dataset}`);
  if (!key) throw new FatalError(`${dataset}: 인증키가 없습니다 (.env.local 의 ${DATASETS[dataset].keyEnv} 또는 SAFETYDATA_KEY)`);
  if (emd !== null && !/^\d{8}(\d{2})?$/.test(String(emd))) throw new FatalError(`읍면동코드는 법정동 코드 8자리(또는 10자리)여야 합니다: ${emd}`);
  const dir = emd ? join(root, OUT_DIR, dataset, 'emd', String(emd)) : join(root, OUT_DIR, dataset);
  const pagesDir = join(dir, 'pages');
  if (restart) rmSync(dir, { recursive: true, force: true });
  mkdirSync(pagesDir, { recursive: true });
  const statePath = join(dir, 'state.json');
  const state = readJson(statePath, { api, emdCd: emd ? String(emd) : null, numOfRows: PAGE_SIZE, totalCount: null, pages: {} });
  if (state.api !== api || state.numOfRows !== PAGE_SIZE || (state.emdCd ?? null) !== (emd ? String(emd) : null)) {
    throw new FatalError(`${dataset}: 이미 받은 쪽의 API 번호·쪽 크기(${state.api}, ${state.numOfRows})가 지금 설정과 다릅니다. --restart 로 다시 받아 주세요.`);
  }
  // 하루 호출 한도는 인증키마다 있다. 키를 적은 환경 변수 이름(quotaId)으로 센다 — 키 자체는 기록하지 않는다.
  // 키마다 파일을 따로 둬서 가로등·보안등을 동시에 받아도 서로 덮어쓰지 않는다.
  const quotaPath = join(root, OUT_DIR, `quota-${quotaId}.json`);
  const legacy = readJson(join(root, OUT_DIR, 'quota.json'), {});
  const quota = readJson(quotaPath, legacy[quotaId] ? { [quotaId]: legacy[quotaId] } : {});
  if (quota[quotaId]?.date !== today) quota[quotaId] = { date: today, calls: 0 };
  const save = () => { if (existsSync(dir)) writeJson(statePath, state); }; // 동별 검사에 걸려 지운 폴더는 다시 만들지 않는다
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
    const page = await fetchPage(fetchImpl, pageUrl(base, api, key, n, PAGE_SIZE, emd), key, log, pauseMs, backoffS);
    if (emd && n === 1) checkEmdFilter(page.records, page.totalCount, emd, dataset, dir);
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
    if (emd && state.totalCount !== null && !existsSync(join(pagesDir, pageName(1)))) state.totalCount = null;
    if (state.totalCount === null) {
      const first = await get(1);
      if (first && first.totalCount === null) {
        throw new FatalError(`${dataset}: 응답에 전체 건수(totalCount)가 없어 몇 쪽을 받아야 할지 알 수 없습니다. 응답 모양을 확인해 주세요.`);
      }
    }
    if (state.totalCount !== null) {
      const pages = pageCount(state.totalCount, state.numOfRows);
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
  if (manifest.complete && manifest.totalCount !== null && manifest.uniqueIds < manifest.totalCount) {
    log(`    받은 서로 다른 일련번호 ${manifest.uniqueIds}개 < 전체 ${manifest.totalCount}건 — 쪽 사이에 겹친 행이 있습니다`
      + ' (이 API는 정렬을 보장하지 않음). 빠진 행이 많으면 --restart 로 다시 받아 주세요.');
  }
  return { manifest, calls, stoppedForQuota };
}

/** regions/<ID>/region.json 의 법정동 코드. ID 는 끝부분만 줘도 된다(gumi → seongnam-bundang-gumi). */
export function resolveRegions(root, names) {
  const all = readdirSync(join(root, 'regions'), { withFileTypes: true })
    .filter((d) => d.isDirectory() && existsSync(join(root, 'regions', d.name, 'region.json')))
    .map((d) => d.name).sort();
  return names.map((name) => {
    const id = all.includes(name) ? name : all.filter((a) => a.endsWith(`-${name}`));
    const pick = Array.isArray(id) ? (id.length === 1 ? id[0] : null) : id;
    if (!pick) throw new FatalError(`지역을 찾지 못했습니다: ${name}${Array.isArray(id) && id.length > 1 ? ` (후보: ${id.join(', ')})` : ''}`);
    const cfg = JSON.parse(readFileSync(join(root, 'regions', pick, 'region.json'), 'utf8'));
    if (!/^\d{8}$/.test(String(cfg.code ?? ''))) throw new FatalError(`${pick}: region.json 에 법정동 코드(code, 8자리)가 없습니다`);
    return { id: pick, name: cfg.name, code: String(cfg.code) };
  });
}

export function allRegionIds(root) {
  return readdirSync(join(root, 'regions'), { withFileTypes: true })
    .filter((d) => d.isDirectory() && !d.name.startsWith('_') && existsSync(join(root, 'regions', d.name, 'region.json')))
    .map((d) => d.name).sort();
}

/** 명령줄: 자료 이름(위치 인자), --region a,b (여러 번), --all-regions, --emd 코드, --restart */
export function parseArgs(argv) {
  const out = { datasets: [], regions: [], emd: [], allRegions: false, restart: false };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    const value = () => {
      const v = a.includes('=') ? a.slice(a.indexOf('=') + 1) : argv[++i];
      if (!v) throw new FatalError(`${a} 뒤에 값이 필요합니다`);
      return v.split(',').map((s) => s.trim()).filter(Boolean);
    };
    if (a === '--restart') out.restart = true;
    else if (a === '--all-regions') out.allRegions = true;
    else if (a === '--region' || a.startsWith('--region=')) out.regions.push(...value());
    else if (a === '--emd' || a.startsWith('--emd=')) out.emd.push(...value());
    else if (a.startsWith('--')) throw new FatalError(`알 수 없는 옵션: ${a}`);
    else out.datasets.push(a);
  }
  return out;
}

async function main(argv) {
  loadEnv(join(ROOT, '.env.local'));
  const opts = parseArgs(argv);
  const targets = opts.datasets.length ? opts.datasets : Object.keys(DATASETS);
  for (const t of targets) if (!DATASETS[t]) throw new FatalError(`알 수 없는 자료: ${t} (streetlights, securitylights)`);
  // 받을 단위: 동(읍면동코드) 목록, 또는 전국 한 벌(null)
  const units = [
    ...resolveRegions(ROOT, opts.allRegions ? allRegionIds(ROOT) : opts.regions).map((r) => ({ label: `${r.name}(${r.code})`, emd: r.code })),
    ...opts.emd.map((c) => ({ label: c, emd: c })),
  ];
  if (!units.length) units.push({ label: '전국', emd: null });
  const dailyLimit = Number(process.env.SAFETYDATA_DAILY_LIMIT ?? 990);
  let unfinished = false;
  for (const dataset of targets) {
    const d = DATASETS[dataset];
    const keyEnv = process.env[d.keyEnv] ? d.keyEnv : 'SAFETYDATA_KEY';
    const key = normalizeKey(process.env[keyEnv]);
    const api = process.env[d.apiEnv] || d.api;
    console.log(`${d.name} 받기 (${api})`);
    // 동으로 거를 수 없는 자료는 동을 줘도 전국 한 벌을 받는다 (한 번 받으면 모든 동이 함께 씀)
    const dsUnits = d.emdFilter || units.every((u) => u.emd === null) ? units : [{ label: '전국 (이 자료는 동으로 거를 수 없음)', emd: null }];
    for (const unit of dsUnits) {
      try {
        const { manifest, calls, stoppedForQuota } = await fetchDataset({ dataset, key, api, dailyLimit,
          restart: opts.restart, quotaId: keyEnv, emd: unit.emd, log: unit.emd ? () => {} : console.log });
        const got = manifest.files.length;
        console.log(`  ${unit.label}: ${manifest.totalCount ?? '?'}건 · 이번에 ${calls}번 호출 · 받은 쪽 ${got}/${manifest.pages ?? '?'} · ` +
          (manifest.complete ? '모두 받음' : stoppedForQuota ? '오늘 한도에 닿아 멈춤 — 내일 같은 명령으로 이어 받습니다' : '덜 받음'));
        if (!manifest.complete) unfinished = true;
        if (stoppedForQuota) break;
      } catch (err) {
        if (!(err instanceof FatalError)) throw err;
        console.error(`  ${unit.label}: ${redactKeys(err.message)}`);
        unfinished = true;
        if (/IP|인증키|접근이 거부|한도|거르지 않는/.test(err.message)) break; // 같은 키로 다음 동을 불러도 같은 오류
      }
    }
  }
  if (!unfinished) console.log('모두 받았습니다. 제작: python -m mytown_pipeline build --region regions/<지역 ID> (색인은 build 가 먼저 만듦)');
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
