import type { LiveRoute, LiveVehicle } from '@my-town/engine';

/**
 * 실시간 버스 중계 서버와 주고받기 (ADR-0021). 인증키는 중계 서버에만 있고 화면은 /live/ 만 부른다(SE-05).
 * 개발 서버는 같은 주소에 중계기를 붙인다. 배포에서 중계 서버가 다른 주소면 VITE_LIVE_BASE_URL 로 가리킨다.
 */
const LIVE_BASE = (import.meta.env.VITE_LIVE_BASE_URL as string | undefined) ?? '/live';

export type LiveStatus =
  | 'ok' | 'empty' | 'quota' | 'denied' | 'error' | 'disabled' | 'invalid' | 'unavailable' | 'offline';

export const STATUS_LABEL: Record<LiveStatus, string> = {
  ok: '받는 중',
  empty: '운행 중인 버스 없음',
  quota: '오늘 조회 한도에 닿아 멈춤',
  denied: 'API 이용 권한 없음',
  error: '받지 못함 — 다시 시도 중',
  disabled: '중계 서버에 인증키 없음',
  invalid: '잘못된 요청',
  unavailable: '조회할 수 없는 노선',
  offline: '중계 서버에 연결하지 못함',
};

export interface StopRoutes {
  status: LiveStatus;
  routes: LiveRoute[];
  note?: string;
  mock?: boolean;
}

export interface RouteVehicles {
  status: LiveStatus;
  vehicles: LiveVehicle[];
  /** 중계 서버가 이 결과를 받은 뒤 지난 시간 */
  ageMs: number;
  pollS: number;
  note?: string;
  mock?: boolean;
}

const STATUSES = new Set(Object.keys(STATUS_LABEL));

async function getJson(path: string, signal?: AbortSignal): Promise<Record<string, unknown> | null> {
  try {
    const res = await fetch(`${LIVE_BASE}${path}`, { signal, headers: { Accept: 'application/json' } });
    if (!(res.headers.get('Content-Type') ?? '').includes('json')) return null; // 중계 서버가 없는 배포 (정적 파일만)
    return (await res.json()) as Record<string, unknown>;
  } catch (err) {
    if ((err as Error)?.name === 'AbortError') throw err;
    return null;
  }
}

function status(v: unknown): LiveStatus {
  return typeof v === 'string' && STATUSES.has(v) ? (v as LiveStatus) : 'error';
}

const str = (v: unknown): string | null => (typeof v === 'string' && v ? v : null);
const num = (v: unknown): number | null => (typeof v === 'number' && Number.isFinite(v) ? v : null);

/** 정류소(경기버스정보 정류소아이디)를 지나는 노선 */
export async function fetchStopRoutes(stationId: string, signal?: AbortSignal): Promise<StopRoutes> {
  const json = await getJson(`/bus/stops/${encodeURIComponent(stationId)}/routes`, signal);
  if (!json) return { status: 'offline', routes: [] };
  const routes: LiveRoute[] = [];
  for (const r of Array.isArray(json.routes) ? json.routes : []) {
    const o = r as Record<string, unknown>;
    const routeId = str(o.routeId);
    if (!routeId) continue;
    routes.push({ routeId, routeName: str(o.routeName) ?? routeId, routeType: str(o.routeType), typeCode: str(o.typeCode),
      destination: str(o.destination), region: str(o.region) });
  }
  return { status: status(json.status), routes, note: str(json.note) ?? undefined, mock: json.mock === true };
}

/** 노선의 버스 위치 */
export async function fetchRouteVehicles(route: LiveRoute, signal?: AbortSignal): Promise<RouteVehicles> {
  const q = route.region ? `?region=${encodeURIComponent(route.region)}` : '';
  const json = await getJson(`/bus/routes/${encodeURIComponent(route.routeId)}/vehicles${q}`, signal);
  if (!json) return { status: 'offline', vehicles: [], ageMs: 0, pollS: 30 };
  const vehicles: LiveVehicle[] = [];
  for (const v of Array.isArray(json.vehicles) ? json.vehicles : []) {
    const o = v as Record<string, unknown>;
    const id = str(o.id);
    const lon = num(o.lon);
    const lat = num(o.lat);
    if (!id || lon === null || lat === null) continue;
    vehicles.push({ id, lon, lat, nodeOrd: num(o.nodeOrd), nodeId: str(o.nodeId), nodeName: str(o.nodeName),
      routeName: str(o.routeName), routeType: str(o.routeType) });
  }
  return {
    status: status(json.status),
    vehicles,
    ageMs: Math.max(0, num(json.ageMs) ?? 0),
    pollS: Math.max(10, num(json.pollS) ?? 30),
    note: str(json.note) ?? undefined,
    mock: json.mock === true,
  };
}
