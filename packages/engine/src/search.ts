import type { SearchEntry, SearchIndex } from '@my-town/schema';

/** 지명 검색 결과 (FR-01-3, FR-01-4). 공개 지역, 공개 예정 지역, 결과 없음을 구별한다. */
export type SearchOutcome =
  | { kind: 'empty-query' }
  | { kind: 'none'; query: string }
  | { kind: 'results'; query: string; entries: SearchEntry[] };

const normalize = (s: string) => s.replace(/\s+/g, '').toLowerCase();

export function searchPlaces(index: SearchIndex, query: string, limit = 8): SearchOutcome {
  const q = normalize(query);
  if (!q) return { kind: 'empty-query' };
  const scored: { entry: SearchEntry; score: number }[] = [];
  for (const entry of index.entries) {
    const name = normalize(entry.name);
    const full = normalize([...entry.parents, entry.name].join(''));
    let score = -1;
    if (name === q) score = 3;
    else if (name.startsWith(q)) score = 2;
    else if (name.includes(q) || full.includes(q)) score = 1;
    if (score < 0) continue;
    if (entry.status === '공개') score += 0.5;
    scored.push({ entry, score });
  }
  if (scored.length === 0) return { kind: 'none', query };
  scored.sort((a, b) => b.score - a.score || a.entry.name.localeCompare(b.entry.name, 'ko'));
  return { kind: 'results', query, entries: scored.slice(0, limit).map((s) => s.entry) };
}

/** 같은 이름의 지역을 상위 행정구역으로 구별해 표시한다. */
export function describeEntry(entry: SearchEntry): string {
  return [...entry.parents.slice(-2), entry.name].join(' ');
}
