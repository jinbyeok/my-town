import { useCallback, useEffect, useRef, useState } from 'react';
import {
  DataLoadError,
  GraphicsInitError,
  MapView,
  type EnvironmentMode,
  type LightingState,
  type MapStatus,
  type Quality,
  type Selection,
} from '@my-town/engine';
import { BuildingPanel } from './components/BuildingPanel';
import { FacilityPanel } from './components/FacilityPanel';
import { SearchBox } from './components/SearchBox';
import { SourcesPanel } from './components/SourcesPanel';

const TILES_BASE = import.meta.env.VITE_TILES_BASE_URL ?? '/tiles';

/**
 * 화면 시각. 주소에 ?time=2026-12-06T18:30 처럼 주면 그 시각부터 흐른다(밤 풍경 확인용). 없으면 지금.
 * 태양·가로등 점등만 이 시각을 따르고 날씨는 지금 날씨다.
 */
function makeClock(): () => number {
  const param = new URLSearchParams(window.location.search).get('time');
  const start = param ? Date.parse(param) : NaN;
  if (!Number.isFinite(start)) return Date.now;
  const realStart = Date.now();
  return () => start + (Date.now() - realStart);
}

function hhmm(ms: number): string {
  const d = new Date(ms);
  return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
}

/** 가로등 상태 문구 (ADR-0016): 일몰 15분 전에 켜고 일출 15분 뒤에 끈다 */
function lightingLabel(l: LightingState): string {
  const next = l.nextChange === null ? '' : ` · ${hhmm(l.nextChange)}에 ${l.on ? '꺼짐' : '켜짐'}`;
  return `가로등 ${l.on ? '켜짐' : '꺼짐'}${next}`;
}

/** 환경 모드 스위치 상태를 다음 방문에도 쓴다 */
const ENVIRONMENT_KEY = 'mytown.environment';

function savedEnvironment(): EnvironmentMode {
  try {
    return window.localStorage.getItem(ENVIRONMENT_KEY) === 'neutral' ? 'neutral' : 'live';
  } catch {
    return 'live'; // 저장소를 쓸 수 없는 브라우저(사생활 보호 모드 등)
  }
}

function saveEnvironment(mode: EnvironmentMode): void {
  try {
    window.localStorage.setItem(ENVIRONMENT_KEY, mode);
  } catch {
    // 저장하지 못해도 이번 화면에는 적용된다
  }
}

type Failure = { kind: 'graphics' | 'data'; message: string; detail?: string };

function selectionTitle(s: Selection): string {
  return s.kind === 'building' ? '건물 정보' : '시설 정보';
}

export function App() {
  const containerRef = useRef<HTMLDivElement>(null);
  const [view, setView] = useState<MapView | null>(null);
  const [weather, setWeather] = useState('');
  const [lighting, setLighting] = useState<LightingState | null>(null);
  const [failure, setFailure] = useState<Failure | null>(null);
  const [selection, setSelection] = useState<Selection | null>(null);
  const [status, setStatus] = useState<MapStatus>({ loading: true, loadedTiles: 0, errors: [] });
  const [quality, setQuality] = useState<Quality>('auto');
  const [environment, setEnvironment] = useState<EnvironmentMode>(savedEnvironment);
  const environmentRef = useRef(environment); // 지도를 다시 만들 때(다시 시도) 지금 고른 모드로
  environmentRef.current = environment;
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
      onLighting: setLighting,
      clock: makeClock(),
      environment: environmentRef.current,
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

  const changeEnvironment = useCallback(
    (mode: EnvironmentMode) => {
      setEnvironment(mode);
      saveEnvironment(mode);
      view?.setEnvironment(mode);
    },
    [view],
  );

  const release = view?.release.manifest;
  const live = environment === 'live';

  return (
    <div className="app">
      <div ref={containerRef} className="map" />

      <header className="topbar">
        <h1 className="brand">대한민국 3D 지도</h1>
        {view && <SearchBox index={view.release.search} onOpen={(entry) => view.flyToEntry(entry)} />}
      </header>

      {selection && (
        <aside className={`panel ${panelOpen ? 'open' : 'collapsed'}`} aria-label={selectionTitle(selection)}>
          <div className="panel-head">
            <h2>{selectionTitle(selection)}</h2>
            <div className="panel-actions">
              <button type="button" onClick={() => setPanelOpen((o) => !o)} aria-expanded={panelOpen}>
                {panelOpen ? '접기' : '펴기'}
              </button>
              <button type="button" onClick={() => view?.clearSelection()} aria-label="선택 해제">
                닫기
              </button>
            </div>
          </div>
          {panelOpen && (selection.kind === 'building'
            ? <BuildingPanel info={selection.info} sources={release?.sources ?? []} />
            : <FacilityPanel info={selection.info} sources={release?.sources ?? []} />)}
        </aside>
      )}

      <footer className="bottombar">
        <label
          className="env-switch"
          title="켜면 보는 곳의 지금 시각에 맞춘 햇빛·그림자와 실제 날씨, 가로등 점등을 보여 줍니다. 끄면 시각·날씨와 무관한 한낮 기본 조명입니다."
        >
          <input
            type="checkbox"
            role="switch"
            checked={live}
            onChange={(e) => changeEnvironment(e.target.checked ? 'live' : 'neutral')}
            disabled={!view}
          />
          실제 햇빛·날씨
        </label>
        {view && live && weather && <span className="weather">{weather} · <a href="https://open-meteo.com/" target="_blank" rel="noreferrer">Open-Meteo</a></span>}
        {view && live && lighting && (
          <span className="lighting" title="일몰 15분 전에 켜고 일출 15분 뒤에 끕니다">{lightingLabel(lighting)}</span>
        )}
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
