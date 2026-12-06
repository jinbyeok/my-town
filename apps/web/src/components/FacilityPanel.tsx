import type { FacilityInfo, SourceEntry } from '@my-town/schema';
import { Value } from './BuildingPanel';

const COMPASS = ['북', '북동', '동', '남동', '남', '남서', '서', '북서'];

function heading(deg: number): string {
  return `${COMPASS[Math.round(deg / 45) % 8]}쪽 (${Math.round(deg)}°)`;
}

/** 도로 시설물 정보: 신호등 (ADR-0014), 가로등·보안등 (ADR-0016) */
export function FacilityPanel({ info, sources }: { info: FacilityInfo; sources: SourceEntry[] }) {
  const id = info.name.source ?? info.heightM.source;
  const src = id ? sources.find((s) => s.id === id.split(':')[0])?.attribution ?? id : null;
  const lamp = info.kind === 'streetLight' || info.kind === 'securityLight';
  return (
    <dl className="facts">
      <dt>이름</dt>
      <dd><Value v={info.name} /></dd>
      <dt>종류</dt>
      <dd><Value v={info.detail} /></dd>
      <dt>높이</dt>
      <dd><Value v={info.heightM} format={(n) => `${n.toFixed(1)} m`} /></dd>
      <dt>{lamp ? '등이 비추는 쪽' : '바라보는 쪽'}</dt>
      <dd><Value v={info.headingDeg} format={heading} /></dd>
      {lamp ? (
        <>
          <dt>점등</dt>
          <dd>일몰 15분 전 켜짐 · 일출 15분 뒤 꺼짐</dd>
          {info.address && (
            <>
              <dt>주소</dt>
              <dd><Value v={info.address} /></dd>
            </>
          )}
        </>
      ) : (
        <>
          <dt>지주</dt>
          <dd><Value v={info.postId} /></dd>
        </>
      )}
      <dt>식별자</dt>
      <dd><code>{info.id}</code></dd>
      {src && (
        <>
          <dt>출처</dt>
          <dd className="source">{src}</dd>
        </>
      )}
    </dl>
  );
}
