/**
 * 웹앱과 제작 파이프라인이 주고받는 데이터 형식.
 * 파이프라인(Python)은 같은 구조를 json/*.schema.json 으로 검증한다.
 * 형식을 바꾸면 SCHEMA_VERSION 을 올리고 docs/adr 에 기록한다.
 */

export const SCHEMA_VERSION = 1;

/** 값의 근거 (FR-05-3). 출처 값, 계산·판단으로 정한 추정값, 정보 없음을 구별한다. */
export type Basis = 'source' | 'estimated' | 'missing';

export interface Valued<T> {
  value: T | null;
  basis: Basis;
  /** 출처 자료 ID (자료 대장의 id) */
  source?: string;
  /** 추정 방법이나 보충 설명 */
  note?: string;
}

/** 건물 정보 (FR-05-1). 타일 GLB 의 노드 extras 에 feature ID 순서대로 들어 있다. */
export interface BuildingInfo {
  /** 영구 식별자. 도로명주소 건물관리번호 (FR-05-2, IN-09) */
  id: string;
  name: Valued<string>;
  use: Valued<string>;
  floors: Valued<number>;
  heightM: Valued<number>;
  tenants: Valued<string[]>;
  address: Valued<string>;
  /** 출입구 위치(지역 좌표, m). 1차에는 자료가 없으면 null (IN-09) */
  entrances: Valued<[number, number, number][]>;
}

export interface BuildingFeatureTable {
  kind: 'buildings';
  schemaVersion: number;
  features: BuildingInfo[];
}

export type RegionStatus = '공개' | '공개 예정';

export interface RegionEntry {
  id: string;
  name: string;
  parents: string[];
  /** 법정동 코드 (TBD-07) */
  code: string;
  status: RegionStatus;
  /** 공개된 지역만 있음. release.json 위치 기준 상대 경로 (동 빌드 폴더를 가리킬 수 있음: ../../regions/…) */
  tileset?: string;
  /** EPSG:5179 기준 지역 원점 [x, y, z]. 타일 내용은 이 원점 기준 미터 좌표 */
  origin5179?: [number, number, number];
  /** 지역 좌표(원점 기준) 중심 */
  center?: [number, number, number];
  /** 지역 좌표 경계 [minX, minY, maxX, maxY] */
  bounds?: [number, number, number, number];
  /** 경위도 중심 [lon, lat] (태양 계산·미니맵용) */
  lonLat?: [number, number];
  referenceDate?: string;
}

export interface SourceEntry {
  id: string;
  name: string;
  provider: string;
  license: string;
  /** 화면에 표시할 출처 문구 (DR-04-3) */
  attribution: string;
  referenceDate?: string;
  status?: string;
}

export interface ReleaseManifest {
  schemaVersion: number;
  release: string;
  crs: { horizontal: string; vertical: string };
  pipeline: { version: string; guideVersion: string; inputsHash: string };
  regions: RegionEntry[];
  sources: SourceEntry[];
  search: string;
}

export interface ReleasePointer {
  release: string;
}

export interface SearchEntry {
  name: string;
  parents: string[];
  code: string;
  kind: '시' | '구' | '동';
  status: RegionStatus;
  /** 동: 공개된 지역 ID */
  regionId?: string;
  /** 시·구: 그 안의 공개된 동 ID 목록 (선택하면 모두 보이게 이동) */
  regionIds?: string[];
}

export interface SearchIndex {
  schemaVersion: number;
  entries: SearchEntry[];
}
