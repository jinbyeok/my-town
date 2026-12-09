import { mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { afterEach, describe, expect, it } from 'vitest';
import {
  cityCandidates, createRelay, createRelayFromEnv, parseTagoItems, parseViaRoutes, toVehicle,
} from './relay.mjs';

const KEY = 'TEST+KEY/=';
const tago = (items, code = '00') => JSON.stringify({ response: { header: { resultCode: code, resultMsg: 'x' },
  body: { items: items.length ? { item: items.length === 1 ? items[0] : items } : '' } } });
const gbis = (list, code = 0) => JSON.stringify({ response: { msgHeader: { resultCode: code }, msgBody: list ? { busRouteList: list } : null } });
const bus = (no, lon = 127.11, lat = 37.34) => ({ vehicleno: no, gpslong: lon, gpslati: lat, nodeord: 3, nodeid: 'N3', nodenm: '시험정류소', routenm: '시험1', routetp: '일반' });

/** 가짜 공공데이터포털 (시험 값). routes: GBIS 경유노선, buses: { 'cityCode:routeId': [버스] } */
function fakePortal({ routes = [], buses = {}, cities = [{ citycode: '31020', cityname: '성남시' }, { citycode: '31190', cityname: '용인시' }] } = {}) {
  const calls = [];
  const impl = async (url) => {
    const u = new URL(url);
    calls.push(u);
    if (u.searchParams.get('serviceKey') !== KEY) {
      return new Response('<OpenAPI_ServiceResponse><cmmMsgHeader><returnReasonCode>30</returnReasonCode></cmmMsgHeader></OpenAPI_ServiceResponse>');
    }
    if (u.pathname.endsWith('/getCtyCodeList')) return new Response(tago(cities));
    if (u.pathname.endsWith('/getBusStationViaRouteListv2')) return new Response(gbis(routes));
    if (u.pathname.endsWith('/getRouteAcctoBusLcList')) {
      return new Response(tago(buses[`${u.searchParams.get('cityCode')}:${u.searchParams.get('routeId')}`] ?? []));
    }
    return new Response('no', { status: 404 });
  };
  return { impl, calls };
}

function clock(start = Date.parse('2026-12-09T10:00:00+09:00')) {
  let t = start;
  const now = () => t;
  now.advance = (ms) => { t += ms; };
  return now;
}

const dirs = [];
afterEach(() => {
  while (dirs.length) rmSync(dirs.pop(), { recursive: true, force: true });
});

describe('응답 읽기', () => {
  it('TAGO 목록·한 대·없음·관문 오류를 구별한다', () => {
    expect(parseTagoItems(tago([bus('A'), bus('B')]))).toHaveLength(2);
    expect(parseTagoItems(tago([bus('A')]))).toHaveLength(1);
    expect(parseTagoItems(tago([]))).toEqual([]);
    expect(parseTagoItems(tago([], '03'))).toEqual([]);
    expect(() => parseTagoItems('<OpenAPI_ServiceResponse><cmmMsgHeader><returnReasonCode>22</returnReasonCode></cmmMsgHeader></OpenAPI_ServiceResponse>'))
      .toThrow(expect.objectContaining({ status: 'quota' }));
    expect(() => parseTagoItems(tago([], '30'))).toThrow(expect.objectContaining({ status: 'denied' }));
    expect(() => parseTagoItems('{"response":{')).toThrow(expect.objectContaining({ status: 'error' }));
  });

  it('좌표가 없거나 대한민국 밖인 버스는 뺀다', () => {
    expect(toVehicle(bus('A'))).toMatchObject({ id: 'A', lon: 127.11, lat: 37.34, nodeOrd: 3, nodeName: '시험정류소' });
    expect(toVehicle({ ...bus('A'), gpslati: '' })).toBeNull();
    expect(toVehicle({ ...bus('A'), gpslong: 0 })).toBeNull();
    expect(toVehicle({ ...bus(''), vehicleno: null })).toBeNull();
  });

  it('경유노선은 노선 이름의 숫자 순, 결과 없음은 빈 목록', () => {
    const routes = parseViaRoutes(gbis([{ routeId: 200000002, routeName: '100' }, { routeId: 200000001, routeName: '9' }, { routeId: 200000003, routeName: '9-1' },
      { routeId: 'x', routeName: '잘못' }]));
    expect(routes.map((r) => r.routeName)).toEqual(['9', '9-1', '100']);
    expect(parseViaRoutes(gbis(null, 4))).toEqual([]);
    expect(() => parseViaRoutes(gbis(null, 8))).toThrow(expect.objectContaining({ status: 'quota' }));
  });

  it('운행지역 이름으로 TAGO 도시 후보를 고른다', () => {
    const cities = [{ code: '31020', name: '성남시' }, { code: '31190', name: '용인시' }];
    expect(cityCandidates('용인,성남', cities)).toEqual(['31190', '31020']);
    expect(cityCandidates('서울,성남', cities, ['31020', '99'])).toEqual(['31020', '99']);
    expect(cityCandidates('', cities)).toEqual([]);
  });
});

describe('중계', () => {
  const ROUTE = '200000001';

  it('노선마다 pollS 안에는 한 번만 부르고, 동시에 와도 한 번만 부른다', async () => {
    const now = clock();
    const portal = fakePortal({ buses: { [`31020:GGB${ROUTE}`]: [bus('A'), bus('B', 127.111)] } });
    const relay = createRelay({ key: KEY, fetchImpl: portal.impl, now, pollS: 30 });
    const [a, b, c] = await Promise.all([1, 2, 3].map(() => relay.routeVehicles(ROUTE, '성남')));
    expect(a.status).toBe('ok');
    expect(a.cityCode).toBe('31020');
    expect(a.vehicles.map((v) => v.id)).toEqual(['A', 'B']);
    expect(b).toEqual(a);
    expect(c.vehicles).toHaveLength(2);
    const located = portal.calls.filter((u) => u.pathname.endsWith('getRouteAcctoBusLcList'));
    expect(located).toHaveLength(1);
    now.advance(10000);
    const cached = await relay.routeVehicles(ROUTE, '성남');
    expect(cached.ageMs).toBe(10000);
    now.advance(25000);
    await relay.routeVehicles(ROUTE, '성남');
    expect(portal.calls.filter((u) => u.pathname.endsWith('getRouteAcctoBusLcList'))).toHaveLength(2);
    expect(portal.calls.filter((u) => u.pathname.endsWith('getCtyCodeList'))).toHaveLength(1);
  });

  it('도시 후보를 차례로 써 보고 버스가 나온 도시를 기억한다', async () => {
    const now = clock();
    const portal = fakePortal({ buses: { [`31190:GGB${ROUTE}`]: [bus('Y')] } });
    const relay = createRelay({ key: KEY, fetchImpl: portal.impl, now, pollS: 30 });
    const first = await relay.routeVehicles(ROUTE, '성남,용인');
    expect(first).toMatchObject({ status: 'ok', cityCode: '31190' });
    expect(portal.calls.filter((u) => u.pathname.endsWith('getRouteAcctoBusLcList')).map((u) => u.searchParams.get('cityCode')))
      .toEqual(['31020', '31190']);
    now.advance(31000);
    await relay.routeVehicles(ROUTE, '성남,용인');
    expect(portal.calls.filter((u) => u.pathname.endsWith('getRouteAcctoBusLcList')).map((u) => u.searchParams.get('cityCode')))
      .toEqual(['31020', '31190', '31190']);
  });

  it('버스가 없으면 5분 동안 다시 부르지 않는다', async () => {
    const now = clock();
    const portal = fakePortal();
    const relay = createRelay({ key: KEY, fetchImpl: portal.impl, now, pollS: 30 });
    const got = await relay.routeVehicles(ROUTE, '성남');
    expect(got.status).toBe('empty');
    now.advance(120000);
    expect((await relay.routeVehicles(ROUTE, '성남')).status).toBe('empty');
    expect(portal.calls.filter((u) => u.pathname.endsWith('getRouteAcctoBusLcList'))).toHaveLength(1);
  });

  it('하루 한도에 닿으면 부르지 않고, 날짜가 바뀌면 다시 센다 (파일에 남김)', async () => {
    const dir = mkdtempSync(join(tmpdir(), 'relay-'));
    dirs.push(dir);
    const quotaPath = join(dir, 'quota.json');
    const now = clock();
    const portal = fakePortal({ routes: [{ routeId: ROUTE, routeName: '1' }] });
    const relay = createRelay({ key: KEY, fetchImpl: portal.impl, now, limits: { tago: 5, gbis: 1 }, quotaPath });
    expect((await relay.stopRoutes('200000100')).status).toBe('ok');
    const blocked = await relay.stopRoutes('200000101');
    expect(blocked.status).toBe('quota');
    expect(portal.calls).toHaveLength(1);
    expect(JSON.parse(readFileSync(quotaPath, 'utf8')).calls.gbis).toBe(1);
    // 다시 켜도 이어 센다
    const again = createRelay({ key: KEY, fetchImpl: portal.impl, now, limits: { tago: 5, gbis: 1 }, quotaPath });
    expect((await again.stopRoutes('200000102')).status).toBe('quota');
    now.advance(24 * 3600 * 1000);
    expect((await again.stopRoutes('200000103')).status).toBe('ok');
    expect(again.status().quota.gbis).toEqual({ calls: 1, limit: 1 });
  });

  it('인증키 오류는 멈춤으로 알리고, 응답·기록 어디에도 인증키를 싣지 않는다', async () => {
    const logs = [];
    const leaky = async (url) => { throw new Error(`connect failed ${url}`); };
    const relay = createRelay({ key: KEY, fetchImpl: leaky, log: (m) => logs.push(m) });
    const got = await relay.stopRoutes('200000100');
    expect(got.status).toBe('error');
    const all = JSON.stringify(got) + logs.join('\n');
    expect(all).not.toContain(KEY);
    expect(all).not.toContain(encodeURIComponent(KEY));
    expect(all).toContain('<key>');
    const denied = createRelay({ key: 'WRONG', fetchImpl: fakePortal().impl });
    expect((await denied.stopRoutes('200000100')).status).toBe('denied');
  });

  it('인증키가 없으면 부르지 않는다', async () => {
    const portal = fakePortal();
    const relay = createRelay({ key: '', fetchImpl: portal.impl });
    expect((await relay.routeVehicles(ROUTE, '성남')).status).toBe('disabled');
    expect(relay.status().enabled).toBe(false);
    expect(portal.calls).toHaveLength(0);
  });

  it('주소를 나눠 처리하고 잘못된 값은 부르지 않는다', async () => {
    const portal = fakePortal({ routes: [{ routeId: ROUTE, routeName: '1', regionName: '성남' }] });
    const relay = createRelay({ key: KEY, fetchImpl: portal.impl });
    const call = async (url) => {
      const res = { headers: {}, setHeader(k, v) { this.headers[k] = v; }, end(body) { this.body = body; } };
      let passed = false;
      await relay.handle({ url, method: 'GET' }, res, () => { passed = true; });
      return passed ? 'next' : { code: res.statusCode, body: JSON.parse(res.body), cache: res.headers['Cache-Control'] };
    };
    expect(await call('/tiles/current.json')).toBe('next');
    const r = await call('/live/bus/stops/200000100/routes');
    expect(r.code).toBe(200);
    expect(r.cache).toBe('no-store');
    expect(r.body.routes[0]).toMatchObject({ routeId: ROUTE, routeName: '1', region: '성남' });
    expect((await call('/live/bus/stops/..%2F..%2Fetc/routes')).body.status).toBe('invalid');
    expect((await call(`/live/bus/routes/${ROUTE}/vehicles?region=%3Cscript%3E`)).body.status).toBe('invalid');
    expect((await call('/live/status')).body.quota.tago.calls).toBe(0);
    expect((await call('/live/nothing')).code).toBe(404);
    expect(portal.calls).toHaveLength(1);
  });
});

describe('시험용 가짜 자료', () => {
  it('LIVE_BUS_MOCK 이면 공공데이터포털 없이 중심 근처의 가짜 버스를 준다', async () => {
    const relay = createRelayFromEnv({ root: tmpdir(), env: { LIVE_BUS_MOCK: '127.2,37.4' }, log: () => {} });
    expect(relay.status()).toMatchObject({ enabled: true, mock: true });
    const routes = await relay.stopRoutes('200000100');
    expect(routes.routes.map((r) => r.routeName)).toEqual(['시험1', '시험2']);
    const got = await relay.routeVehicles(routes.routes[0].routeId, routes.routes[0].region);
    expect(got.status).toBe('ok');
    expect(got.mock).toBe(true);
    expect(got.vehicles).toHaveLength(4);
    for (const v of got.vehicles) {
      expect(Math.abs(v.lon - 127.2)).toBeLessThan(0.01);
      expect(Math.abs(v.lat - 37.4)).toBeLessThan(0.01);
    }
  });
});
