/** 화질 설정 (FR-08-1). 바꿔도 위치·방향·선택은 유지된다. */
export type Quality = 'auto' | 'high' | 'light';

export interface QualityPreset {
  /** 3D Tiles 화면 오차 목표(px). 작을수록 상세 */
  errorTarget: number;
  pixelRatio: number;
  /** 상주 타일 메모리 상한(바이트) — ST-01-1 예산의 초기값, 성남 기준 기기 측정 후 확정 */
  maxBytes: number;
}

export function qualityPreset(q: Quality, devicePixelRatio: number): QualityPreset {
  const dpr = Math.max(1, devicePixelRatio || 1);
  switch (q) {
    case 'high':
      return { errorTarget: 3, pixelRatio: Math.min(dpr, 3), maxBytes: 512 * 2 ** 20 };
    case 'light':
      return { errorTarget: 16, pixelRatio: 1, maxBytes: 128 * 2 ** 20 };
    case 'auto':
    default:
      return { errorTarget: 8, pixelRatio: Math.min(dpr, 2), maxBytes: 256 * 2 ** 20 };
  }
}
