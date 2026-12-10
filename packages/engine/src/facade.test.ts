import { describe, expect, it } from 'vitest';
import { BufferAttribute, BufferGeometry, MeshBasicMaterial, MeshStandardMaterial, ShaderLib } from 'three';
import {
  applyFacade,
  CORE_WINDOW,
  CORRIDOR_SHAPE,
  createDigitAtlas,
  ENTRANCE_SHAPE,
  createFacadeUniforms,
  hasFacade,
  koreaHour,
  patchFacadeShader,
  PIER_UNIT_FRACTION,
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

  it('복도식 복도 띠(벽 종류 3, ADR-0023)는 층 안에서 난간 위 트인 복도에 문·창·등이 들어간다', () => {
    const { rail, open, door, window: pane, lamp } = CORRIDOR_SHAPE;
    expect(0 < rail && rail < open && open <= 1).toBe(true);
    for (const [x0, y0, x1, y1] of [door, pane, lamp]) {
      expect(0 <= x0 && x0 < x1 && x1 <= 1 && rail <= y0 && y0 < y1 && y1 <= open).toBe(true);
    }
    expect(door[2]).toBeLessThan(pane[0]); // 문과 창이 겹치지 않는다
    const shader = {
      uniforms: {} as Record<string, { value: unknown }>,
      vertexShader: ShaderLib.physical.vertexShader,
      fragmentShader: ShaderLib.physical.fragmentShader,
    };
    patchFacadeShader(shader, createFacadeUniforms());
    expect(shader.fragmentShader).toContain('kind > 2.5 && kind < 3.5');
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
    const shader = {
      uniforms: {} as Record<string, { value: unknown }>,
      vertexShader: ShaderLib.physical.vertexShader,
      fragmentShader: ShaderLib.physical.fragmentShader,
    };
    patchFacadeShader(shader, createFacadeUniforms());
    expect(shader.fragmentShader).toContain('kind > 3.5 && kind < 4.5');
    expect(shader.fragmentShader).toContain('float boxTop = vFacade.y * 0.1;');
  });

  it('세대 벽기둥·계단실 기둥(ADR-0023): 상점 유리면과 넷째 값이 겹치지 않고, 계단 창은 층 안에 든다', () => {
    // 세대당 1칸이어도 양쪽 벽기둥 사이에 유리가 남는다
    expect(2 * PIER_UNIT_FRACTION).toBeLessThan(0.5);
    const [x0, y0, x1, y1] = CORE_WINDOW;
    expect(x0).toBeCloseTo(-x1);
    expect(0 < y0 && y0 < y1 && y1 < 1).toBe(true);
    const shader = {
      uniforms: {} as Record<string, { value: unknown }>,
      vertexShader: ShaderLib.physical.vertexShader,
      fragmentShader: ShaderLib.physical.fragmentShader,
    };
    patchFacadeShader(shader, createFacadeUniforms());
    expect(shader.fragmentShader).toContain('vFacade.w > 0.5 && vFacade.w < 1.5'); // 1 만 상점 유리면
    expect(shader.fragmentShader).toContain('float unitCells = floor(vFacade.w + 0.5) - 1.0;');
    expect(shader.fragmentShader).toContain('kind > 4.5 && kind < 5.5');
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
    expect(m.customProgramCacheKey()).toBe('facade-v5');
    const basic = new MeshBasicMaterial();
    applyFacade(basic, uniforms);
    expect(basic.userData.facade).toBeUndefined();
  });

  it('문서가 없는 환경에서는 숫자 그림을 만들지 않는다', () => {
    expect(createDigitAtlas()).toBeNull();
  });
});
