/**
 * 실시간 버스 움직임 (ADR-0021). 화면 그리기와 떨어진 순수 계산이라 WebGL 없이 시험한다.
 *
 * 중계 서버는 노선마다 약 30초에 한 번 버스 위치(TAGO 맵매칭 경위도, 출처)를 준다. 그 사이의 움직임은 받은 위치를
 * 차례로 잇는 길을 따라 계산한다(추정). 받은 위치마다 '도착할 시각'을 받은 때 + 늦음(lagS)으로 정하고 그 시각에
 * 닿는 속도로 가므로, 위치가 계속 오면 멈추지 않고 일정하게 가며 새 위치가 끊기면(정류소에 서 있는 등) 마지막 위치에
 * 부드럽게 선다. 화면의 버스는 받은 위치보다 약 1.5 주기(30초 간격이면 45초) 늦다. 받은 위치 사이에 길이 꺾이면 모서리를 질러 간다 —
 * 노선 형상 자료가 없어서다.
 */

import { lonLatTo5179 } from './geo';

/** 중계 서버가 주는 버스 하나 (TAGO 노선별버스위치 목록조회) */
export interface LiveVehicle {
  /** 차량번호 */
  id: string;
  lon: number;
  lat: number;
  /** 지나는 정류소 순번·ID·이름 */
  nodeOrd: number | null;
  nodeId: string | null;
  nodeName: string | null;
  routeName: string | null;
  routeType: string | null;
}

/** 지도에 버스를 띄울 노선 (경기버스정보 정류소경유노선 목록조회) */
export interface LiveRoute {
  routeId: string;
  routeName: string;
  routeType?: string | null;
  typeCode?: string | null;
  destination?: string | null;
  region?: string | null;
}

/** 한 노선의 받은 위치 묶음 */
export interface BusSnapshot {
  route: LiveRoute;
  /** 위치를 받은 시각 (브라우저 시계 ms = 받은 때 − 중계 서버에 머문 시간) */
  receivedAt: number;
  vehicles: LiveVehicle[];
  /** 시험용 가짜 자료 (LIVE_BUS_MOCK) */
  mock?: boolean;
  /** 중계 서버가 노선을 다시 받는 간격 (초). 버스는 이 간격의 1.5배 늦게 따라간다 */
  pollS?: number;
}

/** 고른 버스 정보 (화면 패널) */
export interface BusInfo {
  key: string;
  routeId: string;
  routeName: string;
  routeType: string | null;
  destination: string | null;
  vehicleNo: string;
  stopName: string | null;
  stopOrder: number | null;
  /** 마지막으로 받은 위치의 시각 (ms) */
  fixAt: number;
  color: BusColor;
  mock: boolean;
  /** 받은 위치보다 늦게 따라가는 정도 (초) — 중계 서버의 조회 간격 × LAG_FACTOR */
  lagS: number;
}

export interface BusTrack {
  key: string;
  routeId: string;
  /** 지금 그릴 위치 (EPSG:5179) */
  x: number;
  y: number;
  /** 진행 방향 (동쪽 0, 반시계 라디안). 아직 움직이지 않았으면 null */
  heading: number | null;
  speed: number;
  vehicle: LiveVehicle;
  route: LiveRoute;
  fixAt: number;
  mock: boolean;
  /** 받은 위치 중 아직 가지 않은 곳 [x, y, 도착할 시각 ms] */
  waypoints: [number, number, number][];
  /** 마지막으로 넣은 위치의 도착할 시각 */
  lastDue: number;
  /** 연속으로 빠진 횟수 (운행을 마쳤거나 잠깐 빠짐) */
  missed: number;
}

export interface MotionOptions {
  /** 받은 위치를 따라가는 늦음 (초). 받는 간격 × LAG_FACTOR */
  lagS: number;
  /** 넘지 않는 속도 (m/s) */
  maxSpeed: number;
  /** 이보다 멀리 뛴 위치는 따라가지 않고 옮긴다 (m) */
  teleportM: number;
  /** 속도를 바꾸는 시간 상수 (초) */
  tauS: number;
  /** 마지막 위치에 설 때 줄이는 가속도 (m/s²) */
  brake: number;
  /** 이만큼 연속으로 빠지면 지운다 */
  dropAfterMisses: number;
}

/**
 * 늦음 = 받는 간격 × 1.5. 받는 간격과 같으면 다음 위치가 오기 직전에 마지막 위치에 닿아 매번 서게 된다.
 * 1.5배면 움직이는 버스는 늘 다음 위치를 하나 더 가지고 있어 서지 않는다.
 */
export const LAG_FACTOR = 1.5;
const DEFAULTS: MotionOptions = { lagS: 30 * LAG_FACTOR, maxSpeed: 25, teleportM: 1500, tauS: 1.5, brake: 1.2, dropAfterMisses: 2 };
/** 이보다 가까운 새 위치는 같은 자리로 본다 (m) */
const SAME_PLACE_M = 1;

export class BusTracks {
  private readonly tracks = new Map<string, BusTrack>();
  readonly options: MotionOptions;

  constructor(options: Partial<MotionOptions> = {}) {
    this.options = { ...DEFAULTS, ...options };
  }

  /** 한 노선의 새 위치를 받는다. 이 노선에서 빠진 버스는 빠진 횟수를 세어 지운다. */
  update(snapshot: BusSnapshot): void {
    const { route } = snapshot;
    if (snapshot.pollS && snapshot.pollS > 0) this.options.lagS = snapshot.pollS * LAG_FACTOR;
    const seen = new Set<string>();
    for (const v of snapshot.vehicles) {
      const key = `${route.routeId}:${v.id}`;
      if (seen.has(key)) continue;
      seen.add(key);
      const [x, y] = lonLatTo5179(v.lon, v.lat);
      const t = this.tracks.get(key);
      if (!t) {
        this.tracks.set(key, { key, routeId: route.routeId, x, y, heading: null, speed: 0, vehicle: v, route,
          fixAt: snapshot.receivedAt, mock: !!snapshot.mock, waypoints: [], lastDue: snapshot.receivedAt, missed: 0 });
        continue;
      }
      const [lx, ly] = t.waypoints.at(-1) ?? [t.x, t.y];
      const jump = Math.hypot(x - lx, y - ly);
      const lag = this.options.lagS * 1000;
      if (jump > this.options.teleportM) {
        // 차고지 회차 등: 따라가지 않고 옮긴다
        Object.assign(t, { x, y, waypoints: [], speed: 0, lastDue: snapshot.receivedAt });
      } else if (jump > SAME_PLACE_M) {
        // 받은 때 + 한 주기에 닿게. 앞 위치와 너무 붙어 오면(짧은 간격으로 두 번 받음) 한 주기의 1/3 은 띄운다
        const due = Math.max(snapshot.receivedAt + lag, t.lastDue + lag / 3);
        t.waypoints.push([x, y, due]);
        t.lastDue = due;
      }
      Object.assign(t, { vehicle: v, route, fixAt: snapshot.receivedAt, mock: !!snapshot.mock, missed: 0 });
    }
    for (const [key, t] of this.tracks) {
      if (t.routeId !== route.routeId || seen.has(key)) continue;
      t.missed += 1;
      if (t.missed >= this.options.dropAfterMisses) this.tracks.delete(key);
    }
  }

  removeRoute(routeId: string): void {
    for (const [key, t] of this.tracks) if (t.routeId === routeId) this.tracks.delete(key);
  }

  clear(): void {
    this.tracks.clear();
  }

  /**
   * dtS 초만큼 움직인다. nowMs 는 받은 시각(receivedAt)과 같은 시계(Date.now)다.
   * 다음 위치에 그 도착 시각까지 닿는 속도로 가고, 마지막 위치에서는 멈출 수 있게 줄인다.
   */
  step(dtS: number, nowMs: number): void {
    const o = this.options;
    const dt = Math.min(Math.max(dtS, 0), 5);
    if (dt === 0) return;
    const blend = 1 - Math.exp(-dt / o.tauS);
    for (const t of this.tracks.values()) {
      const remaining = pathLength(t);
      if (remaining < 0.05) {
        t.speed = 0;
        t.waypoints.length = 0;
        continue;
      }
      const [wx0, wy0, due] = t.waypoints[0]!;
      const toNext = Math.hypot(wx0 - t.x, wy0 - t.y);
      const left = Math.max(0.5, (due - nowMs) / 1000); // 늦었으면 0.5초 안에 따라잡으려 한다 (최고 속도 안에서)
      let target = Math.min(o.maxSpeed, toNext / left);
      if (t.waypoints.length === 1) target = Math.min(target, Math.sqrt(2 * o.brake * remaining) + 0.3);
      t.speed += (target - t.speed) * blend;
      let move = Math.min(t.speed * dt, remaining);
      while (move > 0 && t.waypoints.length) {
        const [wx, wy] = t.waypoints[0]!;
        const dx = wx - t.x;
        const dy = wy - t.y;
        const d = Math.hypot(dx, dy);
        if (d > 0.3) {
          const want = Math.atan2(dy, dx);
          t.heading = t.heading === null ? want : turnToward(t.heading, want, 1 - Math.exp(-dt / 0.6));
        }
        if (d <= move) {
          t.x = wx;
          t.y = wy;
          t.waypoints.shift();
          move -= d;
        } else {
          t.x += (dx / d) * move;
          t.y += (dy / d) * move;
          move = 0;
        }
      }
    }
  }

  list(): BusTrack[] {
    return [...this.tracks.values()];
  }

  get(key: string): BusTrack | undefined {
    return this.tracks.get(key);
  }

  get size(): number {
    return this.tracks.size;
  }
}

export function pathLength(t: BusTrack): number {
  let len = 0;
  let [px, py] = [t.x, t.y];
  for (const [x, y] of t.waypoints) {
    len += Math.hypot(x - px, y - py);
    [px, py] = [x, y];
  }
  return len;
}

/** 각도 a 를 b 쪽으로 k(0~1)만큼 (짧은 쪽으로) 돌린다 */
export function turnToward(a: number, b: number, k: number): number {
  let d = (b - a) % (2 * Math.PI);
  if (d > Math.PI) d -= 2 * Math.PI;
  if (d < -Math.PI) d += 2 * Math.PI;
  return a + d * k;
}

/** 노선 유형 구분 색. 경기도 버스 도장의 일반적인 구분을 따른 추정 — 실제 차량 색과 다를 수 있다 */
export type BusColor = 'red' | 'blue' | 'green' | 'yellow' | 'purple' | 'gray';

/** 경기버스정보 노선유형 코드 (11 직행좌석형 … 30 마을버스 …) */
const BY_CODE: Record<string, BusColor> = {
  '11': 'red', '14': 'red', '16': 'red', '21': 'red',
  '12': 'blue', '22': 'blue',
  '13': 'green', '15': 'green', '23': 'green',
  '30': 'yellow',
  '41': 'purple', '42': 'purple', '43': 'purple', '51': 'purple', '52': 'purple', '53': 'purple',
};

export function busColor(route: Pick<LiveRoute, 'typeCode' | 'routeType'>, vehicleType?: string | null): BusColor {
  const code = route.typeCode ?? '';
  if (BY_CODE[code]) return BY_CODE[code];
  const name = `${route.routeType ?? ''} ${vehicleType ?? ''}`;
  if (/직행|광역|급행|순환/.test(name)) return 'red';
  if (/시외|공항|고속/.test(name)) return 'purple';
  if (/마을/.test(name)) return 'yellow';
  if (/좌석/.test(name)) return 'blue';
  if (/일반|간선|지선/.test(name)) return 'green';
  return 'gray';
}

export const BUS_COLOR_NAME: Record<BusColor, string> = {
  red: '빨강 (직행좌석·광역)', blue: '파랑 (좌석)', green: '초록 (일반)', yellow: '노랑 (마을)', purple: '보라 (시외·공항)',
  gray: '회색 (유형 모름)',
};

export function busInfo(t: BusTrack, lagS: number): BusInfo {
  return {
    key: t.key,
    routeId: t.routeId,
    routeName: t.route.routeName || t.vehicle.routeName || t.routeId,
    routeType: t.route.routeType ?? t.vehicle.routeType ?? null,
    destination: t.route.destination ?? null,
    vehicleNo: t.vehicle.id,
    stopName: t.vehicle.nodeName,
    stopOrder: t.vehicle.nodeOrd,
    fixAt: t.fixAt,
    color: busColor(t.route, t.vehicle.routeType),
    mock: t.mock,
    lagS,
  };
}
