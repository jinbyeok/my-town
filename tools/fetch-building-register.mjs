#!/usr/bin/env node
// 건축HUB 건축물대장정보 서비스로 제작 대상 동의 표제부(건물 동별 높이·층수·용도)를 내려받습니다 (ADR-0009).
// 사용자 PC에서 실행합니다(에이전트 작업 환경에서는 공공데이터포털 API를 인증키로 호출하지 않음).
//
//   node tools/fetch-building-register.mjs regions/<지역 ID>    한 동
//   node tools/fetch-building-register.mjs --all                법정동 코드를 알 수 있는 모든 동
//   node tools/fetch-building-register.mjs --all --force        이미 받은 동도 다시 받기
//
// PowerShell에서 npm run 으로 실행하면 '--'가 사라져 --all 이 전달되지 않으므로 node 로 직접 실행합니다.
// 서버가 바쁘면(503, 일시 오류) 쉬었다가 다시 시도하고, 그래도 안 되면 그 동만 실패로 남깁니다.
// 같은 명령을 다시 실행하면 이미 받은 동(manifest의 format 2, 오류 없음)은 건너뜁니다.
//
// 인증키는 저장소 루트의 .env.local 에 둡니다(저장소에 올라가지 않음, SE-05).
//   DATA_GO_KR_KEY=공공데이터포털 일반 인증키 (Decoding 키. Encoding 키를 넣어도 됩니다)
//
// 결과: data/raw/<시도>/<시군구>/<구>/<동>/building-register/title.json, manifest.json (폴더는 region.json 의 parents·name, ADR-0024)
// 인증키는 어떤 파일에도 기록하지 않습니다.

import { readFileSync, writeFileSync, mkdirSync, existsSync, readdirSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { join, dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { regionRawDir } from './region-paths.mjs';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
// BLDRGST_API_BASE는 시험용 모의 서버를 가리킬 때만 씁니다.
const BASE = process.env.BLDRGST_API_BASE || 'https://apis.data.go.kr/1613000/BldRgstHubService';
const PAGE_SIZE = 100;
const MAX_PAGES = 1000;
const PAUSE_MS = Number(process.env.BLDRGST_PAUSE_MS ?? 1000); // 서버 부담을 줄이려고 요청 사이에 쉰다
const TIMEOUT_MS = Number(process.env.BLDRGST_TIMEOUT_MS ?? 60000);
const BACKOFF_S = [10, 30, 60, 120, 300];
const FORMAT = 2; // 2: 관리번호(mgmBldrgstPk)를 문자열로 보존한 형식

function loadEnv(path) {
  if (!existsSync(path)) return;
  for (const line of readFileSync(path, 'utf8').split(/\r?\n/)) {
    const m = line.match(/^\s*([A-Z0-9_]+)\s*=\s*(.*?)\s*$/);
    if (m && !line.trim().startsWith('#') && process.env[m[1]] === undefined) {
      process.env[m[1]] = m[2].replace(/^["']|["']$/g, '');
    }
  }
}

const sha256 = (text) => createHash('sha256').update(text).digest('hex');
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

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

/** 법정동 코드(읍면동 8자리 또는 10자리) → 대장 조회용 시군구코드·법정동코드. */
export function codeParts(code) {
  const c = String(code ?? '').trim();
  if (!/^\d{8}$|^\d{10}$/.test(c)) throw new Error(`법정동 코드가 8자리나 10자리 숫자가 아닙니다: ${c || '(없음)'}`);
  return { sigunguCd: c.slice(0, 5), bjdongCd: c.length === 8 ? `${c.slice(5)}00` : c.slice(5) };
}

/**
 * 16자리 이상 정수 값을 문자열로 바꾼다. 관리번호(mgmBldrgstPk)가 22자리 숫자로 오는 행이 있는데,
 * 그대로 JSON.parse 하면 정밀도를 잃어 서로 다른 건물이 같은 번호가 되고 중복 제거에서 사라진다.
 */
export function keepBigIntegers(text) {
  return String(text).replace(/("[A-Za-z0-9_]+"\s*:\s*)(-?\d{16,})(?=\s*[,}])/g, '$1"$2"');
}

// 다시 시도해도 소용없는 오류 (인증키·호출 한도). 그 밖의 오류는 일시 오류로 보고 다시 시도한다.
const FATAL_REASONS = {
  20: '서비스 접근이 거부되었습니다 (활용신청 승인 여부를 확인해 주세요)',
  22: '오늘 호출 한도를 넘었습니다 (내일 다시 실행하거나 포털에서 트래픽 증가를 신청해 주세요)',
  30: '등록되지 않은 인증키입니다',
  31: '기한이 끝난 인증키입니다',
  32: '등록되지 않은 IP입니다',
};

/** 응답 본문 → { items, totalCount }. 오류 응답(XML·오류 코드)은 예외로 알린다(fatal: 다시 시도해도 안 됨). */
export function parseBody(text) {
  const t = String(text).trim();
  if (!t.startsWith('{')) {
    const tag = (name) => t.match(new RegExp(`<${name}>([^<]*)<`))?.[1]?.trim() || '';
    const reason = tag('returnReasonCode') || tag('resultCode');
    const msg = [tag('returnAuthMsg'), tag('errMsg'), tag('resultMsg')].filter(Boolean).join(' / ');
    const fatal = FATAL_REASONS[Number(reason)];
    const detail = fatal ?? (msg || t.replace(/\s+/g, ' ').slice(0, 160) || '빈 응답');
    throw Object.assign(new Error(`API 오류${reason ? ` ${reason}` : ''}: ${detail}`), { fatal: Boolean(fatal) });
  }
  let r;
  try {
    r = JSON.parse(keepBigIntegers(t))?.response;
  } catch {
    throw new Error(`API 오류: 응답이 끝까지 오지 않았습니다 (${t.length}자)`);
  }
  const code = r?.header?.resultCode;
  if (code !== '00') {
    const fatal = FATAL_REASONS[Number(code)];
    throw Object.assign(new Error(`API 오류: ${code ?? '?'} ${fatal ?? r?.header?.resultMsg ?? t.slice(0, 160)}`),
      { fatal: Boolean(fatal) });
  }
  const item = r.body?.items?.item;
  const items = item == null ? [] : Array.isArray(item) ? item : [item];
  return { items, totalCount: Number(r.body?.totalCount ?? items.length) };
}

/** 저장용 정리: 쪽 번호에 따라 달라지는 순번(rnum)을 빼고, PK로 중복을 없애 PK 순으로 정렬한다. */
export function tidy(items) {
  const byPk = new Map();
  for (const it of items) {
    const rest = { ...it };
    delete rest.rnum;
    byPk.set(String(rest.mgmBldrgstPk ?? JSON.stringify(rest)), rest);
  }
  return [...byPk.entries()].sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0)).map(([, v]) => v);
}

function redact(text, key) {
  let out = String(text);
  for (const k of [key, encodeURIComponent(key)]) if (k) out = out.replaceAll(k, '<key>');
  return out;
}

/** 한 쪽 받기: 503·시간 초과·일시 오류 응답은 쉬었다가 다시 시도한다. */
async function fetchPage(url, key, label) {
  for (let attempt = 0; ; attempt += 1) {
    await sleep(PAUSE_MS);
    let why;
    try {
      const res = await fetch(url, { headers: { Accept: 'application/json' }, signal: AbortSignal.timeout(TIMEOUT_MS) });
      const text = await res.text();
      if (res.ok) return parseBody(text);
      if (res.status < 500 && res.status !== 429) throw Object.assign(new Error(`HTTP ${res.status}: ${text.slice(0, 160)}`), { fatal: true });
      why = `HTTP ${res.status}`;
    } catch (err) {
      if (err?.fatal) throw err;
      why = err?.name === 'TimeoutError' ? `${TIMEOUT_MS / 1000}초 동안 응답 없음` : String(err?.cause?.message ?? err?.message ?? err);
    }
    if (attempt >= BACKOFF_S.length) throw new Error(`공공데이터포털이 응답하지 않습니다 (${redact(why, key)}). 나중에 같은 명령을 다시 실행해 주세요.`);
    console.log(`        ${label}: ${redact(why, key).slice(0, 100)} — ${BACKOFF_S[attempt]}초 뒤 다시 시도`);
    await sleep(BACKOFF_S[attempt] * 1000);
  }
}

async function fetchTitle({ sigunguCd, bjdongCd }, key) {
  const all = [];
  const requests = [];
  let totalCount = 0;
  for (let page = 1; page <= MAX_PAGES; page += 1) {
    const u = new URL(`${BASE}/getBrTitleInfo`);
    for (const [k, v] of Object.entries({ sigunguCd, bjdongCd, numOfRows: PAGE_SIZE, pageNo: page, _type: 'json' })) {
      u.searchParams.set(k, String(v));
    }
    requests.push(u.toString());
    u.searchParams.set('serviceKey', key);
    const { items, totalCount: total } = await fetchPage(u.toString(), key, `${page}쪽`);
    totalCount = total;
    all.push(...items);
    if (items.length === 0 || all.length >= total) break;
  }
  return { items: tidy(all), totalCount, requests };
}

function readJson(path) {
  return existsSync(path) ? JSON.parse(readFileSync(path, 'utf8')) : null;
}

/** 법정동 코드: 지역 설정 → 받아 둔 경계(emd_cd) → 제작 상태 순으로 찾는다. */
function regionCode(region) {
  if (region.code) return String(region.code);
  const boundary = readJson(join(regionRawDir(ROOT, region), 'vworld', 'boundary.geojson'));
  const emd = boundary?.features?.[0]?.properties?.emd_cd;
  if (emd) return String(emd);
  const status = readJson(join(ROOT, 'registers', 'production-status.json'));
  return status?.regions?.[region.id]?.code ?? null;
}

/** 이미 오류 없이 새 형식으로 받은 동인지. */
function isComplete(region) {
  const dir = join(regionRawDir(ROOT, region), 'building-register');
  const m = readJson(join(dir, 'manifest.json'));
  return Boolean(m && m.format === FORMAT && !(m.errors ?? []).length && existsSync(join(dir, 'title.json')));
}

async function fetchRegion(region, key) {
  const code = regionCode(region);
  if (!code) throw new Error(`${region.id}: 법정동 코드를 찾지 못했습니다. region.json 에 "code"를 적거나 브이월드 원자료를 먼저 받아 주세요.`);
  const query = codeParts(code);
  const outDir = join(regionRawDir(ROOT, region), 'building-register');
  mkdirSync(outDir, { recursive: true });
  const { items, totalCount, requests } = await fetchTitle(query, key);
  const text = JSON.stringify({ items });
  writeFileSync(join(outDir, 'title.json'), text);
  const errors = [];
  if (items.length !== totalCount) {
    errors.push({ message: `받은 행 ${items.length}건이 전체 ${totalCount}건과 다릅니다. 다시 실행해 주세요.` });
  }
  const manifest = {
    region: region.id,
    format: FORMAT,
    source: '건축HUB 건축물대장정보 서비스 표제부 (국토교통부)',
    fetchedAt: new Date().toISOString(),
    query,
    totalCount,
    files: [{ name: 'title.json', sha256: sha256(text), bytes: Buffer.byteLength(text), count: items.length }],
    requests,
    errors,
  };
  writeFileSync(join(outDir, 'manifest.json'), JSON.stringify(manifest, null, 2));
  return { manifest, items };
}

function summary(items) {
  const filled = (k) => items.filter((it) => Number(it[k]) > 0).length;
  return `표제부 ${items.length}건 (높이 있음 ${filled('heit')}, 지상층수 있음 ${filled('grndFlrCnt')})`;
}

async function main() {
  loadEnv(join(ROOT, '.env.local'));
  const key = normalizeKey(process.env.DATA_GO_KR_KEY);
  if (!key) {
    console.error('DATA_GO_KR_KEY가 없습니다. 저장소 루트의 .env.local 에 DATA_GO_KR_KEY=인증키 를 적어 주세요 (docs/data-acquisition.md 5절).');
    process.exit(1);
  }
  const args = process.argv.slice(2);
  let dirs;
  if (args.includes('--all')) {
    dirs = readdirSync(join(ROOT, 'regions'), { withFileTypes: true })
      .filter((d) => d.isDirectory() && !d.name.startsWith('_') && existsSync(join(ROOT, 'regions', d.name, 'region.json')))
      .map((d) => join(ROOT, 'regions', d.name))
      .sort();
  } else {
    dirs = [resolve(ROOT, args.find((a) => !a.startsWith('--')) ?? 'regions/seongnam-bundang-gumi')];
  }
  const force = args.includes('--force');
  let failed = 0;
  let skipped = 0;
  for (const dir of dirs) {
    const region = JSON.parse(readFileSync(join(dir, 'region.json'), 'utf8'));
    if (!force && dirs.length > 1 && isComplete(region)) {
      skipped += 1;
      continue;
    }
    try {
      const { manifest: m, items } = await fetchRegion(region, key);
      console.log(`${region.parents.join(' ')} ${region.name} (${m.query.sigunguCd}-${m.query.bjdongCd}): ${summary(items)}`);
      for (const e of m.errors) console.log(`        주의 — ${e.message}`);
      if (m.errors.length) failed += 1;
    } catch (err) {
      failed += 1;
      console.log(`${region.id}: 실패 — ${redact(err.message ?? err, key)}`);
      if (err?.fatal) break; // 인증키·호출 한도 문제는 다른 동도 같으므로 멈춘다
    }
  }
  console.log(`\n완료:${dirs.length}개 동 중 실패 ${failed}개${skipped ? `, 이미 받아 건너뜀 ${skipped}개` : ''}`);
  if (failed) {
    console.log('같은 명령을 다시 실행하면 실패한 동만 다시 받습니다.');
    process.exit(1);
  }
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main().catch((err) => {
    console.error(redact(err.message ?? err, normalizeKey(process.env.DATA_GO_KR_KEY)));
    process.exit(1);
  });
}
