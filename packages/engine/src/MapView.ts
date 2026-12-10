import {
  BufferAttribute,
  Color,
  DirectionalLight,
  Fog,
  Group,
  HemisphereLight,
  Mesh,
  MeshBasicMaterial,
  MeshStandardMaterial,
  PerspectiveCamera,
  Raycaster,
  Scene,
  Texture,
  Vector2,
  Vector3,
  WebGLRenderer,
  type Material,
  type Object3D,
} from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { currentWeather, nextLightingChange, sceneLook, streetlightsOn, type EnvironmentMode } from './environment';
import { xy5179ToLonLat } from './geo';
import { CSS2DObject, CSS2DRenderer } from 'three/examples/jsm/renderers/CSS2DRenderer.js';
import { TilesRenderer } from '3d-tiles-renderer';
import type { BuildingInfo, FacilityInfo, RegionEntry, SearchEntry } from '@my-town/schema';
import { applyFacade, createDigitAtlas, createFacadeUniforms, hasFacade, koreaHour, windowLitShare } from './facade';
import { createLightPoolMaterial } from './lightPool';
import { buildingAt, facilityAt, FEATURE_ID_ATTRIBUTE, isRoadMarkings } from './picking';
import { BusTracks, busInfo, type BusInfo, type BusSnapshot } from './buses';
import { BusLayer } from './busLayer';
import { BusStopMarkers } from './busStopMarkers';
import { LoadPressure, cacheLimits, layerErrorTarget, nearestFirst, relieveCache, type Bounds, type RendererState } from './loading';
import { qualityPreset, type Quality } from './quality';
import { loadRelease, type LoadedRelease } from './release';
import { applyWallSigns, disposeWallSigns } from './wallSigns';

export class GraphicsInitError extends Error {
  constructor(cause?: unknown) {
    super('3D 그래픽(WebGL)을 시작하지 못했습니다.');
    this.name = 'GraphicsInitError';
    this.cause = cause;
  }
}

/** 고른 지물: 건물(FR-05-1) 또는 도로 시설물(ADR-0014) */
export type Selection =
  | { regionId: string; kind: 'building'; info: BuildingInfo }
  | { regionId: string; kind: 'facility'; info: FacilityInfo }
  | { regionId: string; kind: 'bus'; info: BusInfo };

export interface MapStatus {
  loading: boolean;
  loadedTiles: number;
  errors: string[];
}

/** 가로등·보안등 점등 상태 (ADR-0016) */
export interface LightingState {
  on: boolean;
  /** 다음에 켜지거나 꺼지는 시각 (ms). 알 수 없으면 null */
  nextChange: number | null;
}

export interface MapViewOptions {
  /** current.json 이 있는 위치 (예: '/tiles') */
  baseUrl: string;
  quality?: Quality;
  /** 태양·가로등을 계산하는 시각 (ms). 기본: 지금 */
  clock?: () => number;
  /** 'live'(기본): 실제 시각의 햇빛·그림자·날씨·가로등, 'neutral': 기본 조명 */
  environment?: EnvironmentMode;
  onSelect?: (selection: Selection | null) => void;
  onStatus?: (status: MapStatus) => void;
  onWeather?: (label: string) => void;
  onLighting?: (state: LightingState) => void;
}

const HIGHLIGHT = [255, 170, 60];

/** 켜진 등기구 발광면 색·세기, 등 아래 빛 원판 (ADR-0016) */
const LAMP_GLOW = new Color('#ffd49a');
const LAMP_GLOW_INTENSITY = 1.0; // 1 을 넘으면 하얗게 넘쳐 지도에서 점처럼 보인다
const NO_GLOW = new Color(0, 0, 0);

/** 노면표시 재질: 지면보다 앞으로 그려 겹침 깜빡임(z-fighting)을 막는다. */
const decalDepth = { polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -4 };

/** 지역 좌표(동, 북, 위) → three 좌표(x=동, y=위, z=-북) */
const toScene = (e: number, n: number, u: number, out = new Vector3()) => out.set(e, u, -n);

interface RegionLayer {
  entry: RegionEntry;
  tiles: TilesRenderer;
  group: Group;
  /** EPSG:5179 절대 좌표 경계 (가까운 동부터 갱신할 때 쓴다) */
  bounds?: Bounds;
}

/** 비스듬히 본 지면 그림이 흐려지지 않게 (지원 범위 안에서) */
const MAX_ANISOTROPY = 8;

interface Highlight {
  mesh: Mesh;
  featureId: number;
  original: Uint8Array | Float32Array;
}

interface Flight {
  fromTarget: Vector3;
  toTarget: Vector3;
  fromPos: Vector3;
  toPos: Vector3;
  start: number;
  duration: number;
}

export class MapView {
  readonly release: LoadedRelease;
  private readonly container: HTMLElement;
  private readonly renderer: WebGLRenderer;
  private readonly labelRenderer: CSS2DRenderer;
  private readonly scene = new Scene();
  private readonly sun = new DirectionalLight('#fff6e8', 2);
  private readonly ambient = new HemisphereLight('#f2f6fb', '#9a9584', 1.6);
  private weather: Awaited<ReturnType<typeof currentWeather>> | null = null;
  private weatherRequest?: AbortController;
  private weatherCell = '';
  private refreshWeatherAt = 0;
  private nextEnvironmentFrame = -Infinity;
  private readonly camera = new PerspectiveCamera(45, 1, 2, 150000);
  private readonly controls: OrbitControls;
  private readonly layers: RegionLayer[] = [];
  private readonly raycaster = new Raycaster();
  private readonly resizeObserver: ResizeObserver;
  private readonly options: MapViewOptions;
  private quality: Quality;
  /** 화질 설정의 오차 목표. 동마다 기준 위치까지 거리와 예산 압력에 따라 키워 쓴다 (frame) */
  private errorTarget = 8;
  private readonly pressure = new LoadPressure();
  private highlight: Highlight | null = null;
  private flight: Flight | null = null;
  private status: MapStatus = { loading: true, loadedTiles: 0, errors: [] };
  private pointerDown: Vector2 | null = null;
  private sceneOrigin: [number, number, number] = [0, 0, 0];
  private readonly clock: () => number;
  /** 불러온 타일의 등기구 발광면·빛 원판 재질. 점등 상태가 바뀌면 함께 바꾼다 */
  private readonly lampMaterials = new Set<MeshStandardMaterial>();
  private readonly poolMaterials = new Set<MeshBasicMaterial>();
  /** 건물 창 셰이더가 함께 쓰는 값 (ADR-0019). 가로등이 켜지면 창 불빛도 켠다 */
  private readonly facadeUniforms = createFacadeUniforms();
  private lightsOn = false;
  private lighting: LightingState | null = null;
  private lightingCheckAt = 0;
  private environment: EnvironmentMode;
  /** 실시간 버스 (ADR-0021): 받은 위치를 따라가는 계산과 그리기 */
  private readonly busTracks = new BusTracks();
  private readonly busLayer: BusLayer;
  private selectedBus: string | null = null;
  private lastFrame = 0;
  /** 불러온 지형 메시 (버스 높이를 맞출 때 쓴다) */
  private readonly terrainMeshes = new Set<Mesh>();
  private readonly groundRay = new Raycaster();
  /** 버스 정류소 표지 위의 버스 기호 (ADR-0020 결정 5) */
  private readonly stopMarkers = new BusStopMarkers();
  /** 화면 높이 (CSS px, 기호 크기 계산용) */
  private viewHeight = 1;

  /** 릴리스를 읽고 화면을 만든다. 그래픽 초기화 실패는 GraphicsInitError (MB-02-2). */
  static async create(container: HTMLElement, options: MapViewOptions): Promise<MapView> {
    const release = await loadRelease(options.baseUrl);
    return new MapView(container, options, release);
  }

  private constructor(container: HTMLElement, options: MapViewOptions, release: LoadedRelease) {
    this.container = container;
    this.options = options;
    this.release = release;
    this.quality = options.quality ?? 'auto';
    this.clock = options.clock ?? Date.now;
    this.environment = options.environment ?? 'live';

    try {
      this.renderer = new WebGLRenderer({ antialias: true, powerPreference: 'high-performance' });
      if (!this.renderer.getContext()) throw new Error('no context');
    } catch (err) {
      throw new GraphicsInitError(err);
    }
    this.renderer.domElement.style.display = 'block';
    this.renderer.domElement.setAttribute('aria-label', '3D 지도');
    container.appendChild(this.renderer.domElement);

    this.labelRenderer = new CSS2DRenderer();
    // CSS2DRenderer 는 이름표마다 깊이 순 z-index(이름표 개수까지)를 준다. 겹침 맥락을 만들어 화면 패널(z-index 10) 아래에 둔다.
    Object.assign(this.labelRenderer.domElement.style, { position: 'absolute', inset: '0', pointerEvents: 'none', zIndex: '1' });
    container.appendChild(this.labelRenderer.domElement);

    this.setupScene();
    this.busLayer = new BusLayer((x, z) => this.groundAt(x, z), () => this.sceneOrigin);
    this.scene.add(this.busLayer.group);
    this.facadeUniforms.uDigits.value = createDigitAtlas();
    this.controls = this.setupControls();

    const open = release.manifest.regions.filter((r) => r.status === '공개');
    const first = open[0];
    if (first?.origin5179) this.sceneOrigin = first.origin5179;
    for (const region of open) this.addRegion(region);
    this.applyQuality(); // 동을 넣은 뒤에 (타일 렌더러마다 설정한다)
    // 동이 여럿이면 모두 보이게, 하나면 그 동으로 시작
    if (open.length > 1) this.flyToRegions(open.map((r) => r.id), false);
    else if (first) this.jumpToRegion(first.id);

    this.resizeObserver = new ResizeObserver(() => this.resize());
    this.resizeObserver.observe(container);
    this.resize();

    const el = this.renderer.domElement;
    el.addEventListener('pointerdown', this.onPointerDown);
    el.addEventListener('pointerup', this.onPointerUp);
    this.renderer.setAnimationLoop(this.frame);
  }

  private setupScene(): void {
    const sky = new Color('#dde6ef');
    this.scene.background = sky;
    this.scene.fog = new Fog(sky, 4000, 16000); // 시점 거리에 맞춰 frame() 에서 조정
    this.renderer.shadowMap.enabled = true;
    this.sun.shadow.mapSize.set(2048, 2048);
    this.sun.shadow.normalBias = 0.35;
    this.scene.add(this.ambient, this.sun, this.sun.target);
  }

  /** 환경 모드를 바꾼다. 'neutral' 이면 날씨를 묻지 않고, 그림자·날씨 안개·가로등을 끈다 (FR-06-2). */
  setEnvironment(mode: EnvironmentMode): void {
    if (mode === this.environment) return;
    this.environment = mode;
    this.nextEnvironmentFrame = -Infinity; // 다음 화면에서 바로 바꾼다
    if (mode === 'neutral') {
      this.weatherRequest?.abort();
      this.weatherRequest = undefined;
      this.weather = null;
      this.weatherCell = ''; // 다시 'live' 로 오면 날씨를 새로 묻는다
      this.setLampsOn(false);
      this.lighting = null;
    }
  }

  private updateEnvironment(time: number): void {
    if (time < this.nextEnvironmentFrame) return;
    this.nextEnvironmentFrame = time + 1000;
    const focus = this.controls.target;
    const [lon, lat] = xy5179ToLonLat(this.sceneOrigin[0] + focus.x, this.sceneOrigin[1] - focus.z);
    const now = this.clock();
    if (this.environment === 'live') {
      this.updateLighting(lon, lat, now);
      this.updateWeather(lon, lat);
    }
    const look = sceneLook(this.environment, lon, lat, now, this.weather?.cloud ?? 0);
    (this.scene.background as Color).copy(look.sky);
    (this.scene.fog as Fog).color.copy(look.sky);
    // 건물 유리에 비치는 하늘과 밤에 켜진 창 비율 (ADR-0019, 연출)
    this.facadeUniforms.uSkyColor.value.copy(look.sky);
    this.facadeUniforms.uWindowShare.value = windowLitShare(koreaHour(now));
    this.ambient.intensity = look.ambientIntensity;
    this.sun.intensity = look.sunIntensity;
    this.sun.color.set(look.sunColor);
    this.sun.castShadow = look.castShadow;
    const radius = Math.max(120, this.camera.position.distanceTo(focus));
    const shadowCamera = this.sun.shadow.camera;
    Object.assign(shadowCamera, { left: -radius, right: radius, top: radius, bottom: -radius, far: 5 * radius + 2000 });
    shadowCamera.updateProjectionMatrix();
    this.sun.target.position.copy(focus);
    this.sun.position.copy(focus).addScaledVector(look.sunDirection, 2 * radius + 1000);
  }

  /** 보는 곳의 날씨 (Open-Meteo). 0.01° 칸을 옮기거나 15분이 지나면 다시 묻는다. */
  private updateWeather(lon: number, lat: number): void {
    const cell = lon.toFixed(2) + ',' + lat.toFixed(2);
    if (this.flight || (cell === this.weatherCell && Date.now() < this.refreshWeatherAt)) return;
    this.weatherRequest?.abort();
    if (cell !== this.weatherCell) {
      this.weather = null;
      this.options.onWeather?.('날씨 조회 중…');
    }
    this.weatherCell = cell;
    this.refreshWeatherAt = Date.now() + 15 * 60000;
    const request = new AbortController();
    this.weatherRequest = request;
    const timeout = window.setTimeout(() => request.abort(), 12000);
    void currentWeather(lon, lat, request.signal).then(weather => {
      if (request !== this.weatherRequest) return;
      this.weather = weather;
      this.options.onWeather?.(weather.label);
    }).catch(() => {
      if (request !== this.weatherRequest) return;
      this.weather = null;
      this.refreshWeatherAt = Date.now() + 60000;
      this.options.onWeather?.('날씨 조회 불가');
    }).finally(() => window.clearTimeout(timeout));
  }

  /** 가로등·보안등: 일몰 15분 전에 켜고 일출 15분 뒤에 끈다 (ADR-0016). 1초마다 불린다. */
  private updateLighting(lon: number, lat: number, now: number): void {
    const on = streetlightsOn(lon, lat, now);
    if (this.lighting && on === this.lightsOn && now < this.lightingCheckAt) return;
    if (on !== this.lightsOn || !this.lighting) this.setLampsOn(on);
    this.lighting = { on, nextChange: nextLightingChange(lon, lat, now) };
    this.lightingCheckAt = now + 5 * 60000; // 보는 곳을 옮기면 시각이 조금 바뀌므로 가끔 다시 계산한다
    this.options.onLighting?.(this.lighting);
  }

  private setLampsOn(on: boolean): void {
    this.lightsOn = on;
    for (const m of this.lampMaterials) this.styleLamp(m);
    for (const m of this.poolMaterials) m.visible = on;
    this.facadeUniforms.uWindowLights.value = on ? 1 : 0;
  }

  private styleLamp(m: MeshStandardMaterial): void {
    m.emissive.copy(this.lightsOn ? LAMP_GLOW : NO_GLOW);
    m.emissiveIntensity = this.lightsOn ? LAMP_GLOW_INTENSITY : 0;
  }

  /** 타일의 등기구 발광면(lamps)·빛 원판(lightPools) 메시를 준비한다. 고를 수 있는 지물이 아니다. */
  private prepareLight(node: Mesh): boolean {
    const kind = node.userData.kind;
    if (kind !== 'lamps' && kind !== 'lightPools') return false;
    node.castShadow = false;
    node.receiveShadow = false;
    node.raycast = () => {};
    if (kind === 'lamps') {
      const m = [node.material].flat()[0];
      if (m instanceof MeshStandardMaterial) {
        this.styleLamp(m);
        this.lampMaterials.add(m);
      }
      return true;
    }
    for (const old of [node.material].flat()) old.dispose();
    // 지면 위에 더해 그리는 빛. 밝기 곡선은 정점 알파(가운데에서 떨어진 정도)로 셰이더가 계산한다
    const pool = createLightPoolMaterial(decalDepth);
    pool.visible = this.lightsOn;
    node.material = pool;
    node.renderOrder = 1;
    this.poolMaterials.add(pool);
    return true;
  }

  private setupControls(): OrbitControls {
    const c = new OrbitControls(this.camera, this.renderer.domElement);
    c.enableDamping = true;
    c.dampingFactor = 0.12;
    c.screenSpacePanning = false; // 지면을 따라 평행 이동
    c.zoomToCursor = true;
    c.minDistance = 25;
    c.maxDistance = 40000; // 시 전체가 한 화면에 들어오도록
    c.maxPolarAngle = Math.PI * 0.47; // 지면 아래로 넘어가지 않게
    // 마우스: 왼쪽 이동, 오른쪽 회전·기울기, 휠 확대 / 터치: 한 손가락 회전, 두 손가락 확대·이동 (MB-05-1)
    c.mouseButtons = { LEFT: 2, MIDDLE: 1, RIGHT: 0 };
    c.touches = { ONE: 0, TWO: 2 };
    c.keyPanSpeed = 30;
    c.listenToKeyEvents(window);
    return c;
  }

  private addRegion(entry: RegionEntry): void {
    const url = `${this.release.releaseUrl}/${entry.tileset}`;
    const tiles = new TilesRenderer(url);
    // 시야 안의 근경 타일만 받는다. 기본값(형제·조상 함께 받기)이면 동 일부만 봐도 그 동의 근경 13~52개를
    // 모두 받아야 바꿔 그리므로, 동 여럿이 함께 쓰는 캐시가 차서 어느 동도 근경으로 넘어가지 못한다.
    tiles.loadSiblings = false;
    tiles.loadAncestors = false;
    tiles.setCamera(this.camera);
    tiles.setResolutionFromRenderer(this.camera, this.renderer);
    tiles.group.rotation.x = -Math.PI / 2;

    const group = new Group();
    const [ox, oy, oz] = entry.origin5179 ?? [0, 0, 0];
    toScene(ox - this.sceneOrigin[0], oy - this.sceneOrigin[1], oz - this.sceneOrigin[2], group.position);
    group.add(tiles.group);
    this.scene.add(group);
    const anisotropy = Math.min(MAX_ANISOTROPY, this.renderer.capabilities.getMaxAnisotropy());

    tiles.addEventListener('load-model', ({ scene }) => {
      scene.traverse(node => {
        if (node instanceof Mesh && this.prepareLight(node)) return;
        if (node instanceof Mesh && applyWallSigns(node)) return; // 관찰한 벽 글자 (ADR-0023)
        if (node instanceof Mesh && node.name.startsWith('terrain')) this.terrainMeshes.add(node);
        if (node instanceof Mesh) {
          const marking = isRoadMarkings(node.userData);
          node.castShadow = !marking;
          node.receiveShadow = true;
          // 노면표시는 지면 위 몇 cm 띄운 얇은 띠다. 멀리서도 지면과 깜빡이지 않게 깊이를 앞으로 당긴다.
          if (marking) for (const m of [node.material].flat()) Object.assign(m, decalDepth);
          for (const m of [node.material].flat()) {
            if ('map' in m && m.map instanceof Texture) m.map.anisotropy = anisotropy;
          }
          // 벽 정점에 창 속성이 있는 건물은 셰이더로 창을 그린다 (ADR-0019)
          if (hasFacade(node.geometry)) for (const m of [node.material].flat()) applyFacade(m, this.facadeUniforms);
        }
      });
      this.stopMarkers.attach(scene);
      this.status = { ...this.status, loadedTiles: this.status.loadedTiles + 1 };
      this.emitStatus();
    });
    tiles.addEventListener('dispose-model', ({ scene }) => {
      if (this.highlight && isDescendant(this.highlight.mesh, scene)) this.highlight = null;
      this.stopMarkers.detach(scene);
      scene.traverse(node => {
        if (!(node instanceof Mesh)) return;
        this.terrainMeshes.delete(node);
        for (const m of [node.material].flat() as Material[]) {
          this.lampMaterials.delete(m as MeshStandardMaterial);
          if (this.poolMaterials.delete(m as MeshBasicMaterial)) m.dispose();
          disposeWallSigns(m);
        }
      });
      this.status = { ...this.status, loadedTiles: Math.max(0, this.status.loadedTiles - 1) };
      this.emitStatus();
    });
    tiles.addEventListener('tiles-load-start', () => this.setLoading(true));
    tiles.addEventListener('tiles-load-end', () => this.setLoading(false));
    tiles.addEventListener('load-error', ({ url: u, error }) => {
      this.status = { ...this.status, errors: [...this.status.errors.slice(-4), `${String(u)}: ${error.message}`] };
      this.emitStatus();
    });

    if (entry.center) {
      const [cx, cy, cz] = entry.center;
      const label = document.createElement('div');
      label.className = 'map-region-label';
      label.textContent = entry.name;
      const obj = new CSS2DObject(label);
      toScene(cx, cy, cz + 120, obj.position);
      group.add(obj);
    }
    const b = entry.bounds;
    const bounds: Bounds | undefined = b && [b[0] + ox, b[1] + oy, b[2] + ox, b[3] + oy];
    this.layers.push({ entry, tiles, group, bounds });
  }

  /** 지역 중심을 내려다보는 시점으로 이동 (FR-01) */
  flyToRegion(regionId: string, animate = true): boolean {
    const layer = this.layers.find((l) => l.entry.id === regionId);
    if (!layer?.entry.center) return false;
    const [cx, cy, cz] = layer.entry.center;
    const b = layer.entry.bounds;
    const size = b ? Math.max(b[2] - b[0], b[3] - b[1]) : 1500;
    return this.flyTo(toScene(cx, cy, cz).add(layer.group.position), size * 1.25, animate);
  }

  /** 여러 동(시·구)이 모두 보이게 이동 */
  flyToRegions(regionIds: string[], animate = true): boolean {
    const want = new Set(regionIds);
    const layers = this.layers.filter((l) => want.has(l.entry.id) && l.entry.bounds && l.entry.center);
    if (layers.length === 0) return false;
    let [e0, n0, e1, n1] = [Infinity, Infinity, -Infinity, -Infinity];
    let zsum = 0;
    for (const l of layers) {
      const [bx0, by0, bx1, by1] = l.entry.bounds!;
      const oe = l.group.position.x;
      const on = -l.group.position.z;
      e0 = Math.min(e0, bx0 + oe);
      n0 = Math.min(n0, by0 + on);
      e1 = Math.max(e1, bx1 + oe);
      n1 = Math.max(n1, by1 + on);
      zsum += l.entry.center![2] + l.group.position.y;
    }
    const target = toScene((e0 + e1) / 2, (n0 + n1) / 2, zsum / layers.length);
    return this.flyTo(target, Math.max(e1 - e0, n1 - n0) * 1.1 + 400, animate);
  }

  /** 검색 결과로 이동: 동이면 그 동, 시·구면 안의 공개 동 전체 */
  flyToEntry(entry: SearchEntry, animate = true): boolean {
    if (entry.regionId) return this.flyToRegion(entry.regionId, animate);
    if (entry.regionIds?.length) return this.flyToRegions(entry.regionIds, animate);
    return false;
  }

  private flyTo(target: Vector3, distance: number, animate: boolean): boolean {
    const dist = Math.min(this.controls.maxDistance, distance);
    const offset = new Vector3(-0.35, 0.75, 0.55).normalize().multiplyScalar(dist);
    const pos = target.clone().add(offset);
    if (!animate) {
      this.controls.target.copy(target);
      this.camera.position.copy(pos);
      this.controls.update();
      return true;
    }
    this.flight = {
      fromTarget: this.controls.target.clone(),
      toTarget: target,
      fromPos: this.camera.position.clone(),
      toPos: pos,
      start: performance.now(),
      duration: 1200,
    };
    return true;
  }

  private jumpToRegion(regionId: string): void {
    this.flyToRegion(regionId, false);
  }

  setQuality(q: Quality): void {
    this.quality = q;
    this.applyQuality();
    this.resize();
  }

  clearSelection(): void {
    this.restoreHighlight();
    this.selectBus(null);
    this.options.onSelect?.(null);
  }

  /** 한 노선의 실시간 버스 위치를 받는다 (ADR-0021). 버스는 받은 위치 사이를 이어 움직인다. */
  setBusRoute(snapshot: BusSnapshot): void {
    this.busTracks.update(snapshot);
    this.refreshBusSelection();
  }

  /** 노선의 버스를 지도에서 지운다 */
  removeBusRoute(routeId: string): void {
    this.busTracks.removeRoute(routeId);
    this.refreshBusSelection();
  }

  /** 지도에 그린 버스 수 (지형이 있는 곳의 버스만) */
  get busCount(): number {
    return this.busLayer.count;
  }

  private selectBus(key: string | null): void {
    this.selectedBus = key;
    this.busLayer.setSelected(key);
  }

  /** 고른 버스의 정보(지나는 정류소 등)가 바뀌면 다시 알리고, 버스가 사라지면 선택을 푼다 */
  private refreshBusSelection(): void {
    if (!this.selectedBus) return;
    const t = this.busTracks.get(this.selectedBus);
    if (t) this.options.onSelect?.({ regionId: '', kind: 'bus', info: busInfo(t, this.busTracks.options.lagS) });
    else this.clearSelection();
  }

  /** 장면 (x, z) 의 지면 높이: 지금 장면에 붙어 있는 지형 타일에 위에서 쏜다 */
  private groundAt(x: number, z: number): number | null {
    const live = [...this.terrainMeshes].filter((m) => isDescendant(m, this.scene));
    if (!live.length) return null;
    this.groundRay.set(new Vector3(x, 9000, z), new Vector3(0, -1, 0));
    this.groundRay.far = 20000;
    const hit = this.groundRay.intersectObjects(live, false)[0];
    return hit ? hit.point.y : null;
  }

  dispose(): void {
    this.weatherRequest?.abort();
    this.weatherRequest = undefined;
    this.sun.shadow.dispose();
    this.renderer.setAnimationLoop(null);
    this.resizeObserver.disconnect();
    const el = this.renderer.domElement;
    el.removeEventListener('pointerdown', this.onPointerDown);
    el.removeEventListener('pointerup', this.onPointerUp);
    this.controls.dispose();
    this.facadeUniforms.uDigits.value?.dispose();
    this.busLayer.dispose();
    this.stopMarkers.dispose();
    for (const l of this.layers) l.tiles.dispose();
    this.renderer.dispose();
    el.remove();
    this.labelRenderer.domElement.remove();
  }

  private applyQuality(): void {
    const preset = qualityPreset(this.quality, window.devicePixelRatio);
    this.renderer.setPixelRatio(preset.pixelRatio);
    this.errorTarget = preset.errorTarget;
    for (const l of this.layers) {
      l.tiles.errorTarget = preset.errorTarget;
      Object.assign(l.tiles.lruCache, cacheLimits(preset.maxBytes)); // 모든 동이 같은 캐시를 쓴다
    }
  }

  private resize(): void {
    const w = this.container.clientWidth || 1;
    const h = this.container.clientHeight || 1;
    this.renderer.setSize(w, h, false);
    this.renderer.domElement.style.width = '100%';
    this.renderer.domElement.style.height = '100%';
    this.labelRenderer.setSize(w, h);
    this.viewHeight = h;
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
    for (const l of this.layers) l.tiles.setResolutionFromRenderer(this.camera, this.renderer);
  }

  private frame = (time: number): void => {
    if (this.flight) {
      const t = Math.min(1, (time - this.flight.start) / this.flight.duration);
      const k = t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2;
      this.controls.target.lerpVectors(this.flight.fromTarget, this.flight.toTarget, k);
      this.camera.position.lerpVectors(this.flight.fromPos, this.flight.toPos, k);
      if (t >= 1) this.flight = null;
    }
    this.controls.update();
    this.updateEnvironment(time);
    this.camera.updateMatrixWorld();
    // 멀리서 볼수록 안개를 뒤로 미룬다 (시 전체 보기)
    const fog = this.scene.fog as Fog;
    const d = this.camera.position.distanceTo(this.controls.target);
    fog.near = Math.max(4000, d * 1.6);
    fog.far = Math.max(16000, d * 5);
    if (this.environment === 'live' && this.weather?.fog) {
      // 실제 안개 날씨면 시야를 좁힌다
      fog.near *= 0.25;
      fog.far *= 0.5;
    }
    // 캐시가 차면 먼저 갱신한 동이 자리를 얻으므로, 카메라가 보는 중심(DR-02-2)에서 가까운 동부터.
    // 예산이 모자라면 먼 동부터 덜 상세하게 그린다 (ST-01-3, ADR-0012)
    const t = this.controls.target;
    const x = t.x + this.sceneOrigin[0];
    const y = -t.z + this.sceneOrigin[1];
    for (const { item: l, distance } of nearestFirst(this.layers, (l) => l.bounds, x, y)) {
      l.tiles.errorTarget = layerErrorTarget(this.errorTarget, this.pressure.value, distance);
      l.tiles.update();
    }
    relieveCache(this.layers.map((l) => l.tiles as unknown as RendererState), this.pressure, time);
    // 실시간 버스: 받은 위치를 따라 움직이고 지형 위에 놓는다 (ADR-0021)
    const dt = this.lastFrame ? (time - this.lastFrame) / 1000 : 0;
    this.lastFrame = time;
    if (this.busTracks.size || this.busLayer.group.children.length) {
      this.busTracks.step(dt, Date.now());
      this.busLayer.sync(this.busTracks.list(), time, this.camera.position);
    }
    this.stopMarkers.update(this.camera, this.viewHeight);
    this.renderer.render(this.scene, this.camera);
    this.labelRenderer.render(this.scene, this.camera);
  };

  private onPointerDown = (e: PointerEvent): void => {
    this.pointerDown = new Vector2(e.clientX, e.clientY);
    this.flight = null;
  };

  private onPointerUp = (e: PointerEvent): void => {
    const down = this.pointerDown;
    this.pointerDown = null;
    if (!down || down.distanceTo(new Vector2(e.clientX, e.clientY)) > 5) return; // 끌기는 선택이 아님
    this.pick(e.clientX, e.clientY);
  };

  private pick(clientX: number, clientY: number): void {
    const rect = this.renderer.domElement.getBoundingClientRect();
    const ndc = new Vector2(((clientX - rect.left) / rect.width) * 2 - 1, -((clientY - rect.top) / rect.height) * 2 + 1);
    this.raycaster.setFromCamera(ndc, this.camera);
    // 숨긴 정류소 기호(너무 멂)는 광선에 맞아도 고르지 않는다
    const hits = this.raycaster.intersectObjects(this.layers.map((l) => l.group), true).filter((h) => h.object.visible);
    const bus = this.busLayer.pick(this.raycaster);
    const nearest = hits.find((h) => h.object.userData.kind !== 'lamps' && h.object.userData.kind !== 'lightPools');
    if (bus && (!nearest || bus.distance <= nearest.distance + 0.5)) {
      const t = this.busTracks.get(bus.key);
      if (t) {
        this.restoreHighlight();
        this.selectBus(bus.key);
        this.options.onSelect?.({ regionId: '', kind: 'bus', info: busInfo(t, this.busTracks.options.lagS) });
        return;
      }
    }
    this.selectBus(null);
    for (const hit of hits) {
      const regionId = () => this.layers.find((l) => isDescendant(hit.object, l.group))?.entry.id ?? '';
      const stop = this.stopMarkers.target(hit.object); // 정류소 기호를 누르면 그 정류소 표지를 고른 것과 같다
      if (stop) {
        this.setHighlight(stop.mesh, stop.featureId);
        this.options.onSelect?.({ regionId: regionId(), kind: 'facility', info: stop.info });
        return;
      }
      if (!(hit.object instanceof Mesh) || !hit.face) continue;
      const building = buildingAt(hit.object, hit.face.a);
      if (building) {
        this.setHighlight(hit.object, building.featureId);
        this.options.onSelect?.({ regionId: regionId(), kind: 'building', info: building.info });
        return;
      }
      const facility = facilityAt(hit.object, hit.face.a);
      if (facility) {
        this.setHighlight(hit.object, facility.featureId);
        this.options.onSelect?.({ regionId: regionId(), kind: 'facility', info: facility.info });
        return;
      }
      const kind = hit.object.userData.kind;
      if (kind === 'lamps' || kind === 'lightPools') continue; // 장식 메시 — 뒤의 지물을 본다
      if (kind !== 'buildings' && kind !== 'facilities') break; // 지면을 눌렀으면 선택 해제
    }
    this.clearSelection();
  }

  private setHighlight(mesh: Mesh, featureId: number): void {
    this.restoreHighlight();
    this.stopMarkers.select(mesh, featureId);
    const color = mesh.geometry.getAttribute('color') as BufferAttribute | undefined;
    const fid = mesh.geometry.getAttribute(FEATURE_ID_ATTRIBUTE) as BufferAttribute | undefined;
    if (!color || !fid) return;
    const original = (color.array as Uint8Array | Float32Array).slice();
    // setXYZ 는 정규화 속성이면 0~1 값을 받아 자료형에 맞게 바꾼다
    const [r, g, b] = HIGHLIGHT.map((c) => c / 255) as [number, number, number];
    for (let i = 0; i < fid.count; i++) {
      if (Math.round(fid.getX(i)) !== featureId) continue;
      color.setXYZ(i, r, g, b);
    }
    color.needsUpdate = true;
    this.highlight = { mesh, featureId, original };
  }

  private restoreHighlight(): void {
    this.stopMarkers.select(null);
    const h = this.highlight;
    if (!h) return;
    const color = h.mesh.geometry.getAttribute('color') as BufferAttribute | undefined;
    if (color) {
      (color.array as Uint8Array | Float32Array).set(h.original);
      color.needsUpdate = true;
    }
    this.highlight = null;
  }

  private setLoading(loading: boolean): void {
    this.status = { ...this.status, loading };
    this.emitStatus();
  }

  private emitStatus(): void {
    this.options.onStatus?.(this.status);
  }
}

function isDescendant(obj: Object3D, root: Object3D): boolean {
  for (let o: Object3D | null = obj; o; o = o.parent) if (o === root) return true;
  return false;
}
