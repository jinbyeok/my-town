// 실시간 버스 중계 (ADR-0021).
//
// 인증키를 가진 이 서버가 공공데이터포털 API를 대신 부르고, 한 번 받은 결과를 모든 화면에 나눠 준다. 브라우저에는
// 인증키가 가지 않는다(SE-05). 화면이 묻지 않는 노선은 부르지 않고, 같은 노선은 pollS 초 안에 다시 부르지 않으며,
// API마다 하루 호출 수를 세어 한도에 닿으면 멈춘다 (공공데이터포털 개발계정 한도 보호).
//
//   GET /live/status                                  켜짐 여부, 오늘 호출 수와 한도
//   GET /live/bus/stops/<정류소아이디>/routes         정류소를 지나는 노선 (경기도_정류소 조회 — 정류소경유노선 목록조회)
//   GET /live/bus/routes/<노선아이디>/vehicles?region= 노선의 버스 위치 (국토교통부 TAGO 버스위치정보 — 노선별버스위치 목록조회)
//
// 노선아이디·정류소아이디는 경기버스정보(GBIS) ID다. TAGO는 도시 코드와 TAGO 노선 ID를 요구하므로, 도시는 TAGO 도시코드
// 목록에서 노선 운행지역 이름으로 찾고 노선 ID는 GBIS ID 앞에 접두사(기본 GGB, 확인 전)를 붙인다 — 실제 값은
// probe.mjs 로 확인한다.

import { existsSync, mkdirSync, readFileSync, renameSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { createMockFetch } from './mock.mjs';

export const TAGO_BASE = 'https://apis.data.go.kr/1613000';
export const GBIS_BASE = 'https://apis.data.go.kr/6410000';
export const TAGO_LOCATION = 'BusLcInfoInqireService/getRouteAcctoBusLcList';
export const TAGO_CITIES = 'BusLcInfoInqireService/getCtyCodeList';
export const GBIS_VIA_ROUTES = 'busstationservice/v2/getBusStationViaRouteListv2';
/** 자료 대장(registers/data-sources.yaml) ID */
export const SOURCES = { location: 'tago-bus-location', routes: 'gg-bus-stations' };

const ID_PATTERN = /^\d{6,12}$/;
const REGION_PATTERN = /^[가-힣A-Za-z0-9 ,·]{0,80}$/;
const LON_RANGE = [124, 132];
const LAT_RANGE = [33, 39];
const TIMEOUT_MS = 10000;

// 공공데이터포털 관문 오류 (returnReasonCode, TAGO resultCode 도 같은 번호). 다시 불러도 소용없다.
const DENIED = {
  12: '서비스가 없거나 폐기되었습니다',
  20: '서비스 접근이 거부되었습니다 (활용신청 승인 여부 확인)',
  22: '오늘 호출 한도를 넘었습니다 (공공데이터포털)',
  30: '등록되지 않은 인증키입니다 (이 API를 활용신청했는지 확인)',
  31: '기한이 끝난 인증키입니다',
  32: '등록되지 않은 IP입니다',
};

export class UpstreamError extends Error {
  /** @param {string} message @param {'denied'|'quota'|'error'} status */
  constructor(message, status = 'error') {
    super(message);
    this.status = status;
  }
}

/** 인증키를 %XX 로 적었으면 풀어 쓴다 (URLSearchParams 가 다시 인코딩한다). */
export function normalizeKey(key) {
  const k = String(key ?? '').trim();
  if (!/%[0-9A-Fa-f]{2}/.test(k)) return k;
  try {
    return decodeURIComponent(k);
  } catch {
    return k;
  }
}

/** 로컬 날짜 YYYY-MM-DD (공공데이터포털 하루 한도는 날짜가 바뀌면 초기화된다) */
export function localDate(ms) {
  const d = new Date(ms);
  const p = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}

function gatewayCheck(text) {
  const t = String(text).trim();
  const tag = (name) => t.match(new RegExp(`<${name}>([^<]*)<`))?.[1]?.trim() || '';
  let reason;
  let msg;
  if (t.startsWith('<')) {
    reason = tag('returnReasonCode');
    msg = tag('returnAuthMsg') || tag('errMsg');
    if (!reason) throw new UpstreamError(`JSON이 아닌 응답: ${t.replace(/\s+/g, ' ').slice(0, 100)}`);
  } else {
    let json;
    try {
      json = JSON.parse(t);
    } catch {
      throw new UpstreamError(`응답이 끝까지 오지 않았습니다 (${t.length}자)`);
    }
    const gw = json?.OpenAPI_ServiceResponse?.cmmMsgHeader;
    if (!gw) return json;
    reason = String(gw.returnReasonCode ?? '');
    msg = String(gw.returnAuthMsg ?? gw.errMsg ?? '');
  }
  const code = Number(reason);
  if (DENIED[code]) throw new UpstreamError(`${DENIED[code]} — ${reason} ${msg}`.trim(), code === 22 ? 'quota' : 'denied');
  throw new UpstreamError(`공공데이터포털 오류 ${reason} ${msg}`.trim());
}

const asList = (v) => (Array.isArray(v) ? v : v && typeof v === 'object' ? [v] : []);
const text = (v) => {
  if (v === null || v === undefined) return null;
  const s = String(v).trim();
  return s && s.toLowerCase() !== 'null' ? s : null;
};

/** TAGO 응답 → item 목록. 결과 없음(03)은 빈 목록. */
export function parseTagoItems(body) {
  const json = gatewayCheck(body);
  const header = json?.response?.header;
  if (!header) throw new UpstreamError(`알 수 없는 TAGO 응답: ${String(body).slice(0, 100)}`);
  const code = Number(header.resultCode);
  if (code === 3) return [];
  if (code !== 0) {
    const msg = `${header.resultCode} ${header.resultMsg ?? ''}`.trim();
    if (DENIED[code]) throw new UpstreamError(`${DENIED[code]} — ${msg}`, code === 22 ? 'quota' : 'denied');
    throw new UpstreamError(`TAGO 오류 ${msg}`);
  }
  return asList(json.response.body?.items?.item);
}

/** TAGO 노선별버스위치 item → 화면에 보낼 버스. 좌표(옵션 항목)가 없거나 대한민국 밖이면 null. */
export function toVehicle(item) {
  const lon = Number(item?.gpslong);
  const lat = Number(item?.gpslati);
  if (!Number.isFinite(lon) || !Number.isFinite(lat) || lon < LON_RANGE[0] || lon > LON_RANGE[1]
    || lat < LAT_RANGE[0] || lat > LAT_RANGE[1]) return null;
  const id = text(item.vehicleno);
  if (!id) return null;
  const ord = Number(item.nodeord);
  return {
    id,
    lon: Math.round(lon * 1e7) / 1e7,
    lat: Math.round(lat * 1e7) / 1e7,
    nodeOrd: Number.isFinite(ord) ? ord : null,
    nodeId: text(item.nodeid),
    nodeName: text(item.nodenm),
    routeName: text(item.routenm),
    routeType: text(item.routetp),
  };
}

/** 경기버스정보 정류소경유노선 응답 → 노선 목록 (노선 이름 순). 결과 없음(4)은 빈 목록. */
export function parseViaRoutes(body) {
  const json = gatewayCheck(body);
  const header = json?.response?.msgHeader;
  if (!header) throw new UpstreamError(`알 수 없는 경기버스정보 응답: ${String(body).slice(0, 100)}`);
  const code = Number(header.resultCode);
  if (code === 4) return [];
  if (code !== 0) {
    const msg = `${header.resultCode} ${header.resultMessage ?? ''}`.trim();
    if (code === 8) throw new UpstreamError(`요청 제한 횟수를 넘었습니다 — ${msg}`, 'quota');
    if ([5, 6, 7].includes(code)) throw new UpstreamError(`인증키 오류 — ${msg}`, 'denied');
    throw new UpstreamError(`경기버스정보 오류 ${msg}`);
  }
  const routes = [];
  for (const r of asList(json.response.msgBody?.busRouteList)) {
    const routeId = text(r.routeId);
    if (!routeId || !ID_PATTERN.test(routeId)) continue;
    routes.push({
      routeId,
      routeName: text(r.routeName) ?? routeId,
      routeType: text(r.routeTypeName) ?? text(r.routeTypeCd),
      typeCode: text(r.routeTypeCd),
      destination: text(r.routeDestName),
      region: text(r.regionName),
    });
  }
  return routes.sort((a, b) => a.routeName.localeCompare(b.routeName, 'ko', { numeric: true }) || a.routeId.localeCompare(b.routeId));
}

/** TAGO 도시코드 목록 응답 → [{ code, name }] */
export function parseCities(body) {
  return parseTagoItems(body)
    .map((c) => ({ code: text(c.citycode), name: text(c.cityname) }))
    .filter((c) => c.code && c.name);
}

/**
 * 노선 운행지역 이름("성남,용인" 등)으로 TAGO 도시 코드 후보를 고른다 (지역 이름 순서대로, 겹치면 하나).
 * 이름이 도시 이름의 앞부분과 같으면(성남 → 성남시) 그 도시다. fallback 은 뒤에 붙인다.
 */
export function cityCandidates(region, cities, fallback = []) {
  const out = [];
  for (const name of String(region ?? '').split(/[,·\s]+/).map((s) => s.trim()).filter(Boolean)) {
    const hit = cities.find((c) => c.name === name || c.name.startsWith(name));
    if (hit && !out.includes(hit.code)) out.push(hit.code);
  }
  for (const code of fallback) if (code && !out.includes(code)) out.push(code);
  return out;
}

/**
 * 중계기. handle(req, res, next) 는 node:http·connect(Vite) 미들웨어로 쓴다.
 * fetchImpl·now 는 시험용. quotaPath 를 주면 하루 호출 수를 파일에 남겨 다시 켜도 이어 센다.
 */
export function createRelay({
  key,
  fetchImpl = fetch,
  now = Date.now,
  pollS = 30,
  limits = { tago: 900, gbis: 200 },
  fallbackCities = [],
  routePrefix = 'GGB',
  quotaPath = null,
  mock = false,
  log = () => {},
  tagoBase = TAGO_BASE,
  gbisBase = GBIS_BASE,
} = {}) {
  const serviceKey = normalizeKey(key);
  const cache = new Map(); // 키 → { until, value }
  const inflight = new Map();
  const routeCity = new Map(); // 노선 → { code, until } (버스가 나온 도시)
  let quota = readQuota();

  function readQuota() {
    try {
      if (quotaPath && existsSync(quotaPath)) return JSON.parse(readFileSync(quotaPath, 'utf8'));
    } catch { /* 깨진 파일이면 새로 센다 */ }
    return { date: localDate(now()), calls: {} };
  }

  function saveQuota() {
    if (!quotaPath) return;
    mkdirSync(dirname(quotaPath), { recursive: true });
    const tmp = `${quotaPath}.${process.pid}.tmp`;
    writeFileSync(tmp, JSON.stringify(quota, null, 2) + '\n');
    renameSync(tmp, quotaPath);
  }

  function quotaState() {
    const today = localDate(now());
    if (quota.date !== today) quota = { date: today, calls: {} };
    return Object.fromEntries(Object.entries(limits).map(([api, limit]) => [api, { calls: quota.calls[api] ?? 0, limit }]));
  }

  const redact = (s) => {
    let out = String(s);
    if (serviceKey) out = out.replaceAll(serviceKey, '<key>').replaceAll(encodeURIComponent(serviceKey), '<key>');
    return out;
  };

  /** 한도를 세고 부른다. 한도에 닿았으면 부르지 않고 'quota'. */
  async function call(api, url) {
    const q = quotaState()[api];
    if (q.calls >= q.limit) throw new UpstreamError(`오늘 호출 한도(${q.limit}번)에 닿아 멈췄습니다 — 내일 다시 이어집니다`, 'quota');
    quota.calls[api] = q.calls + 1;
    saveQuota();
    url.searchParams.set('serviceKey', serviceKey);
    let res;
    try {
      res = await fetchImpl(url.toString(), { headers: { Accept: 'application/json' }, signal: AbortSignal.timeout(TIMEOUT_MS) });
    } catch (err) {
      throw new UpstreamError(redact(err?.name === 'TimeoutError' ? '응답 없음 (10초)' : err?.cause?.message ?? err?.message ?? err));
    }
    const body = await res.text();
    if (!res.ok) {
      gatewayCheck(body); // 관문은 인증키·한도 오류를 HTTP 오류와 함께 본문에 적는다
      throw new UpstreamError(`HTTP ${res.status}`);
    }
    return body;
  }

  /** 같은 키의 요청은 한 번만 부르고 ttl 동안 결과를 나눠 준다. 오류도 잠시 담아 둔다(재시도 폭주 방지). */
  async function cached(cacheKey, ttlMs, load) {
    const hit = cache.get(cacheKey);
    if (hit && hit.until > now()) return { ...hit.value, ageMs: now() - hit.at };
    if (inflight.has(cacheKey)) return inflight.get(cacheKey);
    const p = (async () => {
      let value;
      let ttl = ttlMs;
      try {
        value = await load();
        if (value.ttlMs !== undefined) {
          ttl = value.ttlMs;
          delete value.ttlMs;
        }
      } catch (err) {
        const status = err instanceof UpstreamError ? err.status : 'error';
        value = { status, note: redact(err?.message ?? err) };
        ttl = status === 'error' ? 15000 : 60000;
        log(`중계 오류 (${cacheKey}): ${value.note}`);
      }
      cache.set(cacheKey, { at: now(), until: now() + ttl, value });
      return { ...value, ageMs: 0 };
    })().finally(() => inflight.delete(cacheKey));
    inflight.set(cacheKey, p);
    return p;
  }

  async function cities() {
    const got = await cached('cities', 24 * 3600 * 1000, async () => {
      const url = new URL(`${tagoBase}/${TAGO_CITIES}`);
      url.searchParams.set('_type', 'json');
      return { status: 'ok', cities: parseCities(await call('tago', url)) };
    });
    return got.cities ?? [];
  }

  /** 정류소를 지나는 노선 */
  async function stopRoutes(stationId) {
    if (!ID_PATTERN.test(String(stationId))) return { status: 'invalid', note: '정류소아이디가 아닙니다' };
    if (!serviceKey && !mock) return { status: 'disabled', note: '중계 서버에 인증키(DATA_GO_KR_KEY)가 없습니다' };
    const out = await cached(`routes:${stationId}`, 6 * 3600 * 1000, async () => {
      const url = new URL(`${gbisBase}/${GBIS_VIA_ROUTES}`);
      url.searchParams.set('format', 'json');
      url.searchParams.set('stationId', stationId);
      return { status: 'ok', routes: parseViaRoutes(await call('gbis', url)) };
    });
    return { stationId, source: SOURCES.routes, mock, ...out };
  }

  async function tagoVehicles(routeId, cityCode) {
    const url = new URL(`${tagoBase}/${TAGO_LOCATION}`);
    url.searchParams.set('_type', 'json');
    url.searchParams.set('cityCode', cityCode);
    url.searchParams.set('routeId', `${routePrefix}${routeId}`);
    url.searchParams.set('numOfRows', '200');
    url.searchParams.set('pageNo', '1');
    return parseTagoItems(await call('tago', url));
  }

  /** 노선의 버스 위치. 도시 코드는 운행지역 이름으로 고른 후보를 차례로 써 보고, 버스가 나온 도시를 하루 기억한다. */
  async function routeVehicles(routeId, region = '') {
    if (!ID_PATTERN.test(String(routeId))) return { status: 'invalid', note: '노선아이디가 아닙니다' };
    if (!REGION_PATTERN.test(String(region))) return { status: 'invalid', note: '운행지역 이름이 올바르지 않습니다' };
    if (!serviceKey && !mock) return { status: 'disabled', note: '중계 서버에 인증키(DATA_GO_KR_KEY)가 없습니다' };
    const out = await cached(`vehicles:${routeId}`, pollS * 1000, async () => {
      const known = routeCity.get(routeId);
      const candidates = known && known.until > now() ? [known.code]
        : cityCandidates(region, await cities(), fallbackCities).slice(0, 3);
      if (!candidates.length) {
        return { status: 'unavailable', vehicles: [], ttlMs: 300000,
          note: 'TAGO 도시 코드를 정하지 못했습니다 (도시코드 목록을 받지 못했고 TAGO_CITY_CODES 도 없음)' };
      }
      for (const code of candidates) {
        const items = await tagoVehicles(routeId, code);
        if (!items.length) continue;
        routeCity.set(routeId, { code, until: now() + 24 * 3600 * 1000 });
        const vehicles = items.map(toVehicle).filter(Boolean);
        const seen = new Set();
        const unique = vehicles.filter((v) => !seen.has(v.id) && seen.add(v.id));
        return { status: 'ok', cityCode: code, vehicles: unique, counts: { items: items.length, noPosition: items.length - vehicles.length } };
      }
      // 버스가 하나도 없다: 운행 시간이 아니거나, 도시 코드·노선 ID 를 맞히지 못했다. 5분 동안 다시 부르지 않는다
      return { status: 'empty', vehicles: [], ttlMs: known ? pollS * 1000 : 300000, tried: candidates,
        note: known ? '지금 운행 중인 버스가 없습니다'
          : '버스가 없습니다 — 운행 시간이 아니거나 TAGO 노선 ID·도시 코드가 맞지 않습니다 (npm run live:probe 로 확인)' };
    });
    return { routeId, source: SOURCES.location, pollS, mock, ...out };
  }

  function status() {
    return { enabled: Boolean(serviceKey) || mock, mock, pollS, date: localDate(now()), quota: quotaState() };
  }

  function send(res, code, body) {
    res.statusCode = code;
    res.setHeader('Content-Type', 'application/json; charset=utf-8');
    res.setHeader('Cache-Control', 'no-store');
    res.end(JSON.stringify(body));
  }

  async function handle(req, res, next) {
    const url = new URL(req.url ?? '/', 'http://relay.local');
    if (!url.pathname.startsWith('/live/')) return next ? next() : send(res, 404, { status: 'notFound' });
    if (req.method !== 'GET') return send(res, 405, { status: 'method' });
    try {
      if (url.pathname === '/live/status') return send(res, 200, status());
      let m = url.pathname.match(/^\/live\/bus\/stops\/([^/]+)\/routes$/);
      if (m) return send(res, 200, await stopRoutes(decodeURIComponent(m[1])));
      m = url.pathname.match(/^\/live\/bus\/routes\/([^/]+)\/vehicles$/);
      if (m) return send(res, 200, await routeVehicles(decodeURIComponent(m[1]), url.searchParams.get('region') ?? ''));
      return send(res, 404, { status: 'notFound' });
    } catch (err) {
      log(`중계 처리 오류: ${redact(err?.stack ?? err)}`);
      return send(res, 500, { status: 'error', note: '중계 서버 오류' });
    }
  }

  return { handle, stopRoutes, routeVehicles, cities, status };
}

/** 저장소 루트 .env.local 의 값 (이미 있는 환경 변수가 먼저) */
export function loadEnv(path) {
  const out = {};
  if (!existsSync(path)) return out;
  for (const line of readFileSync(path, 'utf8').split(/\r?\n/)) {
    const m = line.match(/^\s*([A-Z0-9_]+)\s*=\s*(.*?)\s*$/);
    if (m && !line.trim().startsWith('#')) out[m[1]] = m[2].replace(/^["']|["']$/g, '');
  }
  return out;
}

/**
 * 환경 변수로 중계기를 만든다 (개발 서버·단독 서버 공용).
 *   DATA_GO_KR_KEY        공공데이터포털 인증키 (TAGO 버스위치정보·경기도_정류소 조회 활용신청)
 *   LIVE_BUS_POLL_S       노선마다 다시 부르는 간격 (기본 30초)
 *   LIVE_TAGO_DAILY_LIMIT TAGO 버스위치정보 하루 호출 수 (기본 900)
 *   LIVE_GBIS_DAILY_LIMIT 경기도_정류소 조회 하루 호출 수 (기본 200 — 정류소 받기 도구와 한도를 나눠 씀)
 *   TAGO_CITY_CODES       운행지역으로 도시를 못 찾을 때 쓸 TAGO 도시 코드 (쉼표, 확인 전에는 비워 둠)
 *   TAGO_ROUTE_PREFIX     GBIS 노선 ID 앞에 붙여 TAGO 노선 ID를 만드는 접두사 (기본 GGB, 확인 전)
 *   LIVE_BUS_MOCK         1 이면 공공데이터포털을 부르지 않고 시험용 가짜 버스를 준다 (화면 확인용, 경도,위도 를 주면 그 근처)
 */
export function createRelayFromEnv({ root, env = process.env, log = console.log } = {}) {
  const file = loadEnv(join(root, '.env.local'));
  const get = (name) => env[name] ?? file[name];
  const num = (name, d) => {
    const v = Number(get(name));
    return Number.isFinite(v) && v > 0 ? v : d;
  };
  const mockSpec = get('LIVE_BUS_MOCK');
  const mock = Boolean(mockSpec && mockSpec !== '0');
  const center = mock && /^[\d.]+,[\d.]+$/.test(mockSpec) ? mockSpec.split(',').map(Number) : undefined;
  return createRelay({
    key: mock ? 'MOCK' : get('DATA_GO_KR_KEY'),
    fetchImpl: mock ? createMockFetch({ center }) : fetch,
    mock,
    pollS: Math.max(10, num('LIVE_BUS_POLL_S', 30)),
    limits: { tago: num('LIVE_TAGO_DAILY_LIMIT', 900), gbis: num('LIVE_GBIS_DAILY_LIMIT', 200) },
    fallbackCities: String(get('TAGO_CITY_CODES') ?? '').split(',').map((s) => s.trim()).filter(Boolean),
    routePrefix: get('TAGO_ROUTE_PREFIX') ?? 'GGB',
    quotaPath: mock ? null : join(root, 'data', 'cache', 'live', 'quota.json'),
    log,
  });
}
