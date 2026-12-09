import { existsSync, mkdtempSync, readFileSync, readdirSync, rmSync, unlinkSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { gunzipSync } from 'node:zlib';
import { afterEach, describe, expect, it } from 'vitest';
import {
  FatalError, GRID, OUT_DIR, cellCenter, cellCoverM, cellName, cellUrl, cellsForGeometry, fetchStations, parseArgs,
  parseStations, rectIntersectsPolygon,
} from './fetch-gbis.mjs';

const KEY = 'TEST+KEY/=';
const quiet = () => {};
const fast = { log: quiet, pauseMs: 0, backoffS: [0, 0] };

/** 경위도 사각형 동 경계 (시험용) */
const box = (x0, y0, x1, y1) => ({ type: 'Polygon', coordinates: [[[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]] });
// 칸 경계에 맞춘 작은 동: 경도 2칸 × 위도 1칸 안쪽 (경계에서 EDGE 만큼 바깥 칸은 닿지 않게)
const A = { id: 'test-a', name: '가동', code: '41135901', geometry: box(20336.2 / 160, 7466.2 / 200, 20337.8 / 160, 7466.8 / 200) };
// 가동과 칸 하나(20337_7466)를 함께 쓰는 이웃 동
const B = { id: 'test-b', name: '나동', code: '41135902', geometry: box(20337.2 / 160, 7466.2 / 200, 20338.8 / 160, 7466.8 / 200) };

/**
 * 가짜 경기버스정보 서버: 칸 중심에서 부르면 그 칸의 시험 정류소를 준다 (실제 정류소가 아닌 시험 값).
 * empty: 결과 없음(코드 4)으로 답할 칸, fail: 칸별 일시 오류 횟수, gateway: 관문 오류 사유 코드
 */
function fakeServer({ empty = [], fail = {}, gateway = null } = {}) {
  const calls = [];
  const impl = async (url) => {
    const u = new URL(url);
    calls.push(u);
    if (gateway) {
      return new Response(`<OpenAPI_ServiceResponse><cmmMsgHeader><returnReasonCode>${gateway}</returnReasonCode>`
        + '<returnAuthMsg>ERROR</returnAuthMsg></cmmMsgHeader></OpenAPI_ServiceResponse>', { status: 403 });
    }
    if (u.searchParams.get('serviceKey') !== KEY) {
      return new Response(JSON.stringify({ response: { msgHeader: { resultCode: 6, resultMessage: '등록되지 않은 키' } } }));
    }
    const i = Math.floor(Number(u.searchParams.get('x')) * GRID.lonCellsPerDeg);
    const j = Math.floor(Number(u.searchParams.get('y')) * GRID.latCellsPerDeg);
    const name = cellName(i, j);
    if (fail[name]) {
      fail[name] -= 1;
      return new Response('busy', { status: 503 });
    }
    if (empty.includes(name)) {
      return new Response(JSON.stringify({ response: { comMsgHeader: '', msgHeader: { resultCode: 4, resultMessage: '결과가 존재하지 않습니다.' } } }));
    }
    const [lon, lat] = cellCenter(i, j);
    const list = [0, 1].map((k) => ({ stationId: `${i}${j}${k}`, stationName: `시험${name}-${k}`, mobileNo: ` 0${k}000`,
      centerYn: 'N', regionName: '성남', x: lon + k * 1e-4, y: lat, distance: 10 + k }));
    return new Response(JSON.stringify({ response: { comMsgHeader: '', msgHeader: { resultCode: 0 }, msgBody: { busStationAroundList: list } } }));
  };
  return { impl, calls };
}

const dirs = [];
function tempRoot() {
  const d = mkdtempSync(join(tmpdir(), 'gbis-'));
  dirs.push(d);
  return d;
}
afterEach(() => {
  while (dirs.length) rmSync(dirs.pop(), { recursive: true, force: true });
});
const manifestOf = (root) => JSON.parse(readFileSync(join(root, OUT_DIR, 'manifest.json'), 'utf8'));

describe('칸 격자', () => {
  it('칸 전체가 조회 반경 안에 든다 (대한민국 위도)', () => {
    for (const lat of [33, 35.5, 37.4, 38.6]) expect(cellCoverM(lat)).toBeLessThan(GRID.radiusM - 50);
  });

  it('동 경계와 겹치는 칸만 고르고 구멍 속 칸은 뺀다', () => {
    expect(cellsForGeometry(A.geometry)).toEqual(['20336_7466', '20337_7466']);
    const rect = [0.4, 0.4, 0.6, 0.6];
    const outer = [[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]];
    const hole = [[0.3, 0.3], [0.7, 0.3], [0.7, 0.7], [0.3, 0.7], [0.3, 0.3]];
    expect(rectIntersectsPolygon(rect, [outer])).toBe(true);
    expect(rectIntersectsPolygon(rect, [outer, hole])).toBe(false);
    expect(rectIntersectsPolygon([2, 2, 3, 3], [outer])).toBe(false);
    expect(() => cellsForGeometry({ type: 'Point', coordinates: [127, 37] })).toThrow(FatalError);
  });

  it('조회 주소는 칸 중심 경위도다', () => {
    const u = new URL(cellUrl('https://example.test/6410000', KEY, '20336_7466'));
    expect(u.pathname).toBe('/6410000/busstationservice/v2/getBusStationAroundListv2');
    expect(Number(u.searchParams.get('x'))).toBeCloseTo(20336.5 / 160, 6);
    expect(Number(u.searchParams.get('y'))).toBeCloseTo(7466.5 / 200, 6);
    expect(u.searchParams.get('serviceKey')).toBe(KEY);
  });
});

describe('응답 읽기', () => {
  it('정상·결과 없음·한 곳만 온 응답을 구별한다', () => {
    const one = { response: { msgHeader: { resultCode: 0 }, msgBody: { busStationAroundList: { stationId: 1 } } } };
    expect(parseStations(JSON.stringify(one)).stations).toEqual([{ stationId: 1 }]);
    expect(parseStations(JSON.stringify({ response: { msgHeader: { resultCode: 4 } } })).stations).toEqual([]);
  });

  it('인증키·한도 오류는 멈추고, 알 수 없는 응답은 일시 오류로 본다', () => {
    expect(() => parseStations(JSON.stringify({ response: { msgHeader: { resultCode: 6 } } }))).toThrow(FatalError);
    expect(() => parseStations('<OpenAPI_ServiceResponse><cmmMsgHeader><returnReasonCode>22</returnReasonCode></cmmMsgHeader></OpenAPI_ServiceResponse>'))
      .toThrow(/한도/);
    let err;
    try {
      parseStations('{"response":{"comMsgHeader":""}}');
    } catch (e) {
      err = e;
    }
    expect(err).toBeInstanceOf(Error);
    expect(err).not.toBeInstanceOf(FatalError);
  });
});

describe('받기', () => {
  it('동의 칸을 받고 이웃 동과 칸을 함께 쓰며 빈 칸도 받은 것으로 남긴다', async () => {
    const root = tempRoot();
    const srv = fakeServer({ empty: ['20336_7466'] });
    const out = await fetchStations({ root, regions: [A, B], key: KEY, fetchImpl: srv.impl, today: '2026-12-08', ...fast });
    expect(srv.calls).toHaveLength(3); // 가동 2칸 + 나동 2칸 중 1칸은 함께 씀
    expect(out.regions.map((r) => [r.code, r.cells, r.missing])).toEqual([['41135901', 2, 0], ['41135902', 2, 0]]);
    const m = manifestOf(root);
    expect(m.regions['41135902'].cells).toEqual(['20337_7466', '20338_7466']);
    expect(m.cells['20336_7466']).toMatchObject({ count: 0, fetchedOn: '2026-12-08' });
    expect(m.cells['20337_7466'].count).toBe(2);
    const gz = readFileSync(join(root, OUT_DIR, 'cells', '20337_7466.json.gz'));
    expect(JSON.parse(gunzipSync(gz).toString('utf8')).response.msgBody.busStationAroundList).toHaveLength(2);
    expect(m.fields).toContain('stationId');
    // 다시 실행하면 받은 칸은 부르지 않는다
    const again = fakeServer();
    await fetchStations({ root, regions: [A, B], key: KEY, fetchImpl: again.impl, today: '2026-12-08', ...fast });
    expect(again.calls).toHaveLength(0);
  });

  it('하루 한도에 닿으면 멈추고 다음 날 이어 받는다', async () => {
    const root = tempRoot();
    const srv = fakeServer();
    const first = await fetchStations({ root, regions: [A, B], key: KEY, fetchImpl: srv.impl, dailyLimit: 2, today: '2026-12-08', ...fast });
    expect(first.stoppedForQuota).toBe(true);
    expect(first.calls).toBe(2);
    expect(first.regions.find((r) => r.code === B.code).missing).toBe(1);
    const sameDay = await fetchStations({ root, regions: [A, B], key: KEY, fetchImpl: srv.impl, dailyLimit: 2, today: '2026-12-08', ...fast });
    expect(sameDay.calls).toBe(0);
    const next = await fetchStations({ root, regions: [A, B], key: KEY, fetchImpl: srv.impl, dailyLimit: 2, today: '2026-12-09', ...fast });
    expect(next.calls).toBe(1);
    expect(next.regions.every((r) => r.missing === 0)).toBe(true);
    expect(manifestOf(root).cells['20338_7466'].fetchedOn).toBe('2026-12-09');
  });

  it('--refresh 는 받은 칸도 다시 받고, 빠진 칸 파일은 다시 받는다', async () => {
    const root = tempRoot();
    const srv = fakeServer();
    await fetchStations({ root, regions: [A], key: KEY, fetchImpl: srv.impl, today: '2026-12-08', ...fast });
    unlinkSync(join(root, OUT_DIR, 'cells', '20336_7466.json.gz'));
    const fill = fakeServer();
    await fetchStations({ root, regions: [A], key: KEY, fetchImpl: fill.impl, today: '2026-12-09', ...fast });
    expect(fill.calls).toHaveLength(1);
    const refresh = fakeServer();
    await fetchStations({ root, regions: [A], key: KEY, fetchImpl: refresh.impl, refresh: true, today: '2026-12-10', ...fast });
    expect(refresh.calls).toHaveLength(2);
  });

  it('일시 오류는 다시 시도한다', async () => {
    const root = tempRoot();
    const srv = fakeServer({ fail: { '20336_7466': 2 } });
    const out = await fetchStations({ root, regions: [A], key: KEY, fetchImpl: srv.impl, today: '2026-12-08', ...fast });
    expect(out.regions[0].missing).toBe(0);
    expect(srv.calls).toHaveLength(4);
  });

  it('인증키·한도 오류에서 멈추고 인증키를 어떤 파일에도 남기지 않는다', async () => {
    const root = tempRoot();
    await expect(fetchStations({ root, regions: [A], key: 'WRONG', fetchImpl: fakeServer().impl, ...fast })).rejects.toThrow(FatalError);
    await expect(fetchStations({ root, regions: [A], key: KEY, fetchImpl: fakeServer({ gateway: 22 }).impl, ...fast }))
      .rejects.toThrow(/한도/);
    await expect(fetchStations({ root, regions: [A], key: '', fetchImpl: fakeServer().impl, ...fast })).rejects.toThrow(/인증키/);
    await fetchStations({ root, regions: [A], key: KEY, fetchImpl: fakeServer().impl, ...fast });
    const dir = join(root, OUT_DIR);
    for (const f of readdirSync(dir)) {
      if (f.endsWith('.json')) expect(readFileSync(join(dir, f), 'utf8')).not.toContain(KEY);
    }
    expect(existsSync(join(dir, 'quota.json'))).toBe(true);
  });
});

describe('명령줄', () => {
  it('지역을 받거나 모든 동을 고른다', () => {
    expect(parseArgs(['--region', 'gumi,jeongja', '--region=yatap', '--refresh'])).toEqual({
      regions: ['gumi', 'jeongja', 'yatap'], allRegions: false, refresh: true });
    expect(parseArgs(['--all-regions']).allRegions).toBe(true);
    expect(() => parseArgs([])).toThrow(FatalError);
    expect(() => parseArgs(['--what'])).toThrow(FatalError);
  });
});
