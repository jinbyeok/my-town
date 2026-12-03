import { useCallback, useEffect, useRef, useState } from 'react';
import {
  DataLoadError,
  GraphicsInitError,
  MapView,
  type MapStatus,
  type Quality,
  type Selection,
} from '@my-town/engine';
import { BuildingPanel } from './components/BuildingPanel';
import { SearchBox } from './components/SearchBox';
import { SourcesPanel } from './components/SourcesPanel';

const TILES_BASE = import.meta.env.VITE_TILES_BASE_URL ?? '/tiles';

type Failure = { kind: 'graphics' | 'data'; message: string; detail?: string };

export function App() {
  const containerRef = useRef<HTMLDivElement>(null);
  const [view, setView] = useState<MapView | null>(null);
  const [weather, setWeather] = useState('');
  const [failure, setFailure] = useState<Failure | null>(null);
  const [selection, setSelection] = useState<Selection | null>(null);
  const [status, setStatus] = useState<MapStatus>({ loading: true, loadedTiles: 0, errors: [] });
  const [quality, setQuality] = useState<Quality>('auto');
  const [panelOpen, setPanelOpen] = useState(true);
  const [sourcesOpen, setSourcesOpen] = useState(false);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    let disposed = false;
    let created: MapView | null = null;
    setFailure(null);
    MapView.create(el, {
      baseUrl: TILES_BASE,
      onSelect: (s) => {
        setSelection(s);
        if (s) setPanelOpen(true);
      },
      onStatus: setStatus,
      onWeather: setWeather,
    })
      .then((v) => {
        if (disposed) return v.dispose();
        created = v;
        setView(v);
      })
      .catch((err: unknown) => {
        if (disposed) return;
        if (err instanceof GraphicsInitError) {
          setFailure({ kind: 'graphics', message: err.message });
        } else if (err instanceof DataLoadError) {
          setFailure({ kind: 'data', message: err.message, detail: err.url });
        } else {
          setFailure({ kind: 'data', message: '지도를 여는 중 문제가 생겼습니다.', detail: String(err) });
        }
      });
    return () => {
      disposed = true;
      created?.dispose();
      setView(null);
    };
  }, [attempt]);

  const changeQuality = useCallback(
    (q: Quality) => {
      setQuality(q);
      view?.setQuality(q);
    },
    [view],
  );

  const release = view?.release.manifest;

  return (
    <div className="app">
      <div ref={containerRef} className="map" />

      <header className="topbar">
        <h1 className="brand">대한민국 3D 지도</h1>
        {view && <SearchBox index={view.release.search} onOpen={(entry) => view.flyToEntry(entry)} />}
      </header>

      {selection && (
        <aside className={`panel ${panelOpen ? 'open' : 'collapsed'}`} aria-label="건물 정보">
          <div className="panel-head">
            <h2>건물 정보</h2>
            <div className="panel-actions">
              <button type="button" onClick={() => setPanelOpen((o) => !o)} aria-expanded={panelOpen}>
                {panelOpen ? '접기' : '펴기'}
              </button>
              <button type="button" onClick={() => view?.clearSelection()} aria-label="건물 선택 해제">
                닫기
              </button>
            </div>
          </div>
          {panelOpen && <BuildingPanel info={selection.info} sources={release?.sources ?? []} />}
        </aside>
      )}

      <footer className="bottombar">
        {view && weather && <span>{weather} · <a href="https://open-meteo.com/" target="_blank" rel="noreferrer">Open-Meteo</a></span>}
        <label className="quality">
          화질
          <select value={quality} onChange={(e) => changeQuality(e.target.value as Quality)} disabled={!view}>
            <option value="auto">자동</option>
            <option value="high">높게</option>
            <option value="light">가볍게</option>
          </select>
        </label>
        <button type="button" onClick={() => setSourcesOpen(true)} disabled={!view}>
          출처·자료 상태
        </button>
        <span className="hint">끌기: 이동 · 오른쪽 끌기: 회전·기울기 · 휠: 확대 · 건물 누르기: 정보</span>
        <span className="status" role="status" aria-live="polite">
          {view ? (status.loading ? '불러오는 중…' : `타일 ${status.loadedTiles}개`) : failure ? '' : '지도를 여는 중…'}
        </span>
      </footer>

      {status.errors.length > 0 && (
        <div className="toast" role="alert">
          일부 지도 조각을 받지 못했습니다. 이동하면 다시 시도합니다.
        </div>
      )}

      {sourcesOpen && release && <SourcesPanel release={release} onClose={() => setSourcesOpen(false)} />}

      {failure && (
        <div className="overlay" role="alertdialog" aria-labelledby="failure-title">
          <div className="overlay-box">
            <h2 id="failure-title">{failure.message}</h2>
            {failure.kind === 'graphics' ? (
              <p>브라우저의 하드웨어 가속을 켜거나, 최신 Chrome·Safari·Edge로 다시 열어 주세요.</p>
            ) : (
              <p>
                네트워크 연결을 확인한 뒤 다시 시도해 주세요.
                {failure.detail && <code className="detail">{failure.detail}</code>}
              </p>
            )}
            <button type="button" onClick={() => setAttempt((a) => a + 1)}>
              다시 시도
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
