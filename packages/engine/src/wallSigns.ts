import {
  CanvasTexture,
  LinearMipmapLinearFilter,
  MeshStandardMaterial,
  SRGBColorSpace,
  type Material,
  type Mesh,
} from 'three';
import type { WallSignsExtras, WallSignText } from '@my-town/schema';

/**
 * 건물 벽 글자 (ADR-0023). 근경 타일의 wallSigns 노드는 벽 앞에 뜬 글자 사각형과 글자 목록(extras.signs)만 담는다.
 * 여기서 글자 목록을 글꼴로 그린 그림(한 줄에 글자 하나)을 만들어 붙인다. 사각형 UV: u 는 왼쪽 0 → 오른쪽 1,
 * v 는 i 번째 줄의 위 i/n → 아래 (i+1)/n (그림 위쪽이 v = 0, pipeline wallsigns.signs_primitive).
 * - 사각형은 관찰한 글자 먹 상자 크기라, 글자를 줄 칸에 꽉 차게 늘여 그린다(가로·세로 비율은 관찰값을 따른다).
 * - 글꼴은 비슷한 갈래(고딕·명조)를 고른 것이고, 상표 글꼴·그림은 쓰지 않는다.
 * - 누를 수 없다(뒤의 건물을 고른다). 그림자를 드리우지 않는다.
 */

/** 글자 한 줄 그림 크기 (px) */
export const SIGN_ROW_W = 1024;
export const SIGN_ROW_H = 192;
/** 그림 높이 한도 (px). 줄이 많으면 줄 높이를 줄인다 */
export const SIGN_MAX_CANVAS_H = 4096;
/** 줄 칸 안 여백 비율 (밉맵이 이웃 줄로 번지지 않게) */
export const SIGN_PAD = 0.03;
/** 글꼴 갈래 (pipeline wallsigns.FONTS) */
export const SIGN_FONTS: Record<WallSignText['font'], { weight: string; family: string }> = {
  sans: { weight: 'bold', family: '"Pretendard", "Noto Sans KR", "Malgun Gothic", "Apple SD Gothic Neo", sans-serif' },
  serif: { weight: 'normal', family: '"Noto Serif KR", "Nanum Myeongjo", "Batang", "AppleMyungjo", "Times New Roman", serif' },
};

const COLOR = /^#[0-9a-f]{6}$/;

/** 노드 extras 가 벽 글자 목록인지 (형식이 틀리면 그리지 않는다) */
export function isWallSigns(userData: Record<string, unknown>): userData is WallSignsExtras & Record<string, unknown> {
  if (userData.kind !== 'wallSigns' || !Array.isArray(userData.signs)) return false;
  return userData.signs.every((s: unknown) => {
    const v = s as Partial<WallSignText> | null;
    return !!v && typeof v.text === 'string' && v.text.length > 0 && typeof v.color === 'string' && COLOR.test(v.color)
      && (v.font === 'sans' || v.font === 'serif');
  });
}

/** n 줄짜리 그림에서 줄 높이 (px) */
export function signRowHeight(n: number): number {
  return Math.max(16, Math.min(SIGN_ROW_H, Math.floor(SIGN_MAX_CANVAS_H / Math.max(1, n))));
}

/** i 번째 줄에 글자 먹 상자를 넣을 칸 (px): 여백을 뺀 [x, y, 폭, 높이] */
export function signInkRect(i: number, n: number): [number, number, number, number] {
  const h = signRowHeight(n);
  const padX = SIGN_ROW_W * SIGN_PAD;
  const padY = h * SIGN_PAD;
  return [padX, i * h + padY, SIGN_ROW_W - 2 * padX, h - 2 * padY];
}

/** 글자 목록 그림. 문서(canvas)가 없는 환경이면 null */
export function createWallSignTexture(signs: WallSignText[]): CanvasTexture | null {
  if (typeof document === 'undefined' || signs.length === 0) return null;
  const n = signs.length;
  const rowH = signRowHeight(n);
  const canvas = document.createElement('canvas');
  canvas.width = SIGN_ROW_W;
  canvas.height = rowH * n;
  const ctx = canvas.getContext('2d');
  if (!ctx) return null;
  ctx.textAlign = 'left';
  ctx.textBaseline = 'alphabetic';
  signs.forEach((s, i) => {
    const font = SIGN_FONTS[s.font];
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.font = `${font.weight} ${rowH}px ${font.family}`;
    const m = ctx.measureText(s.text);
    const left = m.actualBoundingBoxLeft;
    const inkW = left + m.actualBoundingBoxRight;
    const inkH = m.actualBoundingBoxAscent + m.actualBoundingBoxDescent;
    if (!(inkW > 0 && inkH > 0)) return;
    const [x, y, w, h] = signInkRect(i, n);
    const sx = w / inkW;
    const sy = h / inkH;
    // 글자 먹 상자를 줄 칸에 꽉 차게 (관찰한 글자 상자 = 사각형 크기)
    ctx.setTransform(sx, 0, 0, sy, x + left * sx, y + m.actualBoundingBoxAscent * sy);
    ctx.fillStyle = s.color;
    ctx.fillText(s.text, 0, 0);
  });
  const texture = new CanvasTexture(canvas);
  texture.flipY = false; // 그림 위쪽이 v = 0 (glTF UV 와 같게)
  texture.colorSpace = SRGBColorSpace;
  texture.minFilter = LinearMipmapLinearFilter;
  texture.anisotropy = 8;
  return texture;
}

/** 벽 글자 노드면 글자 그림 재질로 바꾸고 true. 아니면 그대로 두고 false */
export function applyWallSigns(mesh: Mesh): boolean {
  if (!isWallSigns(mesh.userData)) return false;
  for (const old of [mesh.material].flat() as Material[]) old.dispose();
  const map = createWallSignTexture(mesh.userData.signs);
  const m = new MeshStandardMaterial({
    map,
    transparent: true,
    alphaTest: 0.2,
    depthWrite: false,
    polygonOffset: true,
    polygonOffsetFactor: -2,
    polygonOffsetUnits: -2,
    roughness: 0.9,
    metalness: 0,
  });
  m.userData.wallSigns = true;
  m.visible = map !== null;
  mesh.material = m;
  mesh.castShadow = false;
  mesh.receiveShadow = true;
  mesh.renderOrder = 1;
  mesh.raycast = () => {};
  return true;
}

/** 타일을 내릴 때 글자 그림과 재질을 버린다 */
export function disposeWallSigns(material: Material): void {
  if (!material.userData.wallSigns) return;
  (material as MeshStandardMaterial).map?.dispose();
  material.dispose();
}
