// 시험용 가짜 상류 서버 (LIVE_BUS_MOCK=1). 공공데이터포털을 부르지 않고 화면 흐름을 확인할 때만 쓴다.
// 노선·버스·도시는 모두 지어낸 값이며(노선 ID 999…, 차량번호 '시험…', 도시 '시험시') 실제 버스가 아니다.
// 버스는 중심 둘레의 사각형 고리와 직선을 일정한 속도로 돈다 — 실제 도로를 따르지 않는다.

const MOCK_CITY = { citycode: '99999', cityname: '시험시' };
const ROUTES = [
  { routeId: '999000001', routeName: '시험1', routeTypeCd: 13, routeTypeName: '일반형시내버스', routeDestName: '시험 종점', regionName: '시험' },
  { routeId: '999000002', routeName: '시험2', routeTypeCd: 11, routeTypeName: '직행좌석형시내버스', routeDestName: '시험 차고지', regionName: '시험' },
];

function tago(items) {
  return { response: { header: { resultCode: '00', resultMsg: 'NORMAL SERVICE.' },
    body: { items: items.length ? { item: items } : '', numOfRows: 200, pageNo: 1, totalCount: items.length } } };
}

/** 중심 [경도, 위도] 기준 m 오프셋 → 경위도 */
function offset([lon, lat], east, north) {
  return [lon + east / (111320 * Math.cos((lat * Math.PI) / 180)), lat + north / 110574];
}

/** 폴리라인(동·북 m)에서 거리 s 의 점 */
function along(points, s) {
  for (let k = 1; k < points.length; k++) {
    const [ax, ay] = points[k - 1];
    const [bx, by] = points[k];
    const len = Math.hypot(bx - ax, by - ay);
    if (s <= len) return [ax + ((bx - ax) * s) / len, ay + ((by - ay) * s) / len];
    s -= len;
  }
  return points[points.length - 1];
}

const length = (points) => points.slice(1).reduce((sum, p, k) => sum + Math.hypot(p[0] - points[k][0], p[1] - points[k][1]), 0);

export function createMockFetch({ center = [127.1095, 37.339], now = Date.now } = {}) {
  // 동 하나(수백 m) 안에 들도록 작게: 사각형 고리 320 × 220 m, 직선 360 m
  const loop = [[-160, -110], [160, -110], [160, 110], [-160, 110], [-160, -110]];
  const line = [[-180, -50], [180, -50]];
  const vehicles = (routeId) => {
    const t = now() / 1000;
    if (routeId.endsWith('999000001')) {
      const L = length(loop);
      return [0, 1, 2, 3].map((i) => {
        const [e, n] = along(loop, (t * 7 + (i * L) / 4) % L);
        const [lon, lat] = offset(center, e, n);
        return { vehicleno: `시험00가000${i + 1}`, gpslong: lon, gpslati: lat, nodeord: i * 5 + 1,
          nodeid: `GGB99900000${i}`, nodenm: `시험정류소${i + 1}`, routenm: '시험1', routetp: '일반형시내버스' };
      });
    }
    if (routeId.endsWith('999000002')) {
      const L = length(line);
      return [0, 1].map((i) => {
        const s = (t * 9 + i * L) % (2 * L);
        const [e, n] = along(line, s <= L ? s : 2 * L - s);
        const [lon, lat] = offset(center, e, n + (s <= L ? -2 : 2));
        return { vehicleno: `시험00바000${i + 1}`, gpslong: lon, gpslati: lat, nodeord: i + 1,
          nodeid: `GGB99900010${i}`, nodenm: `시험정류소${i + 10}`, routenm: '시험2', routetp: '직행좌석형시내버스' };
      });
    }
    return [];
  };
  return async (urlString) => {
    const url = new URL(urlString);
    let body;
    if (url.pathname.endsWith('/getCtyCodeList')) body = tago([MOCK_CITY]);
    else if (url.pathname.endsWith('/getRouteAcctoBusLcList')) body = tago(url.searchParams.get('cityCode') === MOCK_CITY.citycode ? vehicles(url.searchParams.get('routeId') ?? '') : []);
    else if (url.pathname.endsWith('/getBusStationViaRouteListv2')) {
      body = { response: { comMsgHeader: '', msgHeader: { resultCode: 0 }, msgBody: { busRouteList: ROUTES } } };
    } else return new Response('not found', { status: 404 });
    return new Response(JSON.stringify(body), { headers: { 'Content-Type': 'application/json' } });
  };
}
