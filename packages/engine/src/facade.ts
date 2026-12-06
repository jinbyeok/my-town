import type { BufferGeometry, Material, MeshStandardMaterial, WebGLProgramParametersWithUniforms } from 'three';

/**
 * 건물 창 (ADR-0019). 파이프라인이 벽 정점에 넣은 칸·층 좌표(_WALL)와 외관 값(_FACADE)으로 셰이더가 창을 칠한다.
 * glTF 응용 속성 이름은 three 에서 소문자가 된다.
 *
 * _FACADE = (양식, 창을 그린 층 수, 창 벽 0·1, 1층 상점 유리면 0·1).
 * 양식 번호는 파이프라인 buildings.FACADE_STYLES 순서 + 1: 1 apartment, 2 house, 3 shop, 4 office, 5 generic.
 */
export const WALL_ATTRIBUTE = '_wall';
export const FACADE_ATTRIBUTE = '_facade';

/** 모든 건물 재질이 같은 객체를 쓴다. 0 꺼짐 ~ 1 켜짐 */
export interface FacadeUniforms {
  uWindowLights: { value: number };
}

export const createFacadeUniforms = (): FacadeUniforms => ({ uWindowLights: { value: 0 } });

/** 창 칸 안의 유리 사각형 (x0, y0, x1, y1). 칸 = 창 간격 × 층고, y 는 그 층 바닥에서 */
export const WINDOW_RECTS: Record<number, [number, number, number, number]> = {
  1: [0.06, 0.3, 0.94, 0.86], // 공동주택: 발코니 띠창
  2: [0.28, 0.38, 0.72, 0.8], // 단독·다세대: 작은 창
  3: [0.05, 0.32, 0.95, 0.82], // 근린생활·판매: 띠창
  4: [0.07, 0.1, 0.93, 0.92], // 업무: 유리벽 격자
  5: [0.22, 0.34, 0.78, 0.8], // 그 밖: 보통 창
};
/** 1층 상점 유리면 */
export const STOREFRONT_RECT: [number, number, number, number] = [0.03, 0.04, 0.97, 0.8];
/** 밤에 불이 켜진 창의 비율 (화면 연출, 자료 값 아님) */
export const LIT_SHARE = 0.38;
/** 유리색 (선형 색 공간 — 화면에서는 짙은 청회색) */
const GLASS = 'vec3(0.035, 0.05, 0.07)';

const vec4 = (r: number[]) => `vec4(${r.map((v) => v.toFixed(3)).join(', ')})`;

const VERTEX_HEAD = /* glsl */ `
attribute vec2 ${WALL_ATTRIBUTE};
attribute vec4 ${FACADE_ATTRIBUTE};
attribute float _feature_id_0;
varying vec2 vWall;
varying vec4 vFacade;
varying float vWindowSeed;
`;

const VERTEX_BODY = /* glsl */ `
vWall = ${WALL_ATTRIBUTE};
vFacade = ${FACADE_ATTRIBUTE};
vWindowSeed = _feature_id_0 + dot(objectNormal, vec3(17.0, 0.0, 31.0));
`;

const FRAGMENT_HEAD = /* glsl */ `
uniform float uWindowLights;
varying vec2 vWall;
varying vec4 vFacade;
varying float vWindowSeed;
float facadeHash(vec3 p) { return fract(sin(dot(p, vec3(12.9898, 78.233, 37.719))) * 43758.5453); }
float facadeBox(vec2 p, vec4 r, vec2 w) {
  vec2 a = smoothstep(r.xy - w, r.xy + w, p);
  vec2 b = 1.0 - smoothstep(r.zw - w, r.zw + w, p);
  return a.x * a.y * b.x * b.y;
}
`;

const rectFor = Object.entries(WINDOW_RECTS)
  .map(([id, r], i) => `${i ? 'else ' : ''}if (style < ${Number(id) + 0.5}) rect = ${vec4(r)};`)
  .join('\n    ');

// 미분(fwidth)은 분기 밖에서 구한다 (분기 안에서는 값이 정해지지 않는다)
const FRAGMENT_COLOR = /* glsl */ `
float facadeGlass = 0.0;
float facadeLit = 0.0;
{
  vec2 fw = fwidth(vWall);
  // 창 한 칸이 화면에서 몇 픽셀 안 되면 무늬 대신 평균색 (모아레 방지)
  float facadeFar = smoothstep(0.25, 0.6, max(fw.x, fw.y));
  if (vFacade.z > 0.5 && vWall.y >= 0.0 && vWall.y < vFacade.y) {
    float style = floor(vFacade.x + 0.5);
    float level = floor(vWall.y);
    vec4 rect = ${vec4(WINDOW_RECTS[5]!)};
    ${rectFor}
    if (level < 0.5 && vFacade.w > 0.5) rect = ${vec4(STOREFRONT_RECT)};
    float coverage = (rect.z - rect.x) * (rect.w - rect.y);
    float mask = facadeBox(fract(vWall), rect, max(fw * 0.75, vec2(0.004)));
    facadeGlass = mix(mask, coverage, facadeFar);
    float lit = step(facadeHash(vec3(floor(vWall.x), level, vWindowSeed)), ${LIT_SHARE.toFixed(2)});
    facadeLit = mix(lit * mask, ${LIT_SHARE.toFixed(2)} * coverage, facadeFar) * uWindowLights;
    // 멀리서는 평균색을 덜 어둡게 (창이 많은 건물이 회색 덩어리로 보이지 않게)
    diffuseColor.rgb = mix(diffuseColor.rgb, ${GLASS}, facadeGlass * mix(0.92, 0.6, facadeFar));
  }
}
`;

const FRAGMENT_ROUGHNESS = /* glsl */ `
roughnessFactor = mix(roughnessFactor, 0.3, facadeGlass);
`;

const FRAGMENT_EMISSIVE = /* glsl */ `
totalEmissiveRadiance += vec3(1.0, 0.8, 0.52) * facadeLit;
`;

function inject(source: string, chunk: string, code: string): string {
  const include = `#include <${chunk}>`;
  if (!source.includes(include)) throw new Error(`건물 창 셰이더: ${include} 를 찾지 못했습니다`);
  return source.replace(include, `${include}\n${code}`);
}

/** 셰이더 원문에 창 코드를 넣는다 (onBeforeCompile). 시험에서 three 셰이더 원문으로 확인한다 */
export function patchFacadeShader(shader: Pick<WebGLProgramParametersWithUniforms, 'uniforms' | 'vertexShader' | 'fragmentShader'>,
  uniforms: FacadeUniforms): void {
  shader.uniforms.uWindowLights = uniforms.uWindowLights;
  let v = inject(shader.vertexShader, 'common', VERTEX_HEAD);
  v = inject(v, 'begin_vertex', VERTEX_BODY);
  let f = inject(shader.fragmentShader, 'common', FRAGMENT_HEAD);
  f = inject(f, 'color_fragment', FRAGMENT_COLOR);
  f = inject(f, 'roughnessmap_fragment', FRAGMENT_ROUGHNESS);
  f = inject(f, 'emissivemap_fragment', FRAGMENT_EMISSIVE);
  shader.vertexShader = v;
  shader.fragmentShader = f;
}

/** 창 속성이 있는 건물 메시인지 */
export const hasFacade = (geometry: BufferGeometry): boolean => !!geometry.getAttribute(FACADE_ATTRIBUTE);

/** 건물 재질에 창 셰이더를 붙인다. 같은 재질은 한 번만. 셰이더는 모든 타일이 함께 쓴다 */
export function applyFacade(material: Material, uniforms: FacadeUniforms): void {
  const m = material as MeshStandardMaterial;
  if (!m.isMeshStandardMaterial || m.userData.facade) return;
  m.userData.facade = true;
  m.onBeforeCompile = (shader) => patchFacadeShader(shader, uniforms);
  m.customProgramCacheKey = () => 'facade-v1';
  m.needsUpdate = true;
}
