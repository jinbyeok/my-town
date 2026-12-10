/**
 * 웹앱과 제작 파이프라인이 주고받는 데이터 형식.
 * 파이프라인(Python)은 같은 구조를 json/*.schema.json 으로 검증한다.
 * 형식을 바꾸면 SCHEMA_VERSION 을 올리고 docs/adr 에 기록한다.
 */

/**
 * 2: 시설 표(FacilityFeatureTable) 추가 — ADR-0014. 3: 가로등·보안등 시설 종류와 주소 — ADR-0016.
 * 4: 건물 외관(창 배열) 정보와 정점 속성 _WALL·_FACADE — ADR-0019
 * 5: 버스 정류소 시설 종류와 정류소번호 — ADR-0020
 * 6: 건물 지붕 형태(form) — ADR-0023
 * 7: form 의 복도 쪽(corridor)·관찰 색(colors), 정점 속성 _FACADE 벽 종류 3(복도 띠) — ADR-0023
 * 8: 건물 정보 entrances 에 관찰한 현관 출입문 위치, 정점 속성 _FACADE 벽 종류 4(현관 상자, 넷째 값 1 = 출입문 면) — ADR-0023.
 *    같은 버전(배포 전)에 form 의 rear·balconyPiers, _FACADE 벽 종류 5(계단실 기둥)와 창 벽 넷째 값 2 이상(세대 벽기둥) — ADR-0023,
 *    건물 정보 wallSigns 와 근경 타일의 벽 글자 노드(kind 'wallSigns', WallSignsExtras) — ADR-0023
 * 9: 정점 속성 _FACADE 의 창 벽 값(벽 종류 1·3·5, 세대 벽기둥)은 지역 보정 자료로 창 배열을 관찰한 건물에만 넣는다. 나머지
 *    건물은 창 없는 민 벽이고 건물 정보 facade 가 missing. 측벽 동 번호(_LABEL, facade.sideLabel)는 넣지 않는다 — ADR-0024
 */
export const SCHEMA_VERSION = 9;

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
  /**
   * 출입구 위치 (IN-09): 출입문 가운데의 지역 좌표 [x 동, y 북, z 문 앞 지면 높이] (m). 지역 보정 자료에 관찰한 현관이 있는
   * 건물만 추정값(estimated, ADR-0023)으로 채우고, 없으면 null(missing)
   */
  entrances: Valued<[number, number, number][]>;
  /**
   * 창 배열 (ADR-0019). 층수·용도로 계산한 추정값. 형식 버전 9부터는 지역 보정 자료로 창 배열을 관찰한(ADR-0023) 건물만 값이
   * 있고, 나머지는 창을 그리지 않아 missing 이다 (ADR-0024). 형식 버전 3 이하 타일에는 없다
   */
  facade?: Valued<FacadeInfo>;
  /**
   * 관찰한 끝 벽 글자 (ADR-0023): 단지 이름·동 번호·시공사 이름 등 그린 글자열. 지역 보정 자료에 관찰 기록이 있는 건물만
   * 추정값(estimated). 이 값이 있는 건물은 측벽 자동 동 번호(facade.sideLabel)를 쓰지 않는다. 형식 버전 7 이하 타일에는 없다
   */
  wallSigns?: Valued<string[]>;
  /**
   * 지붕 형태 (ADR-0023). 지역 보정 자료에 관찰 기록이 있는 건물만 — 늘 추정값(estimated)이고 source 는 관찰한 자료,
   * note 에 관찰일. 없으면 평지붕으로 그린 것(형태 미확인). 형식 버전 5 이하 타일에는 없다
   */
  form?: Valued<BuildingFormInfo>;
}

/** 지붕 종류 (ADR-0023): 평지붕, 모임지붕, 맞배지붕, 가운데가 평평한 모임지붕, 평지붕 둘레의 경사 장식 띠 */
export type RoofShape = 'flat' | 'hip' | 'gable' | 'hip-flat-top' | 'pitched-band';

/** 건물 지붕 형태 추정값 (ADR-0023). 건물 최고점 = heightM, 처마 = heightM − riseM */
export interface BuildingFormInfo {
  roof: RoofShape;
  /** 처마에서 마루(띠 꼭대기)까지 높이 (m). 평지붕은 0 */
  riseM: number;
  /** 경사면 수평 폭 (m) — hip-flat-top, pitched-band */
  runM?: number;
  /** 띠 꼭대기에서 안쪽 평지붕까지 (m) — pitched-band */
  dropM?: number;
  /** 맞배지붕 마루 방향: 긴 축과 나란함(long) 또는 짧은 축과 나란함(short) */
  ridge?: 'long' | 'short';
  /**
   * 복도식 공동주택의 복도 쪽 방위 (ADR-0023). 바깥 법선이 이 방위와 60° 안쪽인 긴 벽을 층마다 복도 띠로 그린다.
   * 형식 버전 6 이하 타일에는 없다
   */
  corridor?: 'north' | 'south' | 'east' | 'west';
  /** 관찰한 외벽·경사 지붕면·평평한 지붕면 색 (#rrggbb, ADR-0023). 없는 항목은 용도별 기본색 */
  colors?: { wall?: string; roof?: string; roofTop?: string };
  /** 계단식 공동주택의 뒷면 방위 (ADR-0023). 바깥 법선이 이 방위와 60° 안쪽인 창 벽은 작은 창으로 그린다 */
  rear?: 'north' | 'south' | 'east' | 'west';
  /** 발코니 면을 세대(대장 세대수로 계산한 세대 폭)마다 벽기둥으로 나눠 그린다 (ADR-0023) */
  balconyPiers?: boolean;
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
  /** 측벽에 쓴 동 번호. 건물 동 명칭(출처 값, 예: '101동')에서 — 긴 판상형 공동주택만. 형식 버전 9부터 쓰지 않는다 (ADR-0024) */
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

/** 벽 글자 하나 (ADR-0023). 색은 #rrggbb, 글꼴은 갈래만 (sans = 굵은 고딕, serif = 명조) */
export interface WallSignText {
  text: string;
  color: string;
  font: 'sans' | 'serif';
}

/**
 * 근경 타일의 벽 글자 노드 extras (ADR-0023). 노드 메시는 글자마다 벽 앞에 뜬 사각형 하나(정점 4개: 왼쪽 아래, 오른쪽 아래,
 * 오른쪽 위, 왼쪽 위)이고, UV 는 u 왼쪽 0 → 오른쪽 1, v 는 signs 의 i 번째 줄 위 i/n → 아래 (i+1)/n (그림 위쪽이 v = 0).
 * 웹앱이 signs 로 글자 그림을 그려 붙인다. 고를 수 있는 정보는 건물 정보 wallSigns 에 있다
 */
export interface WallSignsExtras {
  kind: 'wallSigns';
  basis: Basis;
  source: string;
  note?: string;
  signs: WallSignText[];
}
