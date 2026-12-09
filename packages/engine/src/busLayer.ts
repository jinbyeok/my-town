import { BoxGeometry, Group, Mesh, MeshStandardMaterial, Vector3, type Raycaster } from 'three';
import { CSS2DObject } from 'three/examples/jsm/renderers/CSS2DRenderer.js';
import { busColor, type BusColor, type BusTrack } from './buses';

/**
 * 실시간 버스 그리기 (ADR-0021). 버스 모양·치수·차로 위치는 자료가 없어 가정한 값이다.
 * - 모양: 길이 11 m · 너비 2.5 m · 높이 3.1 m 상자 (시내버스 일반 치수), 앞 유리로 진행 방향을 보인다.
 * - 색: 노선 유형 구분 색 (busColor) — 실제 차량 도장과 다를 수 있다.
 * - 위치: 받은 위치(도로 중심 쪽 맵매칭 좌표)에서 진행 방향 오른쪽으로 LANE_OFFSET_M 옮긴다(우측 통행).
 * - 높이: 불러온 지형 타일에 수직으로 쏘아 맞춘다. 지형이 없는 곳(제작하지 않은 지역)의 버스는 그리지 않는다.
 */

export const BUS_SIZE = { length: 11, width: 2.5, height: 3.1 };
export const LANE_OFFSET_M = 1.8;
const CLEARANCE = 0.35;
/** 이름표를 보이는 카메라 거리 (m) */
const LABEL_DISTANCE = 1800;
/** 한 화면에서 지면 높이를 다시 재는 버스 수 (나머지는 다음 화면에) */
const GROUND_SAMPLES_PER_FRAME = 8;

const COLORS: Record<BusColor, string> = {
  red: '#d2382f', blue: '#2a62c9', green: '#2f9a58', yellow: '#e3ac17', purple: '#7a4fd6', gray: '#7b8490',
};

interface BusMesh {
  root: Group;
  body: Mesh;
  color: BusColor;
  label: CSS2DObject;
  labelEl: HTMLDivElement;
  /** 지면 높이 (장면 y) 와 그 높이를 잰 자리 */
  groundY: number | null;
  sampled: [number, number] | null;
  sampledAt: number;
}

/** (장면 x, 장면 z) → 지면 높이(장면 y). 지형이 없으면 null */
export type GroundFn = (x: number, z: number) => number | null;

export class BusLayer {
  readonly group = new Group();
  private readonly meshes = new Map<string, BusMesh>();
  private readonly bodyGeometry = new BoxGeometry(BUS_SIZE.length, BUS_SIZE.height - CLEARANCE, BUS_SIZE.width);
  private readonly bandGeometry = new BoxGeometry(BUS_SIZE.length - 0.8, 0.95, BUS_SIZE.width + 0.04);
  private readonly frontGeometry = new BoxGeometry(0.06, 1.5, BUS_SIZE.width - 0.3);
  private readonly materials = new Map<BusColor, MeshStandardMaterial>();
  private readonly glass = new MeshStandardMaterial({ color: '#25303b', roughness: 0.25, metalness: 0.1 });
  private readonly selectedMaterial = new MeshStandardMaterial({ color: '#ffaa3c', roughness: 0.5, emissive: '#5a3000' });
  private selected: string | null = null;
  private sampleCursor = 0;

  constructor(private readonly ground: GroundFn, private readonly origin: () => [number, number, number]) {
    this.group.name = 'live-buses';
  }

  private material(color: BusColor): MeshStandardMaterial {
    let m = this.materials.get(color);
    if (!m) {
      m = new MeshStandardMaterial({ color: COLORS[color], roughness: 0.55 });
      this.materials.set(color, m);
    }
    return m;
  }

  private create(t: BusTrack): BusMesh {
    const color = busColor(t.route, t.vehicle.routeType);
    const root = new Group();
    root.userData.busKey = t.key;
    const body = new Mesh(this.bodyGeometry, this.material(color));
    body.position.y = CLEARANCE + (BUS_SIZE.height - CLEARANCE) / 2;
    const band = new Mesh(this.bandGeometry, this.glass);
    band.position.set(-0.2, 2.15, 0);
    const front = new Mesh(this.frontGeometry, this.glass);
    front.position.set(BUS_SIZE.length / 2 + 0.02, 1.85, 0);
    for (const m of [body, band, front]) {
      m.castShadow = true;
      m.receiveShadow = true;
      m.userData.busKey = t.key;
      root.add(m);
    }
    const labelEl = document.createElement('div');
    labelEl.className = `map-bus-label bus-${color}`;
    const label = new CSS2DObject(labelEl);
    label.position.set(0, BUS_SIZE.height + 1.6, 0);
    root.add(label);
    root.visible = false;
    this.group.add(root);
    const mesh: BusMesh = { root, body, color, label, labelEl, groundY: null, sampled: null, sampledAt: -Infinity };
    this.meshes.set(t.key, mesh);
    return mesh;
  }

  /** 계산한 위치로 버스를 옮긴다. now: performance.now() ms, camera: 장면 좌표 카메라 위치 */
  sync(tracks: BusTrack[], now: number, camera: Vector3): void {
    const keep = new Set(tracks.map((t) => t.key));
    for (const [key, m] of this.meshes) {
      if (keep.has(key)) continue;
      this.group.remove(m.root);
      m.labelEl.remove();
      this.meshes.delete(key);
      if (this.selected === key) this.selected = null;
    }
    const [ox, oy, oz] = this.origin();
    let budget = GROUND_SAMPLES_PER_FRAME;
    const n = tracks.length;
    for (let k = 0; k < n; k++) {
      // 지면 재기는 화면마다 몇 대씩 돌아가며 (버스가 많아도 화면이 느려지지 않게)
      const t = tracks[(k + this.sampleCursor) % n]!;
      const m = this.meshes.get(t.key) ?? this.create(t);
      const color = busColor(t.route, t.vehicle.routeType);
      if (color !== m.color) {
        m.color = color;
        m.labelEl.className = `map-bus-label bus-${color}`;
      }
      m.body.material = t.key === this.selected ? this.selectedMaterial : this.material(color);
      const name = t.route.routeName || t.vehicle.routeName || '';
      if (m.labelEl.textContent !== name) m.labelEl.textContent = name;

      let e = t.x - ox;
      let nn = t.y - oy;
      if (t.heading !== null) {
        e += Math.sin(t.heading) * LANE_OFFSET_M;
        nn -= Math.cos(t.heading) * LANE_OFFSET_M;
      }
      const sx = e;
      const sz = -nn;
      const moved = m.sampled ? Math.hypot(sx - m.sampled[0], sz - m.sampled[1]) : Infinity;
      if (budget > 0 && (moved > 3 || now - m.sampledAt > 2000)) {
        budget -= 1;
        const y = this.ground(sx, sz);
        m.sampledAt = now;
        if (y !== null) {
          m.sampled = [sx, sz];
          m.groundY = m.groundY === null || moved > 50 ? y : m.groundY + (y - m.groundY) * 0.5;
        } else if (moved > 3) {
          m.groundY = null; // 지형이 없는 곳으로 나갔다
          m.sampled = [sx, sz];
        }
      }
      if (m.groundY === null) {
        m.root.visible = false;
        continue;
      }
      m.root.visible = true;
      m.root.position.set(sx, m.groundY - oz, sz);
      m.root.rotation.y = t.heading ?? 0;
      m.label.visible = camera.distanceTo(m.root.position) < LABEL_DISTANCE;
    }
    this.sampleCursor = n ? (this.sampleCursor + GROUND_SAMPLES_PER_FRAME) % n : 0;
  }

  /** 맞은 버스와 거리 */
  pick(raycaster: Raycaster): { key: string; distance: number } | null {
    const visible = [...this.meshes.values()].filter((m) => m.root.visible).map((m) => m.root);
    const hit = raycaster.intersectObjects(visible, true).find((h) => typeof h.object.userData.busKey === 'string');
    return hit ? { key: hit.object.userData.busKey as string, distance: hit.distance } : null;
  }

  setSelected(key: string | null): void {
    this.selected = key;
  }

  get count(): number {
    return [...this.meshes.values()].filter((m) => m.root.visible).length;
  }

  dispose(): void {
    for (const m of this.meshes.values()) m.labelEl.remove();
    this.meshes.clear();
    this.group.clear();
    for (const g of [this.bodyGeometry, this.bandGeometry, this.frontGeometry]) g.dispose();
    for (const m of [...this.materials.values(), this.glass, this.selectedMaterial]) m.dispose();
  }
}
