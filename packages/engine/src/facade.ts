import { CanvasTexture, Color, LinearMipmapLinearFilter, NoColorSpace } from 'three';
import type { BufferGeometry, Material, MeshStandardMaterial, Texture, WebGLProgramParametersWithUniforms } from 'three';

/**
 * 건물 창 (ADR-0019). 파이프라인이 벽 정점에 넣은 값으로 셰이더가 창을 그린다. glTF 응용 속성 이름은 three 에서 소문자가 된다.
 *
 * - _WALL: 창 벽은 (칸, 층), 측벽은 (가운데 0 기준 층고 단위, 층)
 * - _FACADE: (양식, 창을 그린 층 수, 벽 종류 0 민 벽·1 창·2 측벽·3 복도 띠·4 현관 상자·5 계단실 기둥, 넷째 값)
 *   넷째 값: 1 = 1층 상점 유리면, 2 이상 = 세대 벽기둥(ADR-0023, 값 − 1 = 세대당 칸 수 — 세대 경계에 벽기둥, 세대 안 유리는 이어짐)
 *   계단실 기둥(ADR-0023): 현관 위 세로 띠. _WALL 은 (띠 가운데 기준 가로 m, 층), 층마다 작은 계단 창
 *   복도 띠(ADR-0023): 복도식 공동주택의 복도 쪽 벽. 층마다 난간 벽 위로 그늘진 복도와 현관문·작은 창을 칸마다 그린다
 *   현관 상자(ADR-0023): 계단실 앞 1층 현관 상자의 벽. _WALL 은 (면 가운데 기준 가로 m, 문 앞 지면 기준 높이 m),
 *   둘째 값은 상자 높이 × 10, 넷째 값 1 이면 그 면 가운데에 출입문을 그린다
 *   양식 번호는 파이프라인 buildings.FACADE_STYLES 순서 + 1: 1 apartment, 2 house, 3 shop, 4 office, 5 generic
 * - _LABEL: 측벽에 쓸 동 번호 (건물 동 명칭, 출처 값)
 *
 * 창틀·창살·난간·커튼·밤 불빛 색은 화면 연출이다(자료 값 아님). 멀리서는 같은 넓이의 평균색으로 바뀌어 깜빡이지 않는다.
 */
export const WALL_ATTRIBUTE = '_wall';
export const FACADE_ATTRIBUTE = '_facade';
export const LABEL_ATTRIBUTE = '_label';

/** 측벽 동 번호: 글자 높이(층), 글자 폭 ÷ 높이, 위 끝에서 글자 위까지(층). 파이프라인 buildings.LABEL_* 와 같은 값 */
export const LABEL_HEIGHT_FLOORS = 1.8;
export const LABEL_DIGIT_ASPECT = 0.6;
export const LABEL_TOP_GAP_FLOORS = 1.0;

/** 모든 건물 재질이 같은 객체를 쓴다 */
export interface FacadeUniforms {
  /** 밤 창 불빛 0 꺼짐 ~ 1 켜짐 (가로등 점등과 같이) */
  uWindowLights: { value: number };
  /** 켜진 창 비율 (시각에 따라, windowLitShare) */
  uWindowShare: { value: number };
  /** 유리에 비치는 하늘색 (장면 배경색) */
  uSkyColor: { value: Color };
  /** 숫자 0~9 그림 (알파). 만들 수 없는 환경이면 null — 번호를 그리지 않는다 */
  uDigits: { value: Texture | null };
}

export const createFacadeUniforms = (): FacadeUniforms => ({
  uWindowLights: { value: 0 },
  uWindowShare: { value: 0.4 },
  uSkyColor: { value: new Color('#dde6ef') },
  uDigits: { value: null },
});

/** 시각(0~24시)별 켜진 창 비율 — 연출값. 저녁에 많고 새벽에 적다 */
const SHARE_BY_HOUR: [number, number][] = [
  [0, 0.24], [1, 0.16], [3, 0.08], [5, 0.1], [6, 0.22], [7, 0.28], [9, 0.16],
  [16, 0.2], [18, 0.5], [19, 0.62], [21, 0.62], [22, 0.5], [23, 0.36], [24, 0.24],
];

export function windowLitShare(hour: number): number {
  const h = ((hour % 24) + 24) % 24;
  for (let i = 1; i < SHARE_BY_HOUR.length; i++) {
    const [h1, s1] = SHARE_BY_HOUR[i]!;
    const [h0, s0] = SHARE_BY_HOUR[i - 1]!;
    if (h <= h1) return s0 + ((s1 - s0) * (h - h0)) / (h1 - h0);
  }
  return SHARE_BY_HOUR[0]![1];
}

/** 대한민국 표준시(UTC+9)의 시각(0~24, 소수) */
export const koreaHour = (now: number): number => (((now / 3600000 + 9) % 24) + 24) % 24;

/**
 * 양식별 창 모양 (칸 안 좌표 0~1, y 는 그 층 바닥에서):
 * glass = 유리 (x0, y0, x1, y1), frame = 창틀 두께, panes = 유리 나눔 수, mullion = 창살 두께(유리 한 칸 대비),
 * rail = 아래 난간·하부 패널 (y0, y1, 없으면 0 0), metal = 창틀 색 0 흰색 ~ 1 짙은 금속, reflect = 반사 세기
 */
export interface WindowShape {
  glass: [number, number, number, number];
  frame: number;
  panes: number;
  mullion: number;
  rail: [number, number];
  metal: number;
  reflect: number;
}

export const WINDOW_SHAPES: Record<number, WindowShape> = {
  // 공동주택: 슬래브 띠 아래로 발코니 난간, 그 위 4짝 미닫이 유리
  1: { glass: [0.04, 0.3, 0.96, 0.93], frame: 0.016, panes: 4, mullion: 0.045, rail: [0.09, 0.29], metal: 0, reflect: 0.45 },
  // 단독·다세대: 2짝 창
  2: { glass: [0.27, 0.38, 0.73, 0.8], frame: 0.025, panes: 2, mullion: 0.06, rail: [0, 0], metal: 0, reflect: 0.5 },
  // 근린생활·판매: 허리 벽 위 띠창
  3: { glass: [0.03, 0.3, 0.97, 0.86], frame: 0.015, panes: 3, mullion: 0.03, rail: [0, 0], metal: 1, reflect: 0.6 },
  // 업무: 유리벽 (층 사이 짙은 패널)
  4: { glass: [0.0, 0.16, 1.0, 1.0], frame: 0.0, panes: 1, mullion: 0.035, rail: [0.0, 0.14], metal: 1, reflect: 0.85 },
  // 그 밖: 2짝 창
  5: { glass: [0.22, 0.34, 0.78, 0.82], frame: 0.025, panes: 2, mullion: 0.06, rail: [0, 0], metal: 0, reflect: 0.5 },
};
/**
 * 복도식 공동주택의 복도 띠 (층 안 세로 좌표 0~1): rail = 난간 벽 윗선, open = 트인 복도 위 끝(슬래브 아래),
 * door·window = 칸 안 현관문·복도 쪽 창 (x0, y0, x1, y1), lamp = 복도 천장 등
 */
export const CORRIDOR_SHAPE = {
  rail: 0.42, open: 0.9,
  door: [0.12, 0.42, 0.4, 0.86] as [number, number, number, number],
  window: [0.56, 0.58, 0.9, 0.84] as [number, number, number, number],
  lamp: [0.46, 0.82, 0.54, 0.88] as [number, number, number, number],
};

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

/** 세대 벽기둥 폭: 세대 폭에 대한 한쪽 비율 (연출값, ADR-0023) */
export const PIER_UNIT_FRACTION = 0.08;

/** 계단실 기둥의 층마다 작은 창: x0·x1 = 띠 가운데 기준 m, y0·y1 = 층 안 세로 좌표 (연출값, ADR-0023) */
export const CORE_WINDOW = [-0.45, 0.38, 0.45, 0.76] as [number, number, number, number];

/** 1층 상점 유리면 */
export const STOREFRONT_SHAPE: WindowShape = {
  glass: [0.03, 0.04, 0.97, 0.78], frame: 0.02, panes: 3, mullion: 0.03, rail: [0, 0], metal: 1, reflect: 0.6,
};

const f = (v: number) => v.toFixed(3);
const vec4 = (r: readonly number[]) => `vec4(${r.map(f).join(', ')})`;
const shapeGlsl = (s: WindowShape) =>
  `gr = ${vec4(s.glass)}; frameW = ${f(s.frame)}; panes = ${f(s.panes)}; mullW = ${f(s.mullion)}; ` +
  `rail = vec2(${f(s.rail[0])}, ${f(s.rail[1])}); metal = ${f(s.metal)}; reflectK = ${f(s.reflect)};`;

const VERTEX_HEAD = /* glsl */ `
attribute vec2 ${WALL_ATTRIBUTE};
attribute vec4 ${FACADE_ATTRIBUTE};
attribute float ${LABEL_ATTRIBUTE};
attribute float _feature_id_0;
varying vec2 vWall;
varying vec4 vFacade;
varying float vLabel;
varying float vWindowSeed;
`;

const VERTEX_BODY = /* glsl */ `
vWall = ${WALL_ATTRIBUTE};
vFacade = ${FACADE_ATTRIBUTE};
vLabel = ${LABEL_ATTRIBUTE};
vWindowSeed = _feature_id_0 * 1.37 + dot(objectNormal, vec3(17.0, 0.0, 31.0));
`;

const FRAGMENT_HEAD = /* glsl */ `
uniform float uWindowLights;
uniform float uWindowShare;
uniform vec3 uSkyColor;
uniform sampler2D uDigits;
varying vec2 vWall;
varying vec4 vFacade;
varying float vLabel;
varying float vWindowSeed;
float facadeHash(vec3 p) {
  p = fract(p * 0.1031);
  p += dot(p, p.zyx + 31.32);
  return fract((p.x + p.y) * p.z);
}
// 주기 1인 펄스 [a, b) 의 0 ~ x 적분
float facadePulseInt(float x, float a, float b) { return floor(x) * (b - a) + clamp(fract(x), a, b) - a; }
// 픽셀 폭 w 로 거른 펄스: 가까이서는 선명하고 멀리서는 넓이 비율(평균)이 된다
float facadePulse(float x, float a, float b, float w) {
  w = max(w, 1e-4);
  return (facadePulseInt(x + 0.5 * w, a, b) - facadePulseInt(x - 0.5 * w, a, b)) / w;
}
float facadeRect(vec2 p, vec4 r, vec2 w) { return facadePulse(p.x, r.x, r.z, w.x) * facadePulse(p.y, r.y, r.w, w.y); }
// 되풀이하지 않는 구간 [a, b] 를 픽셀 폭 w 로 거른 값 (현관 상자처럼 m 단위 좌표)
float facadeSpan(float x, float a, float b, float w) {
  w = max(w, 1e-4);
  return clamp((min(x + 0.5 * w, b) - max(x - 0.5 * w, a)) / w, 0.0, 1.0);
}
float facadeBox(vec2 p, vec4 r, vec2 w) { return facadeSpan(p.x, r.x, r.z, w.x) * facadeSpan(p.y, r.y, r.w, w.y); }
`;

const shapeSelect = Object.entries(WINDOW_SHAPES)
  .map(([id, s], i) => `${i ? 'else ' : ''}if (style < ${Number(id) + 0.5}) { ${shapeGlsl(s)} }`)
  .join('\n    ');

/*
 * 발광(emissivemap) 다음에 넣는다: 법선(normal)·시선(vViewPosition)을 쓸 수 있고, 조명 계산 전이라 diffuseColor·
 * roughnessFactor 를 바꿀 수 있다. 미분(fwidth·dFdx)과 표본은 분기 밖에서 구한다.
 */
const FRAGMENT_BODY = /* glsl */ `
{
  vec2 fw = fwidth(vWall) * 1.15;
  vec2 dx = dFdx(vWall);
  vec2 dy = dFdy(vWall);
  // 창 한 칸이 화면에서 2~3픽셀보다 작으면 창마다 다른 색을 평균색으로
  float far = smoothstep(0.3, 0.85, max(fw.x, fw.y));
  float style = floor(vFacade.x + 0.5);
  float kind = floor(vFacade.z + 0.5);
  float level = floor(vWall.y);
  vec3 cellId = vec3(floor(vWall.x), level, vWindowSeed);
  float h1 = facadeHash(cellId);
  float h2 = facadeHash(cellId + 17.0);
  float h3 = facadeHash(cellId + 41.0);
  vec3 wallColor = diffuseColor.rgb;
  if (style > 0.5) {
    // 지면 가까이 조금 어둡게 (먼지·그늘)
    diffuseColor.rgb *= mix(0.8, 1.0, smoothstep(-0.2, 0.5, vWall.y));
  }
  if (kind > 0.5 && kind < 1.5 && vWall.y >= 0.0 && vWall.y < vFacade.y) {
    vec4 gr; float frameW; float panes; float mullW; vec2 rail; float metal; float reflectK;
    ${shapeGlsl(WINDOW_SHAPES[5]!)}
    ${shapeSelect}
    bool shop = level < 0.5 && vFacade.w > 0.5 && vFacade.w < 1.5;
    if (shop) { ${shapeGlsl(STOREFRONT_SHAPE)} }
    if (vFacade.w > 1.5) {
      // 세대 벽기둥 (ADR-0023): 세대 첫 칸 왼쪽·끝 칸 오른쪽에 벽기둥, 세대 안 칸 사이는 유리가 이어진다
      float unitCells = floor(vFacade.w + 0.5) - 1.0;
      float cellInUnit = mod(floor(vWall.x), unitCells);
      float pierW = ${f(PIER_UNIT_FRACTION)} * unitCells;
      gr.x = cellInUnit < 0.5 ? pierW : 0.0;
      gr.z = cellInUnit > unitCells - 1.5 ? 1.0 - pierW : 1.0;
    }
    vec2 c = vWall;
    float glass = facadeRect(c, gr, fw);
    float opening = facadeRect(c, gr + vec4(-frameW, -frameW, frameW, frameW), fw);
    float paneW = (gr.z - gr.x) / panes;
    float mull = facadePulse((fract(c.x) - gr.x) / paneW + 0.5 * mullW, 0.0, mullW, fw.x / paneW);
    float glassVis = glass * (1.0 - mull);
    float frameVis = clamp(opening - glass, 0.0, 1.0) + glass * mull;
    float railVis = rail.y > rail.x ? facadeRect(c, vec4(gr.x - frameW, rail.x, gr.z + frameW, rail.y), fw) : 0.0;
    // 층마다 슬래브 끝 아래 그늘 (위층 바닥이 드리우는)
    float slabShade = facadePulse(c.y, 0.9, 1.0, fw.y);
    float yl = clamp((fract(c.y) - gr.y) / (gr.w - gr.y), 0.0, 1.0);

    // 유리: 짙은 청회색 + 창마다 커튼·블라인드·밝기 차이 (가까이서만)
    vec3 tint = style > 3.5 && style < 4.5 ? vec3(0.03, 0.055, 0.075) : vec3(0.018, 0.034, 0.042);
    vec3 curtain = h3 < 0.5 ? vec3(0.42, 0.36, 0.27) : vec3(0.36, 0.37, 0.38);
    float curtainK = h2 < 0.32 ? 0.25 + 0.25 * h3 : 0.0;
    vec3 varied = mix(tint * (0.75 + 0.5 * h1), curtain, curtainK);
    vec3 glassColor = mix(varied, mix(tint, vec3(0.4, 0.36, 0.3), 0.06), far);
    glassColor *= mix(1.0, 0.55, smoothstep(0.78, 1.0, yl));  // 창 윗부분은 처마 그늘
    vec3 frameColor = mix(vec3(0.8, 0.8, 0.78), vec3(0.06, 0.065, 0.075), metal);
    vec3 railColor = style < 1.5 ? mix(wallColor, vec3(0.16, 0.2, 0.24), 0.55) : vec3(0.025, 0.03, 0.035);

    diffuseColor.rgb *= 1.0 - (style < 1.5 ? 0.3 : 0.12) * slabShade * (1.0 - glassVis);
    diffuseColor.rgb = mix(diffuseColor.rgb, railColor, railVis);
    diffuseColor.rgb = mix(diffuseColor.rgb, frameColor, frameVis);
    diffuseColor.rgb = mix(diffuseColor.rgb, glassColor, glassVis);
    roughnessFactor = mix(roughnessFactor, 0.12, glassVis);

    // 밤: 켜진 창 (사무실은 층·구역 단위, 상점은 대부분)
    float lit;
    vec3 lightColor;
    if (shop) {
      lit = step(h1, 0.8);
      lightColor = vec3(1.0, 0.78, 0.5) * 1.4;
    } else if (style > 3.5 && style < 4.5) {
      float zone = facadeHash(vec3(floor(c.x / 6.0), level, vWindowSeed + 5.0));
      lit = step(zone, uWindowShare * 0.9) * step(h1, 0.93);
      lightColor = vec3(0.82, 0.9, 1.0) * (0.85 + 0.3 * h2);
    } else {
      lit = step(h1, uWindowShare);
      lightColor = h3 < 0.55 ? vec3(1.0, 0.7, 0.4) : h3 < 0.87 ? vec3(1.0, 0.87, 0.68) : vec3(0.72, 0.82, 1.0);
      lightColor *= curtainK > 0.0 ? 0.6 : 0.7 + 0.5 * h2;
    }
    lightColor *= mix(0.75, 1.15, yl);  // 천장 조명 쪽이 밝다
    vec3 avgLight = (shop ? 0.8 : uWindowShare) * vec3(1.0, 0.82, 0.6) * 0.85;
    vec3 glow = mix(lit * lightColor, avgLight, far) * glassVis * uWindowLights;
    totalEmissiveRadiance += glow * 1.3;

    // 하늘 반사: 비스듬히 볼수록, 창 위쪽일수록 많이 비친다. 켜진 창은 덜 비친다
    float ndv = clamp(abs(dot(normal, normalize(-vViewPosition))), 0.0, 1.0);
    float fresnel = 0.12 + 0.88 * pow(1.0 - ndv, 4.0);
    float reflectAmount = reflectK * fresnel * mix(0.8, 1.2, yl) * (1.0 - 0.8 * lit * uWindowLights);
    totalEmissiveRadiance += uSkyColor * reflectAmount * glassVis;
  }
  if (kind > 2.5 && kind < 3.5 && vWall.y >= 0.0 && vWall.y < vFacade.y) {
    // 복도식 복도 띠 (ADR-0023): 난간 벽 위 트인 복도는 그늘, 안쪽 현관문·작은 창은 가까이서만
    float corOpen = facadePulse(vWall.y, ${f(CORRIDOR_SHAPE.rail)}, ${f(CORRIDOR_SHAPE.open)}, fw.y);
    float corDoor = facadeRect(vWall, ${vec4(CORRIDOR_SHAPE.door)}, fw) * (1.0 - far);
    float corPane = facadeRect(vWall, ${vec4(CORRIDOR_SHAPE.window)}, fw) * (1.0 - far);
    vec3 corInner = wallColor * 0.3;
    corInner = mix(corInner, vec3(0.2, 0.18, 0.17), corDoor * 0.55);
    corInner = mix(corInner, vec3(0.04, 0.06, 0.07), corPane * 0.65);
    float corCap = facadePulse(vWall.y, ${f(CORRIDOR_SHAPE.rail - 0.03)}, ${f(CORRIDOR_SHAPE.rail)}, fw.y);
    diffuseColor.rgb = mix(diffuseColor.rgb, wallColor * 1.06, corCap * 0.5);
    diffuseColor.rgb = mix(diffuseColor.rgb, corInner, corOpen);
    roughnessFactor = mix(roughnessFactor, 0.95, corOpen);
    // 밤: 복도 등은 대부분 켜져 있다
    float corLamp = facadeRect(vWall, ${vec4(CORRIDOR_SHAPE.lamp)}, fw);
    vec3 corLampColor = vec3(1.0, 0.93, 0.78);
    totalEmissiveRadiance += mix(corLamp * corLampColor * 1.6, corLampColor * 0.06, far) * uWindowLights;
  }
  if (kind > 4.5 && kind < 5.5 && vWall.y >= 0.0 && vWall.y < vFacade.y) {
    // 계단실 기둥 (ADR-0023): 발코니·복도 없이 민 벽, 층마다 가운데 작은 계단 창 (밤엔 계단 등이 켜진 연출)
    float stair = facadeSpan(vWall.x, ${f(CORE_WINDOW[0])}, ${f(CORE_WINDOW[2])}, fw.x) *
      facadePulse(vWall.y, ${f(CORE_WINDOW[1])}, ${f(CORE_WINDOW[3])}, fw.y);
    diffuseColor.rgb = mix(diffuseColor.rgb, vec3(0.05, 0.06, 0.065), stair);
    roughnessFactor = mix(roughnessFactor, 0.2, stair);
    totalEmissiveRadiance += vec3(1.0, 0.93, 0.78) * 0.8 * stair * uWindowLights;
  }
  if (kind > 3.5 && kind < 4.5) {
    // 현관 상자 (ADR-0023): 위 끝 지붕 판 띠, 출입문 면에는 가운데에 양여닫이 유리문 (안쪽 로비는 어둡고 밤엔 불이 켜진 연출)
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
      totalEmissiveRadiance += uSkyColor * 0.5 * (0.12 + 0.88 * pow(1.0 - doorNdv, 4.0)) * doorGlass * (1.0 - uWindowLights);
      totalEmissiveRadiance += vec3(1.0, 0.88, 0.7) * 0.9 * doorGlass * uWindowLights;
    }
  }
  // 측벽 동 번호 (출처 이름의 번호)
  float nd = vLabel >= 999.5 ? 4.0 : vLabel >= 99.5 ? 3.0 : vLabel >= 9.5 ? 2.0 : 1.0;
  float labelW = ${f(LABEL_HEIGHT_FLOORS * LABEL_DIGIT_ASPECT)};
  vec2 t = vec2(vWall.x / labelW + 0.5 * nd, (vWall.y - (vFacade.y - ${f(LABEL_TOP_GAP_FLOORS + LABEL_HEIGHT_FLOORS)})) / ${f(LABEL_HEIGHT_FLOORS)});
  float place = clamp(floor(t.x), 0.0, nd - 1.0);
  float k = nd - 1.0 - place;
  float scale = k < 0.5 ? 1.0 : k < 1.5 ? 10.0 : k < 2.5 ? 100.0 : 1000.0;
  float digit = mod(floor(vLabel / scale + 0.001), 10.0);
  vec2 gradScale = vec2(0.1 / labelW, 1.0 / ${f(LABEL_HEIGHT_FLOORS)});
  float ink = textureGrad(uDigits, vec2((digit + fract(t.x)) * 0.1, t.y), dx * gradScale, dy * gradScale).a;
  if (kind > 1.5 && vLabel > 0.5 && t.x >= 0.0 && t.x < nd && t.y >= 0.0 && t.y < 1.0) {
    diffuseColor.rgb = mix(diffuseColor.rgb, vec3(0.03, 0.035, 0.045), ink * 0.92);
  }
}
`;

function inject(source: string, chunk: string, code: string): string {
  const include = `#include <${chunk}>`;
  if (!source.includes(include)) throw new Error(`건물 창 셰이더: ${include} 를 찾지 못했습니다`);
  return source.replace(include, `${include}\n${code}`);
}

/** 셰이더 원문에 창 코드를 넣는다 (onBeforeCompile). 시험에서 three 셰이더 원문으로 확인한다 */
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

/** 창 속성이 있는 건물 메시인지 */
export const hasFacade = (geometry: BufferGeometry): boolean => !!geometry.getAttribute(FACADE_ATTRIBUTE);

/** 건물 재질에 창 셰이더를 붙인다. 같은 재질은 한 번만. 셰이더는 모든 타일이 함께 쓴다 */
export function applyFacade(material: Material, uniforms: FacadeUniforms): void {
  const m = material as MeshStandardMaterial;
  if (!m.isMeshStandardMaterial || m.userData.facade) return;
  m.userData.facade = true;
  m.onBeforeCompile = (shader) => patchFacadeShader(shader, uniforms);
  m.customProgramCacheKey = () => 'facade-v5';
  m.needsUpdate = true;
}

/** 숫자 0~9 를 가로로 늘어놓은 그림 (알파 = 글자). 문서(canvas)가 없는 환경이면 null */
export function createDigitAtlas(): CanvasTexture | null {
  if (typeof document === 'undefined') return null;
  const cellW = 96;
  const cellH = 128;
  const canvas = document.createElement('canvas');
  canvas.width = cellW * 10;
  canvas.height = cellH;
  const ctx = canvas.getContext('2d');
  if (!ctx) return null;
  ctx.fillStyle = '#fff';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.font = 'bold 118px "Pretendard", "Noto Sans KR", "Malgun Gothic", "Apple SD Gothic Neo", Arial, sans-serif';
  for (let d = 0; d < 10; d++) ctx.fillText(String(d), cellW * (d + 0.5), cellH * 0.54, cellW * 0.86);
  const texture = new CanvasTexture(canvas);
  texture.colorSpace = NoColorSpace;
  texture.minFilter = LinearMipmapLinearFilter;
  texture.anisotropy = 8;
  return texture;
}
