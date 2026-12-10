import { describe, expect, it } from 'vitest';
import { BufferGeometry, Mesh, MeshStandardMaterial } from 'three';
import { applyWallSigns, createWallSignTexture, isWallSigns, SIGN_FONTS, SIGN_MAX_CANVAS_H, SIGN_ROW_H, SIGN_ROW_W, signInkRect, signRowHeight } from './wallSigns';

const extras = {
  kind: 'wallSigns',
  basis: 'estimated',
  source: 'vworld-3d-lod4-viewer',
  signs: [
    { text: '펜테리움', color: '#3c3c3c', font: 'sans' },
    { text: '1101', color: '#6a6a6a', font: 'serif' },
  ],
};

describe('벽 글자 (ADR-0023)', () => {
  it('노드 extras 형식을 확인한다', () => {
    expect(isWallSigns(extras)).toBe(true);
    expect(isWallSigns({ ...extras, kind: 'buildings' })).toBe(false);
    expect(isWallSigns({ ...extras, signs: [{ text: '금강', color: 'red', font: 'sans' }] })).toBe(false);
    expect(isWallSigns({ ...extras, signs: [{ text: '금강', color: '#4a4a4a', font: 'cursive' }] })).toBe(false);
    expect(isWallSigns({ ...extras, signs: [{ text: '', color: '#4a4a4a', font: 'sans' }] })).toBe(false);
    expect(Object.keys(SIGN_FONTS).sort()).toEqual(['sans', 'serif']);
  });

  it('줄 칸은 UV 줄(i/n ~ (i+1)/n) 안에 있고 그림 높이 한도를 넘지 않는다', () => {
    for (const n of [1, 2, 15, 40]) {
      const h = signRowHeight(n);
      expect(h * n).toBeLessThanOrEqual(Math.max(SIGN_MAX_CANVAS_H, 16 * n));
      for (const i of [0, n - 1]) {
        const [x, y, w, rh] = signInkRect(i, n);
        expect(x).toBeGreaterThan(0);
        expect(x + w).toBeLessThan(SIGN_ROW_W);
        expect(y / (h * n)).toBeGreaterThan(i / n);
        expect((y + rh) / (h * n)).toBeLessThan((i + 1) / n);
      }
    }
    expect(signRowHeight(2)).toBe(SIGN_ROW_H);
  });

  it('문서가 없으면 그림 없이 숨긴 재질로 바꾸고, 누를 수 없게 한다', () => {
    expect(createWallSignTexture(extras.signs as never)).toBeNull();
    const mesh = new Mesh(new BufferGeometry(), new MeshStandardMaterial());
    mesh.userData = extras;
    expect(applyWallSigns(mesh)).toBe(true);
    const m = mesh.material as MeshStandardMaterial;
    expect(m.userData.wallSigns).toBe(true);
    expect(m.visible).toBe(false);
    expect(mesh.castShadow).toBe(false);
    const other = new Mesh(new BufferGeometry(), new MeshStandardMaterial());
    other.userData = { kind: 'buildings' };
    expect(applyWallSigns(other)).toBe(false);
  });
});
