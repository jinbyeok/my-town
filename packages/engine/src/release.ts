import type { ReleaseManifest, ReleasePointer, SearchIndex } from '@my-town/schema';
import { SCHEMA_VERSION } from '@my-town/schema';

export class DataLoadError extends Error {
  constructor(message: string, readonly url: string) {
    super(message);
    this.name = 'DataLoadError';
  }
}

export interface LoadedRelease {
  baseUrl: string;
  releaseUrl: string;
  manifest: ReleaseManifest;
  search: SearchIndex;
}

async function fetchJson<T>(url: string, fetchImpl: typeof fetch): Promise<T> {
  let res: Response;
  try {
    res = await fetchImpl(url, { cache: 'no-cache' });
  } catch {
    throw new DataLoadError('지도 자료 서버에 연결하지 못했습니다.', url);
  }
  if (!res.ok) throw new DataLoadError(`지도 자료를 받지 못했습니다 (HTTP ${res.status}).`, url);
  return (await res.json()) as T;
}

export function validateManifest(m: unknown): asserts m is ReleaseManifest {
  const r = m as Partial<ReleaseManifest> | null;
  if (!r || typeof r !== 'object') throw new Error('release.json 형식이 아닙니다.');
  if (r.schemaVersion !== SCHEMA_VERSION) {
    throw new Error(`지원하지 않는 형식 버전입니다: ${String(r.schemaVersion)} (지원: ${SCHEMA_VERSION})`);
  }
  if (!Array.isArray(r.regions) || !Array.isArray(r.sources) || typeof r.search !== 'string') {
    throw new Error('release.json 에 regions·sources·search 가 필요합니다.');
  }
  for (const region of r.regions) {
    if (region.status === '공개' && (!region.tileset || !region.origin5179 || !region.center)) {
      throw new Error(`공개 지역 ${region.id} 에 tileset·origin5179·center 가 필요합니다.`);
    }
  }
}

/** 현재 릴리스 포인터 → manifest → 검색 색인 순서로 읽는다 (DR-05: 같은 버전으로 묶어 배포). */
export async function loadRelease(baseUrl: string, fetchImpl: typeof fetch = fetch): Promise<LoadedRelease> {
  const base = baseUrl.replace(/\/$/, '');
  const pointer = await fetchJson<ReleasePointer>(`${base}/current.json`, fetchImpl);
  const releaseUrl = `${base}/releases/${encodeURIComponent(pointer.release)}`;
  const manifest = await fetchJson<unknown>(`${releaseUrl}/release.json`, fetchImpl);
  try {
    validateManifest(manifest);
  } catch (err) {
    throw new DataLoadError((err as Error).message, `${releaseUrl}/release.json`);
  }
  const search = await fetchJson<SearchIndex>(`${releaseUrl}/${manifest.search}`, fetchImpl);
  return { baseUrl: base, releaseUrl, manifest, search };
}
