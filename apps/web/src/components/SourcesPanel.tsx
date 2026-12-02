import type { ReleaseManifest } from '@my-town/schema';

/** 출처와 자료 상태 (DR-04-3) */
export function SourcesPanel({ release, onClose }: { release: ReleaseManifest; onClose: () => void }) {
  return (
    <div className="overlay" role="dialog" aria-labelledby="sources-title" onClick={onClose}>
      <div className="overlay-box sources" onClick={(e) => e.stopPropagation()}>
        <h2 id="sources-title">출처와 자료 상태</h2>
        <ul>
          {release.sources.map((s) => (
            <li key={s.id}>
              <strong>{s.attribution}</strong>
              <div>
                {s.provider} · {s.license}
                {s.referenceDate && <> · 기준일 {s.referenceDate}</>}
              </div>
              {s.status && <div className="badge estimated">{s.status}</div>}
            </li>
          ))}
        </ul>
        <h3>공개 지역</h3>
        <ul>
          {release.regions
            .filter((r) => r.status === '공개')
            .map((r) => (
              <li key={r.id}>
                {[...r.parents.slice(-2), r.name].join(' ')} · 기준일 {r.referenceDate ?? '—'}
              </li>
            ))}
        </ul>
        <p className="meta">
          릴리스 {release.release} · 좌표 {release.crs.horizontal} · 제작 지침 v{release.pipeline.guideVersion}
        </p>
        <button type="button" onClick={onClose} autoFocus>
          닫기
        </button>
      </div>
    </div>
  );
}
