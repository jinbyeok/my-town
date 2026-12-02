import type { BuildingFeatureTable, BuildingInfo } from '@my-town/schema';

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

/** 맞은 면의 꼭짓점에서 feature ID를 읽어 건물 정보를 찾는다 (FR-05-1). */
export function buildingAt(object: PickableObject, vertexIndex: number): { featureId: number; info: BuildingInfo } | null {
  if (!isBuildingTable(object.userData)) return null;
  const attr = object.geometry?.getAttribute(FEATURE_ID_ATTRIBUTE);
  if (!attr) return null;
  const featureId = Math.round(attr.getX(vertexIndex));
  const info = object.userData.features[featureId];
  return info ? { featureId, info } : null;
}
