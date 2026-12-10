import { CanvasTexture, Mesh, SRGBColorSpace, Sprite, SpriteMaterial, Vector3, type Object3D, type PerspectiveCamera } from 'three';
import type { FacilityInfo } from '@my-town/schema';
import { FEATURE_ID_ATTRIBUTE, isFacilityTable } from './picking';

/**
 * 버스 정류소 표시 (ADR-0020 결정 5). 근경 타일의 정류소 표지 위에 화면에서 크기가 일정한 버스 기호를 띄운다.
 * 표지 모형은 지도 축척 그대로라 몇백 m만 떨어져도 점보다 작으므로, 정류소를 한눈에 찾게 하는 지도 기호다.
 * - 자리: 그 정류소 표지 정점의 가로 가운데, 가장 높은 곳에서 LIFT_M 위 (모형에서 계산, 새 자료 없음).
 * - 기호는 그 근경 타일이 보일 때만 있다. 중간 단계·원경 타일에는 정류소가 없다 (ADR-0014 7번).
 * - 누르면 표지를 누른 것과 같이 그 정류소를 고른다.
 * 크기·색은 지도 표현을 위해 정한 값이다 (실제 시설과 관계없음).
 */

/** 가까이(MARKER_NEAR_M 안)에서 기호 높이 (CSS px) */
export const MARKER_PX = 34;
/** 멀리(MARKER_FAR_M 밖)에서 기호 높이 (CSS px) */
export const MARKER_MIN_PX = 22;
export const MARKER_NEAR_M = 300;
export const MARKER_FAR_M = 1500;
/** 카메라에서 이보다 먼 기호는 숨긴다 (m) */
export const MARKER_MAX_DISTANCE_M = 3000;
/** 표지 꼭대기 위로 띄우는 높이 (m) */
export const LIFT_M = 0.4;
/** 표지판과 같은 청색 (pipeline busstops.py SIGN_COLOR) */
export const MARKER_COLOR = '#1969c8';
const SELECTED_COLOR = '#ffaa3c';
const ICON_W = 96;
const ICON_H = 120;

export interface StopAnchor {
  featureId: number;
  info: FacilityInfo;
  /** 메시 좌표 (glTF: x=동, y=위, z=-북) */
  position: [number, number, number];
}

interface AttributeLike {
  count: number;
  getX(i: number): number;
  getY(i: number): number;
  getZ(i: number): number;
}

/** three.js 메시 모양 중 기호 자리 계산에 필요한 부분 (시험에서 가짜 객체를 쓰기 위함) */
export interface StopMeshLike {
  userData: Record<string, unknown>;
  geometry?: { getAttribute(name: string): AttributeLike | undefined };
}

/** 시설 메시에서 버스 정류소마다 기호를 달 자리. feature ID 순 */
export function busStopAnchors(mesh: StopMeshLike): StopAnchor[] {
  if (!isFacilityTable(mesh.userData)) return [];
  const features = mesh.userData.features;
  if (!features.some((f) => f.kind === 'busStop')) return [];
  const pos = mesh.geometry?.getAttribute('position');
  const fid = mesh.geometry?.getAttribute(FEATURE_ID_ATTRIBUTE);
  if (!pos || !fid) return [];
  // 정류소별 [x 최소, x 최대, 가장 높은 y, z 최소, z 최대]
  const box = new Map<number, [number, number, number, number, number]>();
  for (let i = 0; i < fid.count; i++) {
    const id = Math.round(fid.getX(i));
    if (features[id]?.kind !== 'busStop') continue;
    const x = pos.getX(i);
    const y = pos.getY(i);
    const z = pos.getZ(i);
    const b = box.get(id);
    if (!b) box.set(id, [x, x, y, z, z]);
    else {
      b[0] = Math.min(b[0], x);
      b[1] = Math.max(b[1], x);
      b[2] = Math.max(b[2], y);
      b[3] = Math.min(b[3], z);
      b[4] = Math.max(b[4], z);
    }
  }
  return [...box.entries()]
    .sort((a, b) => a[0] - b[0])
    .map(([featureId, b]) => ({
      featureId,
      info: features[featureId]!,
      position: [(b[0] + b[1]) / 2, b[2] + LIFT_M, (b[3] + b[4]) / 2],
    }));
}

/** 카메라 거리(m) → 기호 높이(CSS px). 가까우면 크게, 멀면 조금 작게 */
export function markerPx(distanceM: number): number {
  const t = Math.min(1, Math.max(0, (distanceM - MARKER_NEAR_M) / (MARKER_FAR_M - MARKER_NEAR_M)));
  return MARKER_PX + (MARKER_MIN_PX - MARKER_PX) * t;
}

/**
 * 크기를 줄이지 않는(sizeAttenuation=false) 스프라이트의 scale: 화면 높이 viewportPx 에서 px 만큼 보이게.
 * three 는 이 스프라이트를 scale × (카메라까지 깊이) 크기로 그리므로 화면 높이 = scale / tan(fov/2) × viewportPx/2.
 */
export function spriteScale(px: number, fovDeg: number, viewportPx: number): number {
  return (px * 2 * Math.tan((fovDeg * Math.PI) / 360)) / Math.max(1, viewportPx);
}

/** 청색 둥근 네모에 흰 버스 앞모습, 아래로 꼭짓점 (캔버스 96 × 120) */
function drawIcon(fill: string): HTMLCanvasElement {
  const c = document.createElement('canvas');
  c.width = ICON_W;
  c.height = ICON_H;
  const g = c.getContext('2d');
  if (!g) return c;
  g.lineJoin = 'round';
  // 바탕과 아래 꼭짓점 (흰 테두리로 지면·건물 위에서도 떨어져 보이게)
  g.beginPath();
  g.roundRect(6, 6, 84, 84, 20);
  g.moveTo(34, 88);
  g.lineTo(48, 114);
  g.lineTo(62, 88);
  g.closePath();
  g.fillStyle = fill;
  g.strokeStyle = '#ffffff';
  g.lineWidth = 6;
  g.stroke();
  g.fill();
  // 버스 앞모습: 차체, 바퀴 (흰색) / 앞 유리, 전조등 (바탕색)
  g.fillStyle = '#ffffff';
  g.beginPath();
  g.roundRect(25, 20, 46, 50, 8);
  g.fill();
  g.fillRect(29, 66, 10, 11);
  g.fillRect(57, 66, 10, 11);
  g.fillStyle = fill;
  g.beginPath();
  g.roundRect(30, 26, 36, 20, 3);
  g.fill();
  g.beginPath();
  g.arc(35, 58, 4, 0, Math.PI * 2);
  g.arc(61, 58, 4, 0, Math.PI * 2);
  g.fill();
  return c;
}

function iconMaterial(fill: string): SpriteMaterial {
  const map = new CanvasTexture(drawIcon(fill));
  map.colorSpace = SRGBColorSpace;
  // 깊이 검사는 한다 (건물 뒤의 정류소는 가려진다). 안개는 받지 않는다 (멀리서도 같은 색)
  return new SpriteMaterial({ map, sizeAttenuation: false, transparent: true, depthWrite: false, fog: false });
}

const MARKER_KEY = 'busStopMarker';

/** 불러온 타일의 버스 정류소 기호들 (MapView 가 타일을 불러오고 버릴 때 붙이고 뗀다) */
export class BusStopMarkers {
  private readonly sprites = new Set<Sprite>();
  private material: SpriteMaterial | null = null;
  private selectedMaterial: SpriteMaterial | null = null;
  private selected: Sprite | null = null;
  private readonly tmp = new Vector3();

  /** makeMaterial: 기호 재질을 만드는 함수 (시험에서 캔버스 없이 쓰기 위함) */
  constructor(private readonly makeMaterial: (fill: string) => SpriteMaterial = iconMaterial) {}

  get count(): number {
    return this.sprites.size;
  }

  /** 타일 장면의 시설 메시에서 정류소를 찾아 기호를 단다. 기호는 그 메시의 자식이라 타일과 함께 보이고 사라진다 */
  attach(scene: Object3D): number {
    const meshes: Mesh[] = [];
    scene.traverse((node) => {
      if (node instanceof Mesh && isFacilityTable(node.userData)) meshes.push(node);
    });
    let n = 0;
    for (const mesh of meshes) {
      for (const a of busStopAnchors(mesh)) {
        this.material ??= this.makeMaterial(MARKER_COLOR);
        const s = new Sprite(this.material);
        s.name = 'bus-stop-marker';
        s.center.set(0.5, 0); // 아래 꼭짓점이 자리에 오게
        s.position.set(...a.position);
        s.userData[MARKER_KEY] = a.featureId;
        mesh.add(s);
        this.sprites.add(s);
        n++;
      }
    }
    return n;
  }

  /** 버리는 타일 장면의 기호를 뗀다 (스프라이트 재질은 모든 기호가 함께 쓰므로 여기서 버리지 않는다) */
  detach(scene: Object3D): void {
    scene.traverse((node) => {
      if (!(node instanceof Sprite) || !this.sprites.delete(node)) return;
      if (node === this.selected) this.selected = null;
    });
  }

  /** 화면마다: 카메라 거리에 맞춰 크기를 정하고, 너무 먼 기호는 숨긴다. viewportPx: 화면 높이 (CSS px) */
  update(camera: PerspectiveCamera, viewportPx: number): void {
    const k = spriteScale(1, camera.fov, viewportPx) / camera.zoom;
    for (const s of this.sprites) {
      const d = camera.position.distanceTo(s.getWorldPosition(this.tmp));
      s.visible = d <= MARKER_MAX_DISTANCE_M;
      const h = markerPx(d) * k;
      s.scale.set((h * ICON_W) / ICON_H, h, 1);
    }
  }

  /** 맞은 객체가 보이는 정류소 기호면 그 정류소 (표지 메시와 feature ID) */
  target(obj: Object3D): { mesh: Mesh; featureId: number; info: FacilityInfo } | null {
    if (!(obj instanceof Sprite) || !obj.visible || !this.sprites.has(obj)) return null;
    const mesh = obj.parent;
    const featureId = obj.userData[MARKER_KEY] as number;
    if (!(mesh instanceof Mesh) || !isFacilityTable(mesh.userData)) return null;
    const info = mesh.userData.features[featureId];
    return info ? { mesh, featureId, info } : null;
  }

  /** 고른 정류소의 기호를 강조한다. 정류소가 아니거나 null 이면 강조를 푼다 */
  select(mesh: Object3D | null, featureId = -1): void {
    if (this.selected && this.material) this.selected.material = this.material;
    this.selected = null;
    if (!mesh) return;
    const s = mesh.children.find((c): c is Sprite => c instanceof Sprite && c.userData[MARKER_KEY] === featureId);
    if (!s) return;
    this.selectedMaterial ??= this.makeMaterial(SELECTED_COLOR);
    s.material = this.selectedMaterial;
    this.selected = s;
  }

  dispose(): void {
    for (const m of [this.material, this.selectedMaterial]) {
      m?.map?.dispose();
      m?.dispose();
    }
    this.sprites.clear();
    this.selected = null;
  }
}
