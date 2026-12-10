import { Color } from 'three';
import type { BufferGeometry, Material, MeshStandardMaterial, WebGLProgramParametersWithUniforms } from 'three';

/**
 * 건물 벽 셰이더 (ADR-0019, ADR-0024). 파이프라인이 벽 정점에 넣은 값 가운데 관찰한 현관 상자(ADR-0023)의 출입문만 그린다.
 * glTF 응용 속성 이름은 three 에서 소문자가 된다.
 *
 * - _WALL: 현관 상자 벽은 (면 가운데 기준 가로 m, 문 앞 지면 기준 높이 m)
 * - _FACADE: (양식, 상자 높이 × 10, 벽 종류, 넷째 값). 벽 종류 4 = 현관 상자, 넷째 값 1 이면 그 면 가운데에 출입문
 *
 * 근거 없이 칸·층으로 나눠 그리던 창(벽 종류 1)·복도 띠(3)·계단실 창(5)·세대 벽기둥·1층 상점 유리면·측벽 동 번호(2, _LABEL)와
 * 지면 가까이 어둡게 하던 연출은 그리지 않는다 (ADR-0024). 파이프라인이 그 값을 넣은 타일도 민 벽으로 보인다.
 */
export const WALL_ATTRIBUTE = '_wall';
export const FACADE_ATTRIBUTE = '_facade';

/** 모든 건물 재질이 같은 객체를 쓴다 */
export interface FacadeUniforms {
  /** 밤 현관 로비 불빛 0 꺼짐 ~ 1 켜짐 (가로등 점등과 같이) */
  uNightLights: { value: number };
  /** 출입문 유리에 비치는 하늘색 (장면 배경색) */
  uSkyColor: { value: Color };
}

export const createFacadeUniforms = (): FacadeUniforms => ({
  uNightLights: { value: 0 },
  uSkyColor: { value: new Color('#dde6ef') },
});

/**
 * 현관 상자 (m): door = 출입문 유리 (x0, y0, x1, y1, 면 가운데·문 앞 지면 기준), frame = 문틀 폭, mullion = 가운데 문짝
 * 사이 틀 폭, cap = 상자 위 지붕 판 끝 띠 높이. 문 폭·높이는 화면에서 잴 수 없는 추정값 (파이프라인 entrances.DOOR_* 와 같은 값)
 */
export const ENTRANCE_SHAPE = {
  door: [-0.9, 0.0, 0.9, 2.3] as [number, number, number, number],
  frame: 0.08,
  mullion: 0.06,
  cap: 0.28,
};

/** 벽 종류 (_FACADE 셋째 값, 파이프라인 entrances.WALL_ENTRANCE 와 같은 값) */
export const WALL_ENTRANCE = 4;

const f = (v: number) => v.toFixed(3);
const vec4 = (r: readonly number[]) => `vec4(${r.map(f).join(', ')})`;

const VERTEX_HEAD = /* glsl */ `
attribute vec2 ${WALL_ATTRIBUTE};
attribute vec4 ${FACADE_ATTRIBUTE};
varying vec2 vWall;
varying vec4 vFacade;
`;

const VERTEX_BODY = /* glsl */ `
vWall = ${WALL_ATTRIBUTE};
vFacade = ${FACADE_ATTRIBUTE};
`;

const FRAGMENT_HEAD = /* glsl */ `
uniform float uNightLights;
uniform vec3 uSkyColor;
varying vec2 vWall;
varying vec4 vFacade;
// 되풀이하지 않는 구간 [a, b] 를 픽셀 폭 w 로 거른 값: 가까이서는 선명하고 멀리서는 넓이 비율(평균)이 된다
float facadeSpan(float x, float a, float b, float w) {
  w = max(w, 1e-4);
  return clamp((min(x + 0.5 * w, b) - max(x - 0.5 * w, a)) / w, 0.0, 1.0);
}
float facadeBox(vec2 p, vec4 r, vec2 w) { return facadeSpan(p.x, r.x, r.z, w.x) * facadeSpan(p.y, r.y, r.w, w.y); }
`;

/*
 * 발광(emissivemap) 다음에 넣는다: 법선(normal)·시선(vViewPosition)을 쓸 수 있고, 조명 계산 전이라 diffuseColor·
 * roughnessFactor 를 바꿀 수 있다. 미분(fwidth)은 분기 밖에서 구한다.
 */
const FRAGMENT_BODY = /* glsl */ `
{
  vec2 fw = fwidth(vWall) * 1.15;
  float kind = floor(vFacade.z + 0.5);
  if (kind > ${f(WALL_ENTRANCE - 0.5)} && kind < ${f(WALL_ENTRANCE + 0.5)}) {
    // 현관 상자 (ADR-0023): 위 끝 지붕 판 띠, 출입문 면에는 가운데에 양여닫이 유리문 (안쪽 로비는 어둡고 밤엔 불이 켜진 연출)
    vec3 wallColor = diffuseColor.rgb;
    float boxTop = vFacade.y * 0.1;
    float cap = facadeSpan(vWall.y, boxTop - ${f(ENTRANCE_SHAPE.cap)}, boxTop + 1.0, fw.y);
    diffuseColor.rgb = mix(diffuseColor.rgb, wallColor * 0.8, cap);
    if (vFacade.w > 0.5) {
      vec4 door = ${vec4(ENTRANCE_SHAPE.door)};
      float fr = ${f(ENTRANCE_SHAPE.frame)};
      float opening = facadeBox(vWall, door + vec4(-fr, 0.0, fr, fr), fw);
      float glass = facadeBox(vWall, door, fw);
      float mull = facadeSpan(vWall.x, -0.5 * ${f(ENTRANCE_SHAPE.mullion)}, 0.5 * ${f(ENTRANCE_SHAPE.mullion)}, fw.x);
      float doorGlass = glass * (1.0 - mull);
      float doorFrame = clamp(opening - glass, 0.0, 1.0) + glass * mull;
      diffuseColor.rgb = mix(diffuseColor.rgb, vec3(0.07, 0.075, 0.08), doorFrame);
      diffuseColor.rgb = mix(diffuseColor.rgb, vec3(0.04, 0.05, 0.055), doorGlass);
      roughnessFactor = mix(roughnessFactor, 0.12, doorGlass);
      float doorNdv = clamp(abs(dot(normal, normalize(-vViewPosition))), 0.0, 1.0);
      totalEmissiveRadiance += uSkyColor * 0.5 * (0.12 + 0.88 * pow(1.0 - doorNdv, 4.0)) * doorGlass * (1.0 - uNightLights);
      totalEmissiveRadiance += vec3(1.0, 0.88, 0.7) * 0.9 * doorGlass * uNightLights;
    }
  }
}
`;

function inject(source: string, chunk: string, code: string): string {
  const include = `#include <${chunk}>`;
  if (!source.includes(include)) throw new Error(`건물 벽 셰이더: ${include} 를 찾지 못했습니다`);
  return source.replace(include, `${include}\n${code}`);
}

/** 셰이더 원문에 현관 출입문 코드를 넣는다 (onBeforeCompile). 시험에서 three 셰이더 원문으로 확인한다 */
export function patchFacadeShader(shader: Pick<WebGLProgramParametersWithUniforms, 'uniforms' | 'vertexShader' | 'fragmentShader'>,
  uniforms: FacadeUniforms): void {
  Object.assign(shader.uniforms, uniforms);
  let v = inject(shader.vertexShader, 'common', VERTEX_HEAD);
  v = inject(v, 'begin_vertex', VERTEX_BODY);
  let fr = inject(shader.fragmentShader, 'common', FRAGMENT_HEAD);
  fr = inject(fr, 'emissivemap_fragment', FRAGMENT_BODY);
  shader.vertexShader = v;
  shader.fragmentShader = fr;
}

/** 외관 속성이 있는 건물 메시인지 */
export const hasFacade = (geometry: BufferGeometry): boolean => !!geometry.getAttribute(FACADE_ATTRIBUTE);

/** 건물 재질에 벽 셰이더를 붙인다. 같은 재질은 한 번만. 셰이더는 모든 타일이 함께 쓴다 */
export function applyFacade(material: Material, uniforms: FacadeUniforms): void {
  const m = material as MeshStandardMaterial;
  if (!m.isMeshStandardMaterial || m.userData.facade) return;
  m.userData.facade = true;
  m.onBeforeCompile = (shader) => patchFacadeShader(shader, uniforms);
  m.customProgramCacheKey = () => 'facade-v6';
  m.needsUpdate = true;
}
