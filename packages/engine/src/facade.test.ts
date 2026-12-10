import { describe, expect, it } from 'vitest';
import { BufferAttribute, BufferGeometry, MeshBasicMaterial, MeshStandardMaterial, ShaderLib } from 'three';
import { applyFacade, createFacadeUniforms, ENTRANCE_SHAPE, hasFacade, patchFacadeShader } from './facade';

const patched = () => {
  const uniforms = createFacadeUniforms();
  const shader = {
    uniforms: {} as Record<string, { value: unknown }>,
    vertexShader: ShaderLib.physical.vertexShader,
    fragmentShader: ShaderLib.physical.fragmentShader,
  };
  patchFacadeShader(shader, uniforms);
  return { shader, uniforms };
};

describe('건물 벽 셰이더 (ADR-0024: 관찰한 현관 출입문만)', () => {
  it('three 표준 재질 셰이더의 넣을 자리를 모두 찾고 값을 함께 쓴다', () => {
    const { shader, uniforms } = patched();
    for (const name of ['uNightLights', 'uSkyColor'] as const) expect(shader.uniforms[name]).toBe(uniforms[name]);
    expect(shader.vertexShader.indexOf('vFacade = _facade;')).toBeGreaterThan(shader.vertexShader.indexOf('#include <begin_vertex>'));
    const f = shader.fragmentShader;
    // 법선을 구한 뒤, 조명 계산 전에 넣는다 (diffuseColor·roughnessFactor 를 바꾸고 법선으로 반사를 계산)
    const body = f.indexOf('vec2 fw = fwidth(vWall)');
    expect(body).toBeGreaterThan(f.indexOf('#include <normal_fragment_begin>'));
    expect(body).toBeGreaterThan(f.indexOf('#include <emissivemap_fragment>'));
    expect(body).toBeLessThan(f.indexOf('#include <lights_physical_fragment>'));
    expect(() => patchFacadeShader({ ...shader, fragmentShader: 'void main() {}' }, uniforms)).toThrow(/찾지 못했습니다/);
  });

  it('추정 창·복도 띠·계단 창·세대 벽기둥·상점 유리면·동 번호는 그리지 않는다', () => {
    const { shader } = patched();
    const f = shader.fragmentShader;
    expect(f).toContain('kind > 3.500 && kind < 4.500'); // 현관 상자만
    for (const gone of ['kind > 0.5 && kind < 1.5', 'kind > 2.5 && kind < 3.5', 'kind > 4.5 && kind < 5.5',
      'unitCells', 'uWindowShare', 'uDigits', 'vLabel', '_label', 'facadeHash']) {
      expect(f + shader.vertexShader).not.toContain(gone);
    }
  });

  it('현관 상자(벽 종류 4, ADR-0023)의 출입문은 면 가운데, 지면에서 시작하고 지붕 판 띠 아래에 들어간다', () => {
    const [x0, y0, x1, y1] = ENTRANCE_SHAPE.door;
    expect(x0).toBeCloseTo(-x1); // 면 가운데
    expect(y0).toBe(0);
    expect(x1 - x0).toBeCloseTo(1.8); // 파이프라인 entrances.DOOR_WIDTH_M
    expect(y1).toBeCloseTo(2.3); // 파이프라인 entrances.DOOR_HEIGHT_M
    // 잰 상자 높이의 하한(2.8 m, entrances.TOP_RANGE_M)에서도 문틀이 지붕 판 띠에 닿지 않는다
    expect(y1 + ENTRANCE_SHAPE.frame).toBeLessThan(2.8 - ENTRANCE_SHAPE.cap);
    expect(ENTRANCE_SHAPE.mullion).toBeLessThan(ENTRANCE_SHAPE.frame);
    expect(patched().shader.fragmentShader).toContain('float boxTop = vFacade.y * 0.1;');
  });

  it('외관 속성이 있는 표준 재질에만, 한 번만 붙인다', () => {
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
    expect(m.customProgramCacheKey()).toBe('facade-v6');
    const basic = new MeshBasicMaterial();
    applyFacade(basic, uniforms);
    expect(basic.userData.facade).toBeUndefined();
  });
});
