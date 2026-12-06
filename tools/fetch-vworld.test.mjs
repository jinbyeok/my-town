import { describe, expect, it } from 'vitest';
import { dongSlug, planCity, planNational } from './fetch-vworld.mjs';

const square = (x, y) => ({
  type: 'Polygon',
  coordinates: [[[x, y], [x + 0.01, y], [x + 0.01, y + 0.01], [x, y + 0.01], [x, y]]],
});
const dong = (code, kor, eng, full, x = 127, y = 37) => ({
  type: 'Feature',
  geometry: square(x, y),
  properties: { emd_cd: code, emd_kor_nm: kor, emd_eng_nm: eng, full_nm: full },
});
const template = { bufferMeters: 150, vworldLayers: [{ id: 'LT_C_SPBD', role: 'buildings' }] };

describe('fetch-vworld 전국 계획', () => {
  const features = [
    dong('41135114', '구미동', 'Gumi-dong', '경기도 성남시 분당구 구미동'),
    dong('11590101', '노량진동', 'Noryangjin-dong', '서울특별시 동작구 노량진동'),
    dong('41135114', '구미동', 'Gumi-dong', '경기도 성남시 분당구 구미동'), // 나눠 받은 경계에 걸려 두 번 온 동
    dong('47190123', '구미동', 'Gumi-dong', '경상북도 구미시 구미동'),
    dong('47190124', '구미동', 'Gumi-dong', '경상북도 구미시 구미동'), // 같은 시군구, 같은 영문 이름
  ];

  it('법정동 코드마다 하나씩, 코드 순으로 계획하고 기존 지역 ID를 그대로 쓴다', () => {
    const plan = planNational(template, features, {
      existingByCode: new Map([['41135114', 'seongnam-bundang-gumi']]),
    });
    expect(plan.map((r) => r.id)).toEqual([
      'kr-11590-noryangjin',
      'seongnam-bundang-gumi',
      'kr-47190-gumi',
      'kr-47190124',
    ]);
    const r = plan[0];
    expect(r.code).toBe('11590101');
    expect(r.parents).toEqual(['서울특별시', '동작구']);
    expect(r.parentMatch).toBe('동작구');
    expect(r.vworldLayers).toBe(template.vworldLayers);
  });

  it('--prefix 로 법정동 코드 앞자리만 고른다', () => {
    const plan = planNational(template, features, { prefix: '41' });
    expect(plan.map((r) => r.code)).toEqual(['41135114']);
  });

  it('시 계획은 기존처럼 시·구 이름으로 ID를 만든다', () => {
    const city = { id: 'seongnam', codePrefix: '4113', districts: { 41135: 'bundang' } };
    expect(planCity(city, template, features).map((r) => r.id)).toEqual(['seongnam-bundang-gumi']);
  });

  it('영문 동 이름에서 접미사를 뗀다', () => {
    expect(dongSlug({ emd_eng_nm: 'Jongno 1(il)-ga' })).toBe('jongno1il');
    expect(dongSlug({ emd_eng_nm: '', emd_cd: '1' })).toBe('1');
  });
});
