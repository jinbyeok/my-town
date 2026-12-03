import {
  BufferAttribute,
  Color,
  DirectionalLight,
  Fog,
  Group,
  HemisphereLight,
  Mesh,
  PerspectiveCamera,
  Raycaster,
  Scene,
  Vector2,
  Vector3,
  WebGLRenderer,
  type Object3D,
} from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { currentWeather, solarDirection } from './environment';
import { xy5179ToLonLat } from './geo';
import { CSS2DObject, CSS2DRenderer } from 'three/examples/jsm/renderers/CSS2DRenderer.js';
import { TilesRenderer } from '3d-tiles-renderer';
import type { BuildingInfo, RegionEntry, SearchEntry } from '@my-town/schema';
import { buildingAt, FEATURE_ID_ATTRIBUTE } from './picking';
import { qualityPreset, type Quality } from './quality';
import { loadRelease, type LoadedRelease } from './release';

export class GraphicsInitError extends Error {
  constructor(cause?: unknown) {
    super('3D 그래픽(WebGL)을 시작하지 못했습니다.');
    this.name = 'GraphicsInitError';
    this.cause = cause;
  }
}

export interface Selection {
  regionId: string;
  info: BuildingInfo;
}

export interface MapStatus {
  loading: boolean;
  loadedTiles: number;
  errors: string[];
}

export interface MapViewOptions {
  /** current.json 이 있는 위치 (예: '/tiles') */
  baseUrl: string;
  quality?: Quality;
  onSelect?: (selection: Selection | null) => void;
  onStatus?: (status: MapStatus) => void;
  onWeather?: (label: string) => void;
}

const HIGHLIGHT = [255, 170, 60];

/** 지역 좌표(동, 북, 위) → three 좌표(x=동, y=위, z=-북) */
const toScene = (e: number, n: number, u: number, out = new Vector3()) => out.set(e, u, -n);

interface RegionLayer {
  entry: RegionEntry;
  tiles: TilesRenderer;
  group: Group;
}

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
  private highlight: Highlight | null = null;
  private flight: Flight | null = null;
  private status: MapStatus = { loading: true, loadedTiles: 0, errors: [] };
  private pointerDown: Vector2 | null = null;
  private sceneOrigin: [number, number, number] = [0, 0, 0];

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
    Object.assign(this.labelRenderer.domElement.style, { position: 'absolute', inset: '0', pointerEvents: 'none' });
    container.appendChild(this.labelRenderer.domElement);

    this.setupScene();
    this.controls = this.setupControls();
    this.applyQuality();

    const open = release.manifest.regions.filter((r) => r.status === '공개');
    const first = open[0];
    if (first?.origin5179) this.sceneOrigin = first.origin5179;
    for (const region of open) this.addRegion(region);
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

  private updateEnvironment(time: number): void {
    if (time < this.nextEnvironmentFrame) return;
    this.nextEnvironmentFrame = time + 1000;
    const focus = this.viewpoint ? this.camera.position : this.controls.target;
    const [lon, lat] = xy5179ToLonLat(this.sceneOrigin[0] + focus.x, this.sceneOrigin[1] - focus.z);
    const now = Date.now();
    const cell = lon.toFixed(2) + ',' + lat.toFixed(2);
    if (!this.flight && (cell !== this.weatherCell || now >= this.refreshWeatherAt)) {
      this.weatherRequest?.abort();
      if (cell !== this.weatherCell) {
        this.weather = null;
        this.options.onWeather?.('날씨 조회 중…');
      }
      this.weatherCell = cell;
      this.refreshWeatherAt = now + 15 * 60000;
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
    const direction = solarDirection(lon, lat, now);
    const daylight = Math.min(1, Math.max(0, (direction.y + 0.1) / 0.35));
    const cloud = this.weather?.cloud ?? 0;
    const sky = this.scene.background as Color;
    sky.set('#202b40').lerp(new Color('#a7d2ef').lerp(new Color('#adb5bd'), cloud), daylight);
    (this.scene.fog as Fog).color.copy(sky);
    this.ambient.intensity = 0.38 + daylight * 1.15;
    this.sun.intensity = Math.min(1, Math.max(0, direction.y * 9)) * 2.4 * (1 - cloud * 0.93);
    this.sun.color.set(direction.y < 0.18 ? '#ffbd87' : '#fff6e8');
    this.sun.castShadow = this.sun.intensity > 0;
    const radius = this.viewpoint ? 160 : Math.max(120, this.camera.position.distanceTo(focus));
    const shadowCamera = this.sun.shadow.camera;
    Object.assign(shadowCamera, { left: -radius, right: radius, top: radius, bottom: -radius, far: 5 * radius + 2000 });
    shadowCamera.updateProjectionMatrix();
    this.sun.target.position.copy(focus);
    this.sun.position.copy(focus).addScaledVector(direction, 2 * radius + 1000);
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
    tiles.setCamera(this.camera);
    tiles.setResolutionFromRenderer(this.camera, this.renderer);
    tiles.group.rotation.x = -Math.PI / 2;

    const group = new Group();
    const [ox, oy, oz] = entry.origin5179 ?? [0, 0, 0];
    toScene(ox - this.sceneOrigin[0], oy - this.sceneOrigin[1], oz - this.sceneOrigin[2], group.position);
    group.add(tiles.group);
    this.scene.add(group);

    tiles.addEventListener('load-model', ({ scene }) => {
      scene.traverse(node => {
        if (node instanceof Mesh) {
          node.castShadow = true;
          node.receiveShadow = true;
        }
      });
      this.status = { ...this.status, loadedTiles: this.status.loadedTiles + 1 };
      this.emitStatus();
    });
    tiles.addEventListener('dispose-model', ({ scene }) => {
      if (this.highlight && isDescendant(this.highlight.mesh, scene)) this.highlight = null;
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
    this.layers.push({ entry, tiles, group });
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
    this.options.onSelect?.(null);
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
    for (const l of this.layers) l.tiles.dispose();
    this.renderer.dispose();
    el.remove();
    this.labelRenderer.domElement.remove();
  }

  private applyQuality(): void {
    const preset = qualityPreset(this.quality, window.devicePixelRatio);
    this.renderer.setPixelRatio(preset.pixelRatio);
    for (const l of this.layers) {
      l.tiles.errorTarget = preset.errorTarget;
      l.tiles.lruCache.maxBytesSize = preset.maxBytes;
    }
  }

  private resize(): void {
    const w = this.container.clientWidth || 1;
    const h = this.container.clientHeight || 1;
    this.renderer.setSize(w, h, false);
    this.renderer.domElement.style.width = '100%';
    this.renderer.domElement.style.height = '100%';
    this.labelRenderer.setSize(w, h);
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
    for (const l of this.layers) {
      l.tiles.setResolutionFromRenderer(this.camera, this.renderer);
      l.tiles.errorTarget = qualityPreset(this.quality, window.devicePixelRatio).errorTarget;
    }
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
    if (this.weather?.fog) {
      fog.near *= 0.25;
      fog.far *= 0.5;
    }
    this.camera.updateMatrixWorld();
    // 멀리서 볼수록 안개를 뒤로 미룬다 (시 전체 보기)
    const fog = this.scene.fog as Fog;
    const d = this.camera.position.distanceTo(this.controls.target);
    fog.near = Math.max(4000, d * 1.6);
    fog.far = Math.max(16000, d * 5);
    for (const l of this.layers) l.tiles.update();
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
    const hits = this.raycaster.intersectObjects(this.layers.map((l) => l.group), true);
    for (const hit of hits) {
      if (!(hit.object instanceof Mesh) || !hit.face) continue;
      const found = buildingAt(hit.object, hit.face.a);
      if (!found) {
        if (hit.object.userData.kind !== 'buildings') break; // 지면을 눌렀으면 선택 해제
        continue;
      }
      const layer = this.layers.find((l) => isDescendant(hit.object, l.group));
      this.setHighlight(hit.object, found.featureId);
      this.options.onSelect?.({ regionId: layer?.entry.id ?? '', info: found.info });
      return;
    }
    this.clearSelection();
  }

  private setHighlight(mesh: Mesh, featureId: number): void {
    this.restoreHighlight();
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
