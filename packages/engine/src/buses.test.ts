import { describe, expect, it } from 'vitest';
import { BusTracks, busColor, busInfo, turnToward, type BusSnapshot, type LiveVehicle } from './buses';
import { lonLatTo5179, xy5179ToLonLat } from './geo';

/** EPSG:5179 기준점에서 동·북으로 m 옮긴 경위도 (시험용) */
const BASE = lonLatTo5179(127.11, 37.34);
function at(east: number, north: number): [number, number] {
  return xy5179ToLonLat(BASE[0] + east, BASE[1] + north);
}

function vehicle(id: string, east: number, north: number, extra: Partial<LiveVehicle> = {}): LiveVehicle {
  const [lon, lat] = at(east, north);
  return { id, lon, lat, nodeOrd: 1, nodeId: 'N1', nodeName: '시험정류소', routeName: '시험1', routeType: '일반', ...extra };
}

function snap(vehicles: LiveVehicle[], receivedAt = 0, routeId = '200000001'): BusSnapshot {
  return { route: { routeId, routeName: '시험1', typeCode: '13' }, receivedAt, vehicles, pollS: 30 };
}

const rel = (t: { x: number; y: number }) => [t.x - BASE[0], t.y - BASE[1]] as const;

/** fromMs 부터 seconds 초 동안 0.1초씩 움직인다. 끝난 시각을 돌려준다 */
function run(b: BusTracks, fromMs: number, seconds: number, each?: () => void): number {
  let now = fromMs;
  for (let i = 0; i < seconds * 10; i++) {
    now += 100;
    b.step(0.1, now);
    each?.();
  }
  return now;
}

describe('EPSG:5179 정변환', () => {
  it('pyproj 값과 cm 안으로 같고 역변환과 맞물린다', () => {
    // pyproj (파이프라인 crs.lonlat_to_5179) 로 구한 값
    for (const [lon, lat, x, y] of [[127.11, 37.34, 965454.3807, 1926847.0533], [126.5, 33.4, 907006.0904, 1490264.1442],
      [129.3, 38.3, 1157395.2863, 2034819.0755]] as const) {
      const [px, py] = lonLatTo5179(lon, lat);
      expect(Math.abs(px - x)).toBeLessThan(0.01);
      expect(Math.abs(py - y)).toBeLessThan(0.01);
      const [bl, bt] = xy5179ToLonLat(px, py);
      expect(Math.abs(bl - lon)).toBeLessThan(1e-8);
      expect(Math.abs(bt - lat)).toBeLessThan(1e-8);
    }
  });
});

describe('버스 움직임', () => {
  it('처음 받은 버스는 그 자리에 서 있고, 새 위치를 받으면 약 한 주기에 걸쳐 따라간다', () => {
    const b = new BusTracks();
    b.update(snap([vehicle('A', 0, 0)]));
    const t = b.list()[0]!;
    expect(rel(t)[0]).toBeCloseTo(0, 3);
    expect(t.heading).toBeNull();
    b.update(snap([vehicle('A', 300, 0)], 30000));
    const now = run(b, 30000, 10);
    const [e1] = rel(t);
    expect(e1).toBeGreaterThan(30); // 늦음 45초 동안 300 m 를 가는 속도 (약 6.7 m/s)
    expect(e1).toBeLessThan(100);
    expect(t.heading).toBeCloseTo(0, 2); // 동쪽
    run(b, now, 60); // 60초 더 — 새 위치가 없으니 받은 곳에 멈춘다
    expect(rel(t)[0]).toBeCloseTo(300, 1);
    expect(t.speed).toBe(0);
  });

  it('계속 위치를 받으면 멈추지 않고 일정하게 간다', () => {
    const b = new BusTracks();
    b.update(snap([vehicle('A', 0, 0)]));
    const t = b.list()[0]!;
    const speeds: number[] = [];
    for (let k = 1; k <= 8; k++) {
      b.update(snap([vehicle('A', 240 * k, 0)], k * 30000)); // 8 m/s
      run(b, k * 30000, 30, () => speeds.push(t.speed));
    }
    // 처음 몇 초 출발한 뒤에는 서지 않고 8 m/s 가까이 간다
    for (const s of speeds.slice(100)) expect(s).toBeGreaterThan(4.5);
    for (const s of speeds.slice(600)) expect(Math.abs(s - 8)).toBeLessThan(1.5);
    for (const s of speeds) expect(s).toBeLessThanOrEqual(25);
  });

  it('받은 위치를 차례로 지나 꺾인다', () => {
    const b = new BusTracks();
    b.update(snap([vehicle('A', 0, 0)]));
    b.update(snap([vehicle('A', 100, 0)], 30000));
    b.update(snap([vehicle('A', 100, 100)], 60000));
    const t = b.list()[0]!;
    let passedCorner = false;
    run(b, 60000, 200, () => {
      const [e, n] = rel(t);
      if (Math.abs(e - 100) < 0.5 && Math.abs(n) < 0.5) passedCorner = true;
      expect(e).toBeLessThanOrEqual(100.001); // 모서리를 질러 가지 않는다
    });
    expect(passedCorner).toBe(true);
    expect(rel(t)[1]).toBeCloseTo(100, 1);
    expect(t.heading).toBeCloseTo(Math.PI / 2, 1); // 북쪽
  });

  it('너무 멀리 뛴 위치로는 옮기고, 두 번 빠진 버스는 지우며, 노선을 지우면 그 노선 버스만 지운다', () => {
    const b = new BusTracks();
    b.update(snap([vehicle('A', 0, 0), vehicle('B', 50, 0)]));
    b.update(snap([vehicle('X', 0, 0)], 0, '200000002'));
    b.update(snap([vehicle('A', 5000, 0)], 30000));
    expect(rel(b.get('200000001:A')!)[0]).toBeCloseTo(5000, 1);
    expect(b.get('200000001:B')!.missed).toBe(1);
    b.update(snap([vehicle('A', 5000, 0)], 60000));
    expect(b.get('200000001:B')).toBeUndefined();
    b.removeRoute('200000001');
    expect(b.list().map((t) => t.key)).toEqual(['200000002:X']);
  });

  it('같은 자리(1 m 안)를 다시 받으면 움직이지 않는다', () => {
    const b = new BusTracks();
    b.update(snap([vehicle('A', 0, 0)]));
    b.update(snap([vehicle('A', 0.5, 0.2)], 30000));
    b.step(1, 31000);
    expect(b.list()[0]!.waypoints).toHaveLength(0);
    expect(rel(b.list()[0]!)[0]).toBeCloseTo(0, 3);
  });

  it('고른 버스 정보에 노선·정류소·받은 시각을 싣는다', () => {
    const b = new BusTracks();
    b.update({ ...snap([vehicle('경기70바1234', 0, 0, { nodeName: '시험역', nodeOrd: 7 })], 1234), mock: true, pollS: 10 });
    expect(busInfo(b.list()[0]!, b.options.lagS)).toMatchObject({ routeName: '시험1', vehicleNo: '경기70바1234', stopName: '시험역', stopOrder: 7,
      fixAt: 1234, color: 'green', mock: true, lagS: 15 });
  });
});

describe('노선 유형 색', () => {
  it('경기버스정보 유형 코드가 먼저, 없으면 이름으로', () => {
    expect(busColor({ typeCode: '11' })).toBe('red');
    expect(busColor({ typeCode: '30' })).toBe('yellow');
    expect(busColor({ routeType: '좌석형시내버스' })).toBe('blue');
    expect(busColor({}, '직행좌석버스')).toBe('red');
    expect(busColor({}, null)).toBe('gray');
  });

  it('방향은 짧은 쪽으로 돈다', () => {
    expect(turnToward(3, -3, 1)).toBeCloseTo(-3 + 2 * Math.PI, 6);
    expect(turnToward(0, 1, 0.5)).toBeCloseTo(0.5, 6);
  });
});
