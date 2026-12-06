import { describe, expect, it } from 'vitest';
import { BufferAttribute, BufferGeometry, MeshBasicMaterial, MeshStandardMaterial, ShaderLib } from 'three';
import {
  applyFacade,
  createDigitAtlas,
  createFacadeUniforms,
  hasFacade,
  koreaHour,
  patchFacadeShader,
  STOREFRONT_SHAPE,
  WINDOW_SHAPES,
  windowLitShare,
} from './facade';

describe('건물 창 셰이더 (ADR-0019)', () => {
  it('three 표준 재질 셰이더의 넣을 자리를 모두 찾고 값을 함께 쓴다', () => {
    const uniforms = createFacadeUniforms();
    const shader = {
      uniforms: {} as Record<string, { value: unknown }>,
      vertexShader: ShaderLib.physical.vertexShader,
      fragmentShader: ShaderLib.physical.fragmentShader,
    };
    patchFacadeShader(shader, uniforms);
    for (const name of ['uWindowLights', 'uWindowShare', 'uSkyColor', 'uDigits'] as const) {
      expect(shader.uniforms[name]).toBe(uniforms[name]);
    }
    expect(shader.vertexShader).toContain('vLabel = _label;');
    expect(shader.vertexShader.indexOf('vWindowSeed =')).toBeGreaterThan(shader.vertexShader.indexOf('vec3 objectNormal'));
    const f = shader.fragmentShader;
    // 법선을 구한 뒤, 조명 계산 전에 넣는다 (diffuseColor·roughnessFactor 를 바꾸고 법선으로 반사를 계산)
    const body = f.indexOf('float far = smoothstep');
    expect(body).toBeGreaterThan(f.indexOf('#include <normal_fragment_begin>'));
    expect(body).toBeGreaterThan(f.indexOf('#include <emissivemap_fragment>'));
    expect(body).toBeLessThan(f.indexOf('#include <lights_physical_fragment>'));
    expect(() => patchFacadeShader({ ...shader, fragmentShader: 'void main() {}' }, uniforms)).toThrow(/찾지 못했습니다/);
  });

  it('양식 번호 1~5 (파이프라인 FACADE_STYLES 순서)마다 창 모양이 칸 안에 있다', () => {
    expect(Object.keys(WINDOW_SHAPES).map(Number)).toEqual([1, 2, 3, 4, 5]);
    for (const s of [...Object.values(WINDOW_SHAPES), STOREFRONT_SHAPE]) {
      const [x0, y0, x1, y1] = s.glass;
      expect(0 <= x0 - s.frame && x0 < x1 && x1 + s.frame <= 1 && 0 <= y0 - s.frame && y0 < y1 && y1 <= 1).toBe(true);
      expect(Number.isInteger(s.panes) && s.panes >= 1 && s.rail[0] <= s.rail[1] && s.rail[1] <= y0).toBe(true);
    }
  });

  it('켜진 창 비율은 저녁에 많고 새벽에 적으며 자정에 이어진다', () => {
    expect(windowLitShare(20)).toBeGreaterThan(windowLitShare(23.5));
    expect(windowLitShare(23.5)).toBeGreaterThan(windowLitShare(3));
    expect(windowLitShare(0)).toBeCloseTo(windowLitShare(24));
    expect(windowLitShare(-1)).toBeCloseTo(windowLitShare(23));
    for (let h = 0; h < 24; h += 0.5) expect(windowLitShare(h)).toBeGreaterThan(0);
    expect(koreaHour(Date.UTC(2026, 11, 6, 15, 0))).toBe(0); // 한국 자정
    expect(koreaHour(Date.UTC(2026, 11, 6, 11, 30))).toBe(20.5);
  });

  it('창 속성이 있는 표준 재질에만, 한 번만 붙인다', () => {
    const g = new BufferGeometry();
    expect(hasFacade(g)).toBe(false);
    g.setAttribute('_facade', new BufferAttribute(new Uint8Array(4), 4));
    expect(hasFacade(g)).toBe(true);
    const uniforms = createFacadeUniforms();
    const m = new MeshStandardMaterial();
    applyFacade(m, uniforms);
    const hook = m.onBeforeCompile;
    applyFacade(m, uniforms);
    expect(m.onBeforeCompile).toBe(hook);
    expect(m.customProgramCacheKey()).toBe('facade-v2');
    const basic = new MeshBasicMaterial();
    applyFacade(basic, uniforms);
    expect(basic.userData.facade).toBeUndefined();
  });

  it('문서가 없는 환경에서는 숫자 그림을 만들지 않는다', () => {
    expect(createDigitAtlas()).toBeNull();
  });
});
