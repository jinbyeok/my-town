import type { BuildingFeatureTable, BuildingInfo, FacilityFeatureTable, FacilityInfo } from '@my-town/schema';

/** three.js 객체 모양 중 선택에 필요한 부분만 (시험에서 가짜 객체를 쓰기 위함). */
export interface PickableObject {
  userData: Record<string, unknown>;
  geometry?: { getAttribute(name: string): { getX(i: number): number } | undefined };
}

export const FEATURE_ID_ATTRIBUTE = '_feature_id_0';

export function isBuildingTable(v: unknown): v is BuildingFeatureTable {
  return !!v && typeof v === 'object' && (v as BuildingFeatureTable).kind === 'buildings'
    && Array.isArray((v as BuildingFeatureTable).features);
}

/** 시설 표인지 (ADR-0014) */
export function isFacilityTable(v: unknown): v is FacilityFeatureTable {
  return !!v && typeof v === 'object' && (v as FacilityFeatureTable).kind === 'facilities'
    && Array.isArray((v as FacilityFeatureTable).features);
}

/** 노면표시(차선) 노드인지 (ADR-0011). 고를 수 있는 정보는 없고, 근거(basis·source)만 담겨 있다. */
export function isRoadMarkings(userData: Record<string, unknown>): boolean {
  return userData.kind === 'roadMarkings';
}

function featureIdAt(object: PickableObject, vertexIndex: number): number | null {
  const attr = object.geometry?.getAttribute(FEATURE_ID_ATTRIBUTE);
  return attr ? Math.round(attr.getX(vertexIndex)) : null;
}

/** 맞은 면의 꼭짓점에서 feature ID를 읽어 건물 정보를 찾는다 (FR-05-1). */
export function buildingAt(object: PickableObject, vertexIndex: number): { featureId: number; info: BuildingInfo } | null {
  if (!isBuildingTable(object.userData)) return null;
  const featureId = featureIdAt(object, vertexIndex);
  const info = featureId === null ? undefined : object.userData.features[featureId];
  return info && featureId !== null ? { featureId, info } : null;
}

/** 맞은 면의 꼭짓점에서 feature ID를 읽어 시설 정보를 찾는다 (ADR-0014). */
export function facilityAt(object: PickableObject, vertexIndex: number): { featureId: number; info: FacilityInfo } | null {
  if (!isFacilityTable(object.userData)) return null;
  const featureId = featureIdAt(object, vertexIndex);
  const info = featureId === null ? undefined : object.userData.features[featureId];
  return info && featureId !== null ? { featureId, info } : null;
}
