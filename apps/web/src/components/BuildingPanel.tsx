import type { BuildingInfo, SourceEntry, Valued } from '@my-town/schema';

export function Value<T>({ v, format }: { v: Valued<T>; format?: (x: T) => string }) {
  if (v.basis === 'missing' || v.value === null) {
    return <span className="missing">정보 없음</span>;
  }
  const text = format ? format(v.value) : String(v.value);
  return (
    <>
      <span>{text}</span>
      {v.basis === 'estimated' && (
        <span className="badge estimated" title={v.note}>
          추정
        </span>
      )}
      {v.note && <small className="note">{v.note}</small>}
    </>
  );
}

export function BuildingPanel({ info, sources }: { info: BuildingInfo; sources: SourceEntry[] }) {
  const sourceName = (id?: string) => {
    if (!id) return null;
    const base = id.split(':')[0];
    return sources.find((s) => s.id === base)?.attribution ?? id;
  };
  const src = sourceName(info.floors.source ?? info.name.source ?? info.address.source);
  return (
    <dl className="facts">
      <dt>이름</dt>
      <dd><Value v={info.name} /></dd>
      <dt>종류</dt>
      <dd><Value v={info.use} /></dd>
      <dt>층수</dt>
      <dd><Value v={info.floors} format={(n) => `지상 ${n}층`} /></dd>
      <dt>높이</dt>
      <dd><Value v={info.heightM} format={(n) => `${n.toFixed(1)} m`} /></dd>
      <dt>입점 정보</dt>
      <dd><Value v={info.tenants} format={(t) => t.join(', ')} /></dd>
      <dt>주소</dt>
      <dd><Value v={info.address} /></dd>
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
