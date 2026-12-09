/**
 * EPSG:5179 (UTM-K, GRS80) 평면 좌표 → 경위도(WGS84 ≈ GRS80) 변환.
 *
 * 횡메르카토르 역변환(Snyder 급수식). 원점 127.5°E, 38°N, 축척계수 0.9996,
 * 가산값 X 1,000,000 m · Y 2,000,000 m. 날씨 조회·태양 위치 계산용이므로
 * 대한민국 범위에서 mm 수준이면 충분하다. 파이프라인의 crs.xy5179_to_lonlat(pyproj)과 같은 정의.
 */

const A = 6378137; // GRS80 장반경
const F = 1 / 298.257222101;
const E2 = F * (2 - F);
const EP2 = E2 / (1 - E2);
const K0 = 0.9996;
const LON0 = 127.5;
const LAT0 = 38;
const FALSE_EASTING = 1000000;
const FALSE_NORTHING = 2000000;

const rad = Math.PI / 180;

function meridianArc(phi: number): number {
  const e4 = E2 * E2;
  const e6 = e4 * E2;
  return A * (
    (1 - E2 / 4 - (3 * e4) / 64 - (5 * e6) / 256) * phi
    - ((3 * E2) / 8 + (3 * e4) / 32 + (45 * e6) / 1024) * Math.sin(2 * phi)
    + ((15 * e4) / 256 + (45 * e6) / 1024) * Math.sin(4 * phi)
    - ((35 * e6) / 3072) * Math.sin(6 * phi)
  );
}

const M0 = meridianArc(LAT0 * rad);

/**
 * [경도, 위도] 도 → EPSG:5179 [x(동), y(북)] 미터. 횡메르카토르 정변환(Snyder 급수식).
 * 실시간 버스 위치(ADR-0021)를 지도 좌표로 옮길 때 쓴다. 대한민국 범위에서 pyproj 와 cm 안으로 같다.
 */
export function lonLatTo5179(lon: number, lat: number): [number, number] {
  const phi = lat * rad;
  const sin = Math.sin(phi);
  const cos = Math.cos(phi);
  const n = A / Math.sqrt(1 - E2 * sin * sin);
  const t = Math.tan(phi) ** 2;
  const c = EP2 * cos * cos;
  const a = cos * (lon - LON0) * rad;
  const x = K0 * n * (
    a
    + ((1 - t + c) * a ** 3) / 6
    + ((5 - 18 * t + t * t + 72 * c - 58 * EP2) * a ** 5) / 120
  );
  const y = K0 * (
    meridianArc(phi) - M0
    + n * Math.tan(phi) * (
      (a * a) / 2
      + ((5 - t + 9 * c + 4 * c * c) * a ** 4) / 24
      + ((61 - 58 * t + t * t + 600 * c - 330 * EP2) * a ** 6) / 720
    )
  );
  return [x + FALSE_EASTING, y + FALSE_NORTHING];
}

/** EPSG:5179 [x(동), y(북)] 미터 → [경도, 위도] 도 */
export function xy5179ToLonLat(x: number, y: number): [number, number] {
  const m = M0 + (y - FALSE_NORTHING) / K0;
  const mu = m / (A * (1 - E2 / 4 - (3 * E2 * E2) / 64 - (5 * E2 ** 3) / 256));
  const e1 = (1 - Math.sqrt(1 - E2)) / (1 + Math.sqrt(1 - E2));
  const phi1 = mu
    + ((3 * e1) / 2 - (27 * e1 ** 3) / 32) * Math.sin(2 * mu)
    + ((21 * e1 ** 2) / 16 - (55 * e1 ** 4) / 32) * Math.sin(4 * mu)
    + ((151 * e1 ** 3) / 96) * Math.sin(6 * mu)
    + ((1097 * e1 ** 4) / 512) * Math.sin(8 * mu);

  const sin1 = Math.sin(phi1);
  const cos1 = Math.cos(phi1);
  const tan1 = Math.tan(phi1);
  const c1 = EP2 * cos1 * cos1;
  const t1 = tan1 * tan1;
  const n1 = A / Math.sqrt(1 - E2 * sin1 * sin1);
  const r1 = (A * (1 - E2)) / (1 - E2 * sin1 * sin1) ** 1.5;
  const d = (x - FALSE_EASTING) / (n1 * K0);

  const lat = phi1 - ((n1 * tan1) / r1) * (
    (d * d) / 2
    - ((5 + 3 * t1 + 10 * c1 - 4 * c1 * c1 - 9 * EP2) * d ** 4) / 24
    + ((61 + 90 * t1 + 298 * c1 + 45 * t1 * t1 - 252 * EP2 - 3 * c1 * c1) * d ** 6) / 720
  );
  const lon = (
    d
    - ((1 + 2 * t1 + c1) * d ** 3) / 6
    + ((5 - 2 * c1 + 28 * t1 - 3 * c1 * c1 + 8 * EP2 + 24 * t1 * t1) * d ** 5) / 120
  ) / cos1;

  return [LON0 + lon / rad, lat / rad];
}
