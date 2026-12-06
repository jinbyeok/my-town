import { describe, expect, it } from 'vitest';
import { SCHEMA_VERSION, type BuildingInfo, type FacilityInfo, type ReleaseManifest, type SearchIndex } from '@my-town/schema';
import { xy5179ToLonLat } from './geo';
import { nextLightingChange, sceneLook, streetlightsOn, sunIsDown } from './environment';
import * as tilesLib from '3d-tiles-renderer';
import {
  DETAIL_RADIUS_M,
  FAR_PRESSURE,
  LoadPressure,
  MAX_PRESSURE,
  TILE_LOADED,
  cacheLimits,
  distanceToBounds,
  isStandIn,
  layerErrorTarget,
  nearestFirst,
  relieveCache,
  type Bounds,
  type RendererState,
  type TileState,
} from './loading';
import { buildingAt, facilityAt, isRoadMarkings } from './picking';
import { qualityPreset } from './quality';
import { DataLoadError, loadRelease, validateManifest } from './release';
import { describeEntry, searchPlaces } from './search';

const index: SearchIndex = {
  schemaVersion: SCHEMA_VERSION,
  entries: [
    { name: '구미동', parents: ['경기도', '성남시', '분당구'], code: '41135110', kind: '동', status: '공개', regionId: 'gumi' },
    { name: '정자동', parents: ['경기도', '성남시', '분당구'], code: '41135103', kind: '동', status: '공개 예정' },
    { name: '구미동', parents: ['경상북도', '구미시'], code: '47190000', kind: '동', status: '공개 예정' },
  ],
};

describe('searchPlaces (FR-01-3, FR-01-4)', () => {
  it('공개 지역을 공개 예정 지역보다 앞에 둔다', () => {
    const r = searchPlaces(index, ' 구미 ');
    expect(r.kind).toBe('results');
    if (r.kind !== 'results') return;
    expect(r.entries.map((e) => e.status)).toEqual(['공개', '공개 예정']);
    expect(describeEntry(r.entries[0]!)).toBe('성남시 분당구 구미동');
    expect(describeEntry(r.entries[1]!)).toBe('경상북도 구미시 구미동');
  });
  it('결과 없음과 빈 검색어를 구별한다', () => {
    expect(searchPlaces(index, '없는동').kind).toBe('none');
    expect(searchPlaces(index, '   ').kind).toBe('empty-query');
  });
  it('상위 행정구역 이름으로도 찾는다', () => {
    const r = searchPlaces(index, '분당구정자');
    expect(r.kind === 'results' && r.entries[0]?.name).toBe('정자동');
  });
});

describe('qualityPreset (FR-08-1)', () => {
  it('가볍게 < 자동 < 높게 순으로 상세하다', () => {
    const [light, auto, high] = (['light', 'auto', 'high'] as const).map((q) => qualityPreset(q, 3));
    expect(light!.errorTarget).toBeGreaterThan(auto!.errorTarget);
    expect(auto!.errorTarget).toBeGreaterThan(high!.errorTarget);
    expect(auto!.pixelRatio).toBe(2);
    expect(light!.maxBytes).toBeLessThan(high!.maxBytes);
  });
});

describe('타일 적재 (DR-02-2, ST-01)', () => {
  it('기준 위치에서 가까운 동부터 갱신한다', () => {
    const regions: { id: string; b?: Bounds }[] = [
      { id: 'far', b: [5000, 0, 6000, 1000] },
      { id: 'unknown' },
      { id: 'inside', b: [0, 0, 1000, 1000] },
      { id: 'next', b: [1000, 0, 2000, 1000] },
    ];
    const order = nearestFirst(regions, (r) => r.b, 500, 500);
    expect(order.map((r) => r.item.id)).toEqual(['inside', 'next', 'far', 'unknown']);
    expect(order.map((r) => r.distance)).toEqual([0, 500, 4500, Infinity]);
    expect(distanceToBounds([0, 0, 10, 10], 13, 14)).toBe(5);
  });
  it('쓰지 않는 타일을 비우기 시작하는 크기가 상한보다 작다 (상한에 닿아도 새 타일을 받는다)', () => {
    for (const q of ['light', 'auto', 'high'] as const) {
      const { maxBytesSize, minBytesSize } = cacheLimits(qualityPreset(q, 1).maxBytes);
      expect(minBytesSize).toBeLessThan(maxBytesSize);
    }
  });
});

describe('예산이 모자랄 때 (ST-01-3, ADR-0012)', () => {
  const MB = 2 ** 20;
  const tile = (parent: TileState | null, leaf = false, loaded = true, frame = 7): TileState => ({
    parent,
    internal: { hasContent: true, loadingState: loaded ? TILE_LOADED : 0 },
    traversal: { lastFrameVisited: frame, used: true, isLeaf: leaf },
  });

  it('먼 동부터 덜 상세하게, 그래도 모자라면 가까운 동도 함께', () => {
    expect(layerErrorTarget(8, 4, 0)).toBe(8);
    expect(layerErrorTarget(8, 4, DETAIL_RADIUS_M / 2)).toBe(20);
    expect(layerErrorTarget(8, 4, 10 * DETAIL_RADIUS_M)).toBe(32);
    expect(layerErrorTarget(8, 1, Infinity)).toBe(8);
    expect(layerErrorTarget(8, FAR_PRESSURE, 0)).toBe(8);
    expect(layerErrorTarget(8, 2 * FAR_PRESSURE, 0)).toBe(16);
    expect(layerErrorTarget(8, MAX_PRESSURE, Infinity)).toBe(8 * MAX_PRESSURE);
  });

  it('사용 중인 타일로 캐시가 차서 거절되면 압력을 올리고, 여유가 생기면 3초 뒤부터 천천히 내린다', () => {
    const p = new LoadPressure();
    const full = { refused: 3, usedBytes: 250 * MB, maxBytes: 256 * MB };
    // 쓰지 않는 타일로 찬 것은 곧 비워지므로 압력이 아니다
    expect(p.update({ ...full, usedBytes: 100 * MB, now: 0 })).toBe(false);
    expect(p.value).toBe(1);
    for (let i = 0; i < 200; i++) expect(p.update({ ...full, now: i })).toBe(true);
    expect(p.value).toBe(MAX_PRESSURE);
    const roomy = { refused: 0, usedBytes: 100 * MB, maxBytes: 256 * MB };
    p.update({ ...roomy, now: 2000 });
    expect(p.value).toBe(MAX_PRESSURE);
    for (let i = 0; i < 2000; i++) p.update({ ...roomy, now: 4000 + i });
    expect(p.value).toBe(1);
  });

  it('원하는 조상이 아직 없어 대신 그리는 고운 타일을 알아본다', () => {
    const wantedButMissing = tile(null, true, false);
    expect(isStandIn(tile(tile(wantedButMissing)), 7)).toBe(true);
    expect(isStandIn(tile(tile(null, true, true)), 7)).toBe(false); // 조상이 있으면 그 조상을 그린다
    expect(isStandIn(tile(tile(null, true, false, 6)), 7)).toBe(false); // 지난 프레임 표시는 보지 않는다
    expect(isStandIn(tile(null, true, false), 7)).toBe(false);
  });

  it('예산이 모자랄 때만 대신 그리는 타일을 캐시에서 놓아준다', () => {
    const standIn = tile(tile(null, true, false));
    const normal = tile(tile(null, false, true), true);
    const unused: unknown[] = [];
    const cache = {
      usedSet: new Set<unknown>([standIn, normal]),
      maxBytesSize: 10 * MB,
      getMemoryUsage: () => 5 * MB,
      markUnused: (t: unknown) => unused.push(t),
    };
    const r = (refused: number): RendererState => ({
      frameCount: 7, stats: { refused }, visibleTiles: new Set([standIn, normal]), lruCache: cache,
    });
    expect(relieveCache([r(0)], new LoadPressure(), 0)).toBe(0);
    expect(relieveCache([r(2)], new LoadPressure(), 0)).toBe(1);
    expect(unused).toEqual([standIn]);
  });

  it('라이브러리 내부 상태가 이 엔진이 읽는 모양 그대로다 (3d-tiles-renderer를 올리면 확인)', () => {
    expect((tilesLib as Record<string, unknown>).LOADED).toBe(TILE_LOADED);
    const tiles = new tilesLib.TilesRenderer('https://example.invalid/tileset.json') as unknown as RendererState;
    expect(typeof tiles.frameCount).toBe('number');
    expect(typeof tiles.stats.refused).toBe('number');
    expect(tiles.visibleTiles).toBeInstanceOf(Set);
    expect(tiles.lruCache.usedSet).toBeInstanceOf(Set);
    expect(typeof tiles.lruCache.getMemoryUsage).toBe('function');
    expect(typeof tiles.lruCache.markUnused).toBe('function');
  });
});

const info = (id: string): BuildingInfo => ({
  id,
  name: { value: null, basis: 'missing' },
  use: { value: null, basis: 'missing' },
  floors: { value: 3, basis: 'source' },
  heightM: { value: 9, basis: 'estimated', note: '지상층수 3 × 3 m' },
  tenants: { value: null, basis: 'missing' },
  address: { value: null, basis: 'missing' },
  entrances: { value: null, basis: 'missing' },
});

describe('buildingAt (FR-05-1)', () => {
  const object = {
    userData: { kind: 'buildings', schemaVersion: SCHEMA_VERSION, features: [info('A'), info('B')] },
    geometry: { getAttribute: (n: string) => (n === '_feature_id_0' ? { getX: (i: number) => (i < 4 ? 0 : 1) } : undefined) },
  };
  it('꼭짓점의 feature ID로 건물 정보를 찾는다', () => {
    expect(buildingAt(object, 2)?.info.id).toBe('A');
    expect(buildingAt(object, 7)?.info.id).toBe('B');
  });
  it('건물이 아닌 메시에서는 null', () => {
    expect(buildingAt({ userData: {}, geometry: object.geometry }, 0)).toBeNull();
  });
  it('시설 표(ADR-0014)는 시설로 고르고 건물로 고르지 않는다', () => {
    const light = (id: string): FacilityInfo => ({
      id,
      kind: 'trafficLight',
      name: { value: '차량 신호등', basis: 'estimated' },
      detail: { value: '유형 코드 1', basis: 'source' },
      heightM: { value: 5.6, basis: 'source' },
      headingDeg: { value: 90, basis: 'estimated' },
      postId: { value: 'P1', basis: 'source' },
    });
    const facilities = {
      userData: { kind: 'facilities', schemaVersion: SCHEMA_VERSION, features: [light('L1'), light('L2')] },
      geometry: object.geometry,
    };
    expect(facilityAt(facilities, 5)?.info.id).toBe('L2');
    expect(buildingAt(facilities, 5)).toBeNull();
    expect(facilityAt(object, 5)).toBeNull();
  });
  it('노면표시(차선)는 건물로 고르지 않고 노면표시로 알아본다', () => {
    const marking = { userData: { kind: 'roadMarkings', basis: 'estimated' }, geometry: object.geometry };
    expect(buildingAt(marking, 0)).toBeNull();
    expect(isRoadMarkings(marking.userData)).toBe(true);
    expect(isRoadMarkings(object.userData)).toBe(false);
  });
});

describe('loadRelease (DR-05, MB-02-1)', () => {
  const manifest: ReleaseManifest = {
    schemaVersion: SCHEMA_VERSION,
    release: 'r1',
    crs: { horizontal: 'EPSG:5179', vertical: '정표고' },
    pipeline: { version: '0.1.0', guideVersion: '0.1', inputsHash: 'x' },
    regions: [{ id: 'gumi', name: '구미동', parents: [], code: '1', status: '공개', tileset: 't.json',
      origin5179: [0, 0, 0], center: [0, 0, 0] }],
    sources: [],
    search: 'search-index.json',
  };
  const fake = (files: Record<string, unknown>): typeof fetch =>
    (async (url: string) => {
      const body = files[url];
      return body === undefined
        ? new Response('not found', { status: 404 })
        : new Response(JSON.stringify(body), { status: 200 });
    }) as unknown as typeof fetch;

  it('포인터가 가리키는 릴리스를 읽는다', async () => {
    const r = await loadRelease('/tiles/', fake({
      '/tiles/current.json': { release: 'r1' },
      '/tiles/releases/r1/release.json': manifest,
      '/tiles/releases/r1/search-index.json': index,
    }));
    expect(r.releaseUrl).toBe('/tiles/releases/r1');
    expect(r.search.entries).toHaveLength(3);
  });
  it('받지 못하면 DataLoadError', async () => {
    await expect(loadRelease('/tiles', fake({}))).rejects.toBeInstanceOf(DataLoadError);
  });
  it('형식 버전이 다르면 거부한다', () => {
    expect(() => validateManifest({ ...manifest, schemaVersion: 99 })).toThrow(/형식 버전/);
  });
});

describe('xy5179ToLonLat', () => {
  // 기댓값: 파이프라인 crs.xy5179_to_lonlat (pyproj)
  it.each([
    [962000, 1940000, 127.070326675, 37.458419988],
    [1000000, 2000000, 127.5, 38],
    [1100000, 1700000, 128.599749014, 35.290512166],
    [900000, 1500000, 126.423587997, 33.487169332],
  ])('(%d, %d) → pyproj 와 1e-7° 이내', (x, y, lon, lat) => {
    const [l, p] = xy5179ToLonLat(x, y);
    expect(Math.abs(l - lon)).toBeLessThan(1e-7);
    expect(Math.abs(p - lat)).toBeLessThan(1e-7);
  });
});

describe('가로등 점등 시각 (ADR-0016)', () => {
  const [lon, lat] = [127.13, 37.4]; // 성남시 분당구 부근
  const MIN = 60000;
  const HOUR = 60 * MIN;
  const day = Date.UTC(2026, 11, 6) - 9 * HOUR; // 2026-12-06 00:00 (한국 시각)
  /** 해가 지평선(−0.833°)을 지나는 순간을 1초까지 찾는다 */
  const crossing = (from: number, to: number) => {
    const down = sunIsDown(lon, lat, from);
    let [lo, hi] = [from, to];
    while (hi - lo > 1000) {
      const mid = (lo + hi) / 2;
      if (sunIsDown(lon, lat, mid) === down) lo = mid;
      else hi = mid;
    }
    return hi;
  };
  const sunrise = crossing(day + 5 * HOUR, day + 9 * HOUR);
  const sunset = crossing(day + 15 * HOUR, day + 19 * HOUR);

  it('일출·일몰이 그날 성남의 실제 시각 부근이다 (12월 초 일출 07시 30분대, 일몰 17시 10분대)', () => {
    expect((sunrise - day) / HOUR).toBeGreaterThan(7.3);
    expect((sunrise - day) / HOUR).toBeLessThan(7.75);
    expect((sunset - day) / HOUR).toBeGreaterThan(17.0);
    expect((sunset - day) / HOUR).toBeLessThan(17.4);
  });

  it('일몰 15분 전에 켜고 일출 15분 뒤에 끈다', () => {
    expect(streetlightsOn(lon, lat, day + 12 * HOUR)).toBe(false);
    expect(streetlightsOn(lon, lat, sunset - 16 * MIN)).toBe(false);
    expect(streetlightsOn(lon, lat, sunset - 14 * MIN)).toBe(true);
    expect(streetlightsOn(lon, lat, day + 23 * HOUR)).toBe(true);
    expect(streetlightsOn(lon, lat, sunrise + 14 * MIN)).toBe(true);
    expect(streetlightsOn(lon, lat, sunrise + 16 * MIN)).toBe(false);
  });

  it('다음에 켜지고 꺼지는 시각을 1초 안으로 찾는다', () => {
    expect(Math.abs(nextLightingChange(lon, lat, day + 12 * HOUR)! - (sunset - 15 * MIN))).toBeLessThan(2000);
    expect(Math.abs(nextLightingChange(lon, lat, day + 2 * HOUR)! - (sunrise + 15 * MIN))).toBeLessThan(2000);
  });
});

describe('환경 모드 (FR-06-2)', () => {
  const [lon, lat] = [127.11, 37.39]; // 성남 분당
  const noon = Date.parse('2026-12-06T12:00:00+09:00');
  const night = Date.parse('2026-12-06T22:00:00+09:00');

  it('기본 조명은 시각·날씨와 무관하고 그림자가 없다', () => {
    const a = sceneLook('neutral', lon, lat, noon, 0);
    const b = sceneLook('neutral', lon, lat, night, 1);
    expect(a.castShadow).toBe(false);
    expect(b.sky.getHex()).toBe(a.sky.getHex());
    expect(b.sunIntensity).toBe(a.sunIntensity);
    expect(b.ambientIntensity).toBe(a.ambientIntensity);
    expect(b.sunDirection.toArray()).toEqual(a.sunDirection.toArray());
    expect(a.sunDirection.y).toBeGreaterThan(0.7); // 한낮 높이의 해
    expect(a.sunDirection.z).toBeGreaterThan(0); // 남쪽 하늘
  });

  it('실제 모드는 시각에 따라 해·그림자, 구름에 따라 햇빛이 바뀐다', () => {
    const day = sceneLook('live', lon, lat, noon, 0);
    expect(day.castShadow).toBe(true);
    expect(day.sunIntensity).toBeGreaterThan(2);
    expect(day.sunDirection.z).toBeGreaterThan(0); // 정오의 해는 남쪽
    const cloudy = sceneLook('live', lon, lat, noon, 1);
    expect(cloudy.sunIntensity).toBeLessThan(day.sunIntensity * 0.2);
    const dark = sceneLook('live', lon, lat, night, 0);
    expect(dark.castShadow).toBe(false);
    expect(dark.sunIntensity).toBe(0);
    expect(dark.ambientIntensity).toBeLessThan(day.ambientIntensity);
  });
});
