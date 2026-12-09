import { useEffect, useState } from 'react';
import type { LiveRoute } from '@my-town/engine';
import { fetchStopRoutes, STATUS_LABEL, type StopRoutes } from '../live';

/**
 * 정류소를 지나는 노선과 실시간 버스 켜기 (ADR-0021). 노선 목록은 누를 때만 부른다(하루 호출 한도 보호).
 * 고른 노선(최대 max 개)의 버스만 중계 서버가 조회한다.
 */
export function BusRoutes({ stationId, tracked, max, lagS, onToggle }: {
  stationId: string;
  tracked: string[];
  max: number;
  /** 버스가 받은 위치보다 늦게 따라가는 정도 (초) */
  lagS: number;
  onToggle: (route: LiveRoute, on: boolean) => void;
}) {
  const [data, setData] = useState<StopRoutes | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    setData(null);
    setLoading(false);
  }, [stationId]);

  const load = () => {
    setLoading(true);
    void fetchStopRoutes(stationId).then((d) => {
      setData(d);
      setLoading(false);
    });
  };

  return (
    <section className="bus-routes" aria-label="지나는 노선">
      <h3>지나는 노선 · 실시간 버스</h3>
      {!data && (
        <button type="button" onClick={load} disabled={loading}>
          {loading ? '불러오는 중…' : '노선 불러오기'}
        </button>
      )}
      {data && data.status !== 'ok' && (
        <p className="bus-msg">{STATUS_LABEL[data.status]}{data.note ? ` — ${data.note}` : ''}</p>
      )}
      {data?.status === 'ok' && data.routes.length === 0 && <p className="bus-msg">지나는 노선이 없습니다.</p>}
      {data?.status === 'ok' && data.routes.length > 0 && (
        <>
          <ul>
            {data.routes.map((r) => {
              const on = tracked.includes(r.routeId);
              const full = !on && tracked.length >= max;
              return (
                <li key={r.routeId}>
                  <label className={full ? 'disabled' : ''} title={full ? `한 번에 ${max}개 노선까지 볼 수 있습니다` : undefined}>
                    <input type="checkbox" checked={on} disabled={full} onChange={(e) => onToggle(r, e.target.checked)} />
                    <b>{r.routeName}</b>
                    {r.routeType && <span className="route-type">{r.routeType}</span>}
                    {r.destination && <span className="route-dest">{r.destination} 방면</span>}
                  </label>
                </li>
              );
            })}
          </ul>
          <p className="bus-msg">
            고른 노선의 버스를 지도에 움직여 보여 줍니다 (최대 {max}개, 약 {Math.round(lagS)}초 늦게).
            {data.mock && <strong> 시험용 가짜 노선입니다.</strong>}
          </p>
        </>
      )}
    </section>
  );
}
