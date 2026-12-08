/**
 * 웹앱과 제작 파이프라인이 주고받는 데이터 형식.
 * 파이프라인(Python)은 같은 구조를 json/*.schema.json 으로 검증한다.
 * 형식을 바꾸면 SCHEMA_VERSION 을 올리고 docs/adr 에 기록한다.
 */

/**
 * 2: 시설 표(FacilityFeatureTable) 추가 — ADR-0014. 3: 가로등·보안등 시설 종류와 주소 — ADR-0016.
 * 4: 건물 외관(창 배열) 정보와 정점 속성 _WALL·_FACADE — ADR-0019
 * 5: 버스 정류소 시설 종류와 정류소번호 — ADR-0020
 */
export const SCHEMA_VERSION = 5;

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
  /** 창 배열 (ADR-0019). 층수·용도로 계산한 추정값. 형식 버전 3 이하 타일에는 없다 */
  facade?: Valued<FacadeInfo>;
}

/** 창 배열 양식 (ADR-0019). 정점 속성 _FACADE 의 양식 번호 1~5 순서 */
export type FacadeStyle = 'apartment' | 'house' | 'shop' | 'office' | 'generic';

/** 건물 외관 추정값 (ADR-0019) */
export interface FacadeInfo {
  style: FacadeStyle;
  /** 창을 그린 층 수 */
  floors: number;
  /** 층고 (m) */
  floorHeightM: number;
  /** 창 간격 목표 (m). 벽마다 칸 수를 반올림해 똑같이 나눈다 */
  bayM: number;
  /** 1층 상점 유리면 */
  storefront: boolean;
  /** 측벽에 쓴 동 번호. 건물 동 명칭(출처 값, 예: '101동')에서 — 긴 판상형 공동주택만 */
  sideLabel?: number;
}

export interface BuildingFeatureTable {
  kind: 'buildings';
  schemaVersion: number;
  features: BuildingInfo[];
}

/** 시설 종류. 신호등 (ADR-0014), 가로등·보안등 (ADR-0016), 버스 정류소 (ADR-0020) */
export type FacilityKind = 'trafficLight' | 'streetLight' | 'securityLight' | 'busStop';

/** 도로 시설물 정보 (FR-05, ADR-0014). 타일 GLB 의 'facilities' 노드 extras 에 feature ID 순서대로 들어 있다. */
export interface FacilityInfo {
  /** 원자료 ID (예: 정밀도로지도 신호등 ID, 버스 정류소아이디) */
  id: string;
  kind: FacilityKind;
  /** 화면 이름 (예: "차량 신호등", 정류소명) */
  name: Valued<string>;
  /** 원자료 유형 코드와 그 뜻 */
  detail: Valued<string>;
  /** 지면에서 등기구까지 높이 (버스 정류소는 표지 높이) */
  heightM: Valued<number>;
  /** 등기구가 바라보는 방위 (북 0°, 시계 방향). 버스 정류소는 표지가 보는 쪽 */
  headingDeg: Valued<number>;
  /** 달린 지주 ID (가로등·보안등·정류소 표지는 자기 지주라 없음) */
  postId: Valued<string>;
  /** 원자료 주소 (가로등·보안등) */
  address?: Valued<string>;
  /** 정류소번호 — 안내에 쓰는 다섯 자리 번호 (버스 정류소, ADR-0020) */
  stopNo?: Valued<string>;
}

export interface FacilityFeatureTable {
  kind: 'facilities';
  schemaVersion: number;
  features: FacilityInfo[];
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
