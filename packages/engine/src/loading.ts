/**
 * 타일 적재 순서와 캐시 한도 (DR-02-2, ST-01).
 *
 * 동마다 TilesRenderer 하나를 두지만 캐시(LRU)는 라이브러리 기본값 하나를 함께 쓴다. 캐시가 차면 먼저 갱신한
 * 동이 자리를 차지하므로, 기준 위치(카메라가 보는 중심)에서 가까운 동부터 갱신한다. 그래도 예산이 모자라면
 * 먼 동부터 상세도를 낮춘다(ST-01-3, ADR-0012).
 */

/** [minX, minY, maxX, maxY] (EPSG:5179 절대 좌표, m) */
export type Bounds = readonly [number, number, number, number];

/** 점에서 사각형까지 수평 거리 (안이면 0) */
export function distanceToBounds(b: Bounds, x: number, y: number): number {
  const dx = Math.max(b[0] - x, 0, x - b[2]);
  const dy = Math.max(b[1] - y, 0, y - b[3]);
  return Math.hypot(dx, dy);
}

/**
 * 기준 위치에서 가까운 순으로 늘어놓고 거리(m)를 붙인다. 거리가 같으면 원래 순서를 지킨다.
 * 경계를 모르는 항목은 거리 Infinity 로 맨 뒤에 둔다.
 */
export function nearestFirst<T>(
  items: readonly T[],
  boundsOf: (item: T) => Bounds | undefined,
  x: number,
  y: number,
): { item: T; distance: number }[] {
  return items
    .map((item, i) => {
      const b = boundsOf(item);
      return { item, i, distance: b ? distanceToBounds(b, x, y) : Infinity };
    })
    .sort((a, b) => a.distance - b.distance || a.i - b.i)
    .map(({ item, distance }) => ({ item, distance }));
}

/**
 * 캐시 한도. 라이브러리는 쓰지 않는 타일을 `minBytesSize`를 넘을 때만 비우는데 기본값이 307 MB라서,
 * 상한이 그보다 작으면 지나온 곳의 타일이 남아 새 타일을 받지 못한다. 최소를 상한의 70%로 둔다.
 */
export function cacheLimits(maxBytes: number): { maxBytesSize: number; minBytesSize: number } {
  return { maxBytesSize: maxBytes, minBytesSize: Math.floor(maxBytes * 0.7) };
}

/**
 * 상세 반경 (m). 기준 위치에서 이만큼 안의 동은 예산이 모자라도 상세도를 낮추지 않는다(DR-02-2).
 * 초기값이며 기기·화질별 값은 TBD-02 측정으로 정한다(ST-01-1).
 */
export const DETAIL_RADIUS_M = 1000;

/** 먼 동의 오차 목표를 키우는 상한 배수. 압력이 이보다 커지면 가까운 동도 함께 낮춘다 */
export const FAR_PRESSURE = 16;

/** 예산 압력의 상한. 가까운 동은 최대 MAX_PRESSURE / FAR_PRESSURE 배까지 덜 상세해진다 */
export const MAX_PRESSURE = 64;

/**
 * 3d-tiles-renderer 0.5.4 에서 읽는 내부 상태. 형 선언에는 없으므로 여기에만 모아 두고, 라이브러리를 올리면
 * engine.test.ts 의 '라이브러리 내부 상태' 시험으로 다시 확인한다.
 */
export const TILE_LOADED = 4; // constants.js LOADED

export interface TileState {
  parent: TileState | null;
  internal: { hasContent: boolean; loadingState: number };
  traversal?: { lastFrameVisited: number; used: boolean; isLeaf: boolean };
}

export interface RendererState {
  frameCount: number;
  stats: { refused: number };
  visibleTiles: Set<unknown>;
  lruCache: { usedSet: Set<unknown>; maxBytesSize: number; getMemoryUsage(item: unknown): number; markUnused(item: unknown): void };
}

/**
 * 대신 그리는 타일인가. 이번 프레임에 원하는 단계는 더 성긴 조상인데 그 조상을 아직 받지 못해서, 전에 받아 둔
 * 고운 타일을 계속 그리고 있는 경우다. 라이브러리는 이 타일을 '사용 중'으로 두어 캐시에서 비우지 않으므로,
 * 캐시가 이런 타일로 차면 조상을 받을 자리가 없어 그대로 멈춘다 — 멀리 옮긴 뒤에도 지나온 동의 고운 타일이
 * 남고, 지금 보는 동은 비거나 흐리게 남는다.
 */
export function isStandIn(tile: TileState, frameCount: number): boolean {
  for (let a = tile.parent; a; a = a.parent) {
    const t = a.traversal;
    if (t && t.lastFrameVisited === frameCount && t.used && t.isLeaf && a.internal.hasContent
      && a.internal.loadingState !== TILE_LOADED) return true;
  }
  return false;
}

/**
 * 예산 압력 (ST-01-3). 캐시가 사용 중인 타일로 차서 요청이 거절되면 올리고, 여유가 생기면 천천히 내린다.
 * 기준 위치에서 먼 동일수록 오차 목표를 이 값에 가깝게 키워 덜 상세하게 그린다.
 */
export class LoadPressure {
  value = 1;
  private lastRaise = -Infinity;

  /** 한 프레임 갱신 결과를 반영한다. 예산이 모자라 거절됐으면 true (대신 그리는 타일을 놓아줄 때). */
  update(s: { refused: number; usedBytes: number; maxBytes: number; now: number }): boolean {
    const starved = s.refused > 0 && s.usedBytes >= 0.9 * s.maxBytes;
    if (starved) {
      this.value = Math.min(MAX_PRESSURE, this.value * 1.1);
      this.lastRaise = s.now;
    } else if (s.refused === 0 && s.usedBytes < 0.75 * s.maxBytes && s.now - this.lastRaise > 3000) {
      // 내리면 다시 받을 타일이 늘어나므로, 올린 뒤 3초는 두고 천천히 내린다 (받았다 비웠다 반복 방지)
      this.value = Math.max(1, this.value * 0.99);
    }
    return starved;
  }
}

/**
 * 동의 오차 목표. 압력이 FAR_PRESSURE 까지는 기준 위치에서 먼 동만 키운다(DETAIL_RADIUS_M 안은 그대로).
 * 먼 동이 가장 성긴 단계여도 모자라면(멀리 있는 동이 빈 채로 남는다) 가까운 동도 함께 낮춘다 — 빈 곳보다
 * 흐린 것이 낫다.
 */
export function layerErrorTarget(base: number, pressure: number, distanceM: number): number {
  const w = Math.min(1, Math.max(0, distanceM) / DETAIL_RADIUS_M);
  const far = Math.min(pressure, FAR_PRESSURE);
  return base * (1 + (far - 1) * w) * Math.max(1, pressure / FAR_PRESSURE);
}

/**
 * 한 프레임에 모든 동을 갱신한 뒤 부른다. 예산이 모자라면 압력을 올리고 대신 그리는 타일을 놓아준다
 * (다음 비우기 때 캐시에서 빠지고, 그 자리에 원하는 단계를 받는다). 놓아준 타일 수를 돌려준다.
 */
export function relieveCache(renderers: readonly RendererState[], pressure: LoadPressure, now: number): number {
  const cache = renderers[0]?.lruCache;
  if (!cache) return 0;
  let refused = 0;
  for (const r of renderers) refused += r.stats.refused;
  let usedBytes = 0;
  for (const item of cache.usedSet) usedBytes += cache.getMemoryUsage(item);
  if (!pressure.update({ refused, usedBytes, maxBytes: cache.maxBytesSize, now })) return 0;
  let released = 0;
  for (const r of renderers) {
    for (const tile of r.visibleTiles) {
      if (isStandIn(tile as TileState, r.frameCount)) {
        cache.markUnused(tile);
        released++;
      }
    }
  }
  return released;
}
