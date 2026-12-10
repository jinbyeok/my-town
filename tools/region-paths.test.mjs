import { join } from 'node:path';
import { describe, expect, it } from 'vitest';
import { rawPart, regionRawDir } from './region-paths.mjs';

// 파이프라인 pipeline/tests/test_rawlayout.py 와 같은 규칙 (ADR-0024)
describe('regionRawDir', () => {
  it('시도/시군구/구/동 단계 폴더', () => {
    const region = { id: 'seongnam-bundang-gumi', name: '구미동', parents: ['경기도', '성남시', '분당구'] };
    expect(regionRawDir('/repo', region)).toBe(join('/repo', 'data', 'raw', '경기도', '성남시', '분당구', '구미동'));
  });

  it('구가 없는 시는 시도/시/동', () => {
    const region = { id: 'kr-41370-gwol', name: '궐동', parents: ['경기도', '오산시'] };
    expect(regionRawDir('/repo', region)).toBe(join('/repo', 'data', 'raw', '경기도', '오산시', '궐동'));
  });

  it.each(['_shared', '가/나', '가\\나', ' 시험동', '..', ''])('폴더 이름으로 쓸 수 없는 행정구역 이름은 거절: %j', (bad) => {
    expect(() => rawPart(bad, 'x')).toThrow('원자료 폴더 이름');
    expect(() => regionRawDir('/repo', { id: 'x', name: bad, parents: ['경기도'] })).toThrow('원자료 폴더 이름');
  });
});
