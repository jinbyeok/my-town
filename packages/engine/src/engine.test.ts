import { describe, expect, it } from 'vitest';
import type { BuildingInfo, ReleaseManifest, SearchIndex } from '@my-town/schema';
import { xy5179ToLonLat } from './geo';
import { buildingAt } from './picking';
import { qualityPreset } from './quality';
import { DataLoadError, loadRelease, validateManifest } from './release';
import { describeEntry, searchPlaces } from './search';

const index: SearchIndex = {
  schemaVersion: 1,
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
    userData: { kind: 'buildings', schemaVersion: 1, features: [info('A'), info('B')] },
    geometry: { getAttribute: (n: string) => (n === '_feature_id_0' ? { getX: (i: number) => (i < 4 ? 0 : 1) } : undefined) },
  };
  it('꼭짓점의 feature ID로 건물 정보를 찾는다', () => {
    expect(buildingAt(object, 2)?.info.id).toBe('A');
    expect(buildingAt(object, 7)?.info.id).toBe('B');
  });
  it('건물이 아닌 메시에서는 null', () => {
    expect(buildingAt({ userData: {}, geometry: object.geometry }, 0)).toBeNull();
  });
});

describe('loadRelease (DR-05, MB-02-1)', () => {
  const manifest: ReleaseManifest = {
    schemaVersion: 1,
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
