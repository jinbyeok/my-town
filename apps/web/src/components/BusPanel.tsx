import { BUS_COLOR_NAME, BUS_SIZE, LANE_OFFSET_M, type BusInfo } from '@my-town/engine';

function hhmmss(ms: number): string {
  const d = new Date(ms);
  return [d.getHours(), d.getMinutes(), d.getSeconds()].map((n) => String(n).padStart(2, '0')).join(':');
}

/** 실시간 버스 정보 (ADR-0021). 위치는 출처(TAGO 맵매칭 좌표), 그 사이 움직임과 모양·색은 추정이다. */
export function BusPanel({ info }: { info: BusInfo }) {
  return (
    <dl className="facts">
      <dt>노선</dt>
      <dd>
        {info.routeName}
        {info.routeType && <span className="badge planned">{info.routeType}</span>}
        {info.destination && <span className="note">{info.destination} 방면</span>}
      </dd>
      <dt>차량번호</dt>
      <dd>{info.vehicleNo}</dd>
      <dt>지나는 곳</dt>
      <dd>
        {info.stopName ?? <span className="missing">정보 없음</span>}
        {info.stopOrder !== null && <span className="note">노선의 {info.stopOrder}번째 정류소</span>}
      </dd>
      <dt>위치</dt>
      <dd>
        {hhmmss(info.fixAt)}에 받은 위치를 따라가는 중
        <span className="badge estimated">추정</span>
        <span className="note">
          국토교통부 TAGO 버스위치정보의 맵매칭 좌표(출처)를 약 {Math.round(info.lagS)}초 늦게 따라갑니다. 받은 위치 사이의 움직임은 추정이고,
          그 사이에서 길이 꺾이면 모서리를 질러 갑니다.
        </span>
      </dd>
      <dt>모양·색</dt>
      <dd>
        {BUS_COLOR_NAME[info.color]}
        <span className="badge estimated">추정</span>
        <span className="note">
          길이 {BUS_SIZE.length} m 상자 모양, 노선 유형 구분 색, 진행 방향 오른쪽 {LANE_OFFSET_M} m 차로 위치는 가정값입니다 —
          실제 차량·차로와 다를 수 있습니다.
        </span>
      </dd>
      {info.mock && (
        <>
          <dt>자료</dt>
          <dd><strong>시험용 가짜 버스</strong> (LIVE_BUS_MOCK)</dd>
        </>
      )}
    </dl>
  );
}
