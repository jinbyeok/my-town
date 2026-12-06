import { describe, expect, it } from 'vitest';
import { BufferAttribute, BufferGeometry, MeshBasicMaterial, MeshStandardMaterial, ShaderLib } from 'three';
import { applyFacade, createFacadeUniforms, hasFacade, patchFacadeShader, WINDOW_RECTS } from './facade';

describe('건물 창 셰이더 (ADR-0019)', () => {
  it('three 표준 재질 셰이더의 넣을 자리를 모두 찾는다', () => {
    const uniforms = createFacadeUniforms();
    const shader = {
      uniforms: {} as Record<string, { value: unknown }>,
      vertexShader: ShaderLib.physical.vertexShader,
      fragmentShader: ShaderLib.physical.fragmentShader,
    };
    patchFacadeShader(shader, uniforms);
    expect(shader.uniforms.uWindowLights).toBe(uniforms.uWindowLights);
    expect(shader.vertexShader).toContain('vWall = _wall;');
    expect(shader.vertexShader.indexOf('vWindowSeed =')).toBeGreaterThan(shader.vertexShader.indexOf('vec3 objectNormal'));
    const f = shader.fragmentShader;
    // 창 색은 정점 색(선택 강조) 다음에, 거칠기·발광은 그 뒤에
    expect(f.indexOf('facadeGlass = mix')).toBeGreaterThan(f.indexOf('#include <color_fragment>'));
    expect(f.indexOf('roughnessFactor = mix(roughnessFactor, 0.3')).toBeGreaterThan(f.indexOf('#include <roughnessmap_fragment>'));
    expect(f.indexOf('totalEmissiveRadiance += vec3(1.0, 0.8, 0.52)')).toBeGreaterThan(f.indexOf('#include <emissivemap_fragment>'));
    expect(() => patchFacadeShader({ ...shader, fragmentShader: 'void main() {}' }, uniforms)).toThrow(/찾지 못했습니다/);
  });

  it('양식 번호 1~5 (파이프라인 FACADE_STYLES 순서)마다 창 사각형이 칸 안에 있다', () => {
    expect(Object.keys(WINDOW_RECTS).map(Number)).toEqual([1, 2, 3, 4, 5]);
    for (const [x0, y0, x1, y1] of Object.values(WINDOW_RECTS)) {
      expect(0 < x0 && x0 < x1 && x1 < 1 && 0 < y0 && y0 < y1 && y1 < 1).toBe(true);
    }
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
    expect(m.customProgramCacheKey()).toBe('facade-v1');
    const basic = new MeshBasicMaterial();
    applyFacade(basic, uniforms);
    expect(basic.userData.facade).toBeUndefined();
  });
});
