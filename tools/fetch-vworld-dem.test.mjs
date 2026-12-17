import { describe, expect, it } from 'vitest';
import { ringsOf, TILE_DEG, tilesDigest, tilesFor } from './fetch-vworld-dem.mjs';

describe('fetch-vworld-dem', () => {
  const lon = 279540 * TILE_DEG - 180;
  const lat = 115906 * TILE_DEG - 90;
  const box = (a, b) => [[lon + a * TILE_DEG, lat + a * TILE_DEG], [lon + b * TILE_DEG, lat + a * TILE_DEG],
    [lon + b * TILE_DEG, lat + b * TILE_DEG], [lon + a * TILE_DEG, lat + b * TILE_DEG], [lon + a * TILE_DEG, lat + a * TILE_DEG]];

  it('경계 안쪽과 둘레 여유에 걸치는 타일을 모두 고른다', () => {
    const t = tilesFor([box(0.5, 6.5)], 1);
    expect(t.size).toBe(49); // 0~6 칸
    expect(t.has('279543_115909')).toBe(true);
    expect(tilesFor([box(0.5, 6.5)], 260).size).toBeGreaterThan(49);
  });

  it('MultiPolygon 고리도 읽는다', () => {
    const f = (geometry) => ({ features: [{ geometry }] });
    expect(ringsOf(f({ type: 'MultiPolygon', coordinates: [[box(0, 1)], [box(2, 3)]] }))).toHaveLength(2);
  });

  it('지문은 넣은 순서와 무관하다', () => {
    expect(tilesDigest([['b', '2'], ['a', '1']])).toBe(tilesDigest([['a', '1'], ['b', '2']]));
  });
});
