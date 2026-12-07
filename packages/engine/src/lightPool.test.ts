import { describe, expect, it } from 'vitest';
import { AdditiveBlending, ShaderLib } from 'three';
import { createLightPoolMaterial, lightPoolProfile, patchLightPoolShader, POOL_FADE_START } from './lightPool';

describe('가로등 빛 원판 (ADR-0016 6번)', () => {
  it('가운데가 가장 밝고 가장자리로 갈수록 줄어 끝에서 0 이 된다', () => {
    expect(lightPoolProfile(0)).toBeCloseTo(1, 6);
    expect(lightPoolProfile(1)).toBe(0);
    let prev = Infinity;
    for (let i = 0; i <= 100; i++) {
      const v = lightPoolProfile(i / 100);
      expect(v).toBeLessThanOrEqual(prev);
      prev = v;
    }
  });

  it('가운데는 뾰족하지 않고, 가장자리는 기울기까지 0 이라 테두리가 보이지 않는다', () => {
    const slope = (r: number, h = 1e-4) => (lightPoolProfile(r + h) - lightPoolProfile(r - h)) / (2 * h);
    expect(Math.abs(slope(1e-3))).toBeLessThan(0.05);
    expect(Math.abs(slope(1 - 1e-3))).toBeLessThan(0.01);
    // 꺾이는 곳 없이 이어진다: 줄어드는 정도가 갑자기 바뀌지 않음
    for (let i = 2; i < 98; i++) {
      const r = i / 100;
      expect(Math.abs(slope(r + 0.01) - slope(r))).toBeLessThan(0.15);
    }
    expect(lightPoolProfile(POOL_FADE_START)).toBeGreaterThan(0);
  });

  it('three 기본 재질 셰이더에서 정점 알파를 밝기로 바꾸는 자리를 찾는다', () => {
    const shader = { fragmentShader: ShaderLib.basic.fragmentShader };
    patchLightPoolShader(shader);
    const f = shader.fragmentShader;
    expect(f.indexOf('poolLight')).toBeGreaterThan(f.indexOf('#include <color_fragment>'));
    expect(f).toContain('1.0 - vColor.a');
    expect(() => patchLightPoolShader({ fragmentShader: 'void main() {}' })).toThrow(/color_fragment/);
  });

  it('재질은 미리 곱한 알파로 더해 그리고 디더링하며 깊이는 쓰지 않는다', () => {
    const m = createLightPoolMaterial({ polygonOffset: true });
    expect(m.blending).toBe(AdditiveBlending);
    expect(m.premultipliedAlpha).toBe(true);
    expect(m.dithering).toBe(true);
    expect(m.depthWrite).toBe(false);
    expect(m.vertexColors).toBe(true);
    expect(m.polygonOffset).toBe(true);
    expect(m.customProgramCacheKey()).toBe('light-pool-v1');
  });
});
