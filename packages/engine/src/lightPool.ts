import { AdditiveBlending, MeshBasicMaterial } from 'three';
import type { MeshBasicMaterialParameters, WebGLProgramParametersWithUniforms } from 'three';

/**
 * 가로등·보안등 아래 지면의 빛 원판 (ADR-0016 6번). 파이프라인은 원판 정점 알파에 밝기가 아니라 '가운데에서 떨어진 정도'
 * 1 − r 을 넣는다(r: 가운데 0 ~ 가장자리 1, 삼각형 안에서 선형 보간). 밝기 곡선은 여기서 화소마다 계산한다.
 *
 * - 지면 조도는 등 바로 아래가 가장 밝고 cos³θ 로 줄어든다(점광원, tanθ = 거리 ÷ 등 높이) — 가운데가 뾰족하지 않고 둥글다.
 * - 가장자리 쪽은 기울기까지 0 이 되게 부드럽게 줄여, 원판 테두리가 보이지 않는다.
 * - 더하기 혼합으로 그리고 8비트 화면의 띠 무늬를 디더링으로 감춘다.
 *
 * 세기·범위는 화면 연출을 위한 가정값이다(등마다 실제 광도·배광 자료는 없음).
 */

/**
 * cos³θ 의 tanθ = r × POOL_REACH. 실제 비율(원판 반지름 ÷ 등 높이)은 가로등 18 m ÷ 10 m, 보안등 10 m ÷ 6 m 로 1.7~1.8 이지만,
 * 조금 작게 잡아 빛이 고르게 퍼지게 했다 — 크면 지도에서 등 아래가 점처럼 줄지어 보인다(화면에서 맞춘 값).
 */
export const POOL_REACH = 1.4;
/** 이 반지름 비율부터 가장자리까지 부드럽게 0 으로 줄인다 */
export const POOL_FADE_START = 0.5;
/** 등 바로 아래의 세기 (원판 색에 곱함) */
export const POOL_PEAK = 0.2;

const smoothstep = (a: number, b: number, x: number): number => {
  const t = Math.min(1, Math.max(0, (x - a) / (b - a)));
  return t * t * (3 - 2 * t);
};

/** 반지름 비율 r(0 가운데 ~ 1 가장자리)의 밝기 0~1 — 셰이더와 같은 식. 시험용 */
export function lightPoolProfile(r: number): number {
  const k = Math.min(1, Math.max(0, r)) * POOL_REACH;
  return Math.pow(1 + k * k, -1.5) * (1 - smoothstep(POOL_FADE_START, 1, r));
}

const f = (x: number) => x.toFixed(4);

const FRAGMENT_BODY = /* glsl */ `
#ifdef USE_COLOR_ALPHA
{
  float poolR = clamp(1.0 - vColor.a, 0.0, 1.0);
  float poolK = poolR * ${f(POOL_REACH)};
  float poolLight = pow(1.0 + poolK * poolK, -1.5) * (1.0 - smoothstep(${f(POOL_FADE_START)}, 1.0, poolR));
  diffuseColor.a = opacity * ${f(POOL_PEAK)} * poolLight;
}
#endif
`;

/** 기본 재질 셰이더에 밝기 곡선을 넣는다 (onBeforeCompile). 시험에서 three 셰이더 원문으로 확인한다 */
export function patchLightPoolShader(shader: Pick<WebGLProgramParametersWithUniforms, 'fragmentShader'>): void {
  const include = '#include <color_fragment>';
  if (!shader.fragmentShader.includes(include)) throw new Error(`빛 원판 셰이더: ${include} 를 찾지 못했습니다`);
  shader.fragmentShader = shader.fragmentShader.replace(include, `${include}\n${FRAGMENT_BODY}`);
}

/** 빛 원판 재질: 지면 위에 더해 그리는 빛 (깊이는 쓰지 않음) */
export function createLightPoolMaterial(extra: MeshBasicMaterialParameters = {}): MeshBasicMaterial {
  const m = new MeshBasicMaterial({
    vertexColors: true, transparent: true, depthWrite: false, toneMapped: false,
    // 미리 알파를 곱해 (1, 1) 로 더한다 — 디더링이 더해지는 빛에 그대로 실린다
    blending: AdditiveBlending, premultipliedAlpha: true, dithering: true,
    ...extra,
  });
  m.onBeforeCompile = (shader) => patchLightPoolShader(shader);
  m.customProgramCacheKey = () => 'light-pool-v1';
  return m;
}
