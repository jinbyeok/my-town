import { describe, expect, it } from 'vitest';
import { BufferAttribute, BufferGeometry, Group, Mesh, PerspectiveCamera, Sprite, SpriteMaterial } from 'three';
import { SCHEMA_VERSION, type FacilityInfo } from '@my-town/schema';
import {
  BusStopMarkers,
  LIFT_M,
  MARKER_MAX_DISTANCE_M,
  MARKER_MIN_PX,
  MARKER_PX,
  busStopAnchors,
  markerPx,
  spriteScale,
} from './busStopMarkers';
import { FEATURE_ID_ATTRIBUTE } from './picking';

const facility = (id: string, kind: FacilityInfo['kind']): FacilityInfo => ({
  id,
  kind,
  name: { value: id, basis: 'source' },
  detail: { value: '시험', basis: 'source' },
  heightM: { value: 3, basis: 'estimated' },
  headingDeg: { value: 0, basis: 'estimated' },
  postId: { value: null, basis: 'missing' },
});

/** 시설 메시: 신호등(0) 하나와 정류소(1, 2) 둘. 정점은 glTF 좌표 (x=동, y=위, z=-북) */
function facilitiesMesh(): Mesh {
  const verts: [number, number, number, number][] = [
    [0, 0, 0, 0], [0, 6, 0, 0], // 신호등
    [10, 0, -20, 1], [10.9, 3, -20.1, 1], [10.1, 2, -19.9, 1], // 정류소 1: x 10~10.9, 가장 높은 y 3, z -20.1~-19.9
    [50, 100, 40, 2], [51, 103, 41, 2], // 정류소 2
  ];
  const g = new BufferGeometry();
  g.setAttribute('position', new BufferAttribute(new Float32Array(verts.flatMap((v) => v.slice(0, 3))), 3));
  g.setAttribute(FEATURE_ID_ATTRIBUTE, new BufferAttribute(new Float32Array(verts.map((v) => v[3]!)), 1));
  const mesh = new Mesh(g);
  mesh.userData = {
    kind: 'facilities',
    schemaVersion: SCHEMA_VERSION,
    features: [facility('L1', 'trafficLight'), facility('228000001', 'busStop'), facility('228000002', 'busStop')],
  };
  return mesh;
}

describe('버스 정류소 기호 (ADR-0020 결정 5)', () => {
  it('정류소마다 표지 정점의 가로 가운데, 가장 높은 곳 위에 자리를 잡고 다른 시설은 뺀다', () => {
    const anchors = busStopAnchors(facilitiesMesh());
    expect(anchors.map((a) => [a.featureId, a.info.id])).toEqual([[1, '228000001'], [2, '228000002']]);
    const [x, y, z] = anchors[0]!.position;
    expect(x).toBeCloseTo(10.45, 5);
    expect(y).toBeCloseTo(3 + LIFT_M, 5);
    expect(z).toBeCloseTo(-20, 5);
    expect(anchors[1]!.position[1]).toBeCloseTo(103 + LIFT_M, 5);
    // 시설 표가 아니거나 정류소가 없으면 기호가 없다
    expect(busStopAnchors({ userData: { kind: 'buildings', features: [] } })).toEqual([]);
    const lightsOnly = facilitiesMesh();
    lightsOnly.userData.features = [facility('L1', 'trafficLight')];
    expect(busStopAnchors(lightsOnly)).toEqual([]);
  });

  it('가까우면 크게, 멀면 조금 작게 그리고 화면 크기를 지킨다', () => {
    expect(markerPx(50)).toBe(MARKER_PX);
    expect(markerPx(100000)).toBe(MARKER_MIN_PX);
    expect(markerPx(900)).toBeLessThan(MARKER_PX);
    expect(markerPx(900)).toBeGreaterThan(MARKER_MIN_PX);
    // 화면 높이 = scale / tan(fov/2) × 화면 높이/2
    const s = spriteScale(30, 45, 900);
    expect((s / Math.tan((45 * Math.PI) / 360)) * 450).toBeCloseTo(30, 6);
  });

  it('타일과 함께 붙고 떨어지며, 누르면 그 정류소를 고르고, 너무 멀면 숨긴다', () => {
    const made: string[] = [];
    const markers = new BusStopMarkers((fill) => {
      made.push(fill);
      return new SpriteMaterial();
    });
    const tile = new Group();
    const mesh = facilitiesMesh();
    tile.add(mesh);
    expect(markers.attach(tile)).toBe(2);
    expect(made).toHaveLength(1); // 모든 기호가 한 재질을 함께 쓴다
    const sprites = mesh.children.filter((c): c is Sprite => c instanceof Sprite);
    expect(sprites).toHaveLength(2);

    const camera = new PerspectiveCamera(45, 1, 2, 150000);
    camera.position.set(10, 50, 0);
    camera.updateMatrixWorld();
    markers.update(camera, 900);
    expect(sprites.every((s) => s.visible)).toBe(true);
    expect(sprites[0]!.scale.y).toBeCloseTo(spriteScale(MARKER_PX, 45, 900), 6);

    const picked = markers.target(sprites[0]!);
    expect(picked?.featureId).toBe(1);
    expect(picked?.info.id).toBe('228000001');
    expect(picked?.mesh).toBe(mesh);
    expect(markers.target(mesh)).toBeNull();

    markers.select(mesh, 2);
    expect(made).toHaveLength(2);
    expect(sprites[1]!.material).not.toBe(sprites[0]!.material);
    markers.select(null);
    expect(sprites[1]!.material).toBe(sprites[0]!.material);

    camera.position.set(0, MARKER_MAX_DISTANCE_M + 500, 0);
    markers.update(camera, 900);
    expect(sprites.some((s) => s.visible)).toBe(false);
    expect(markers.target(sprites[0]!)).toBeNull(); // 숨긴 기호는 고르지 않는다

    markers.detach(tile);
    expect(markers.count).toBe(0);
  });
});
