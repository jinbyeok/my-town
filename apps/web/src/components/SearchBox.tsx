import { useId, useMemo, useState } from 'react';
import { describeEntry, searchPlaces } from '@my-town/engine';
import type { SearchEntry, SearchIndex } from '@my-town/schema';

export function SearchBox({ index, onOpen }: { index: SearchIndex; onOpen: (entry: SearchEntry) => void }) {
  const [query, setQuery] = useState('');
  const [submitted, setSubmitted] = useState('');
  const [notice, setNotice] = useState<string | null>(null);
  const listId = useId();
  const outcome = useMemo(() => searchPlaces(index, submitted), [index, submitted]);

  const choose = (entry: SearchEntry) => {
    if (entry.status === '공개' && (entry.regionId || entry.regionIds?.length)) {
      onOpen(entry);
      setNotice(null);
      setSubmitted('');
      setQuery('');
    } else {
      setNotice(`${describeEntry(entry)}은(는) 공개 예정 지역입니다.`);
    }
  };

  return (
    <div className="search">
      <form
        role="search"
        onSubmit={(e) => {
          e.preventDefault();
          setNotice(null);
          setSubmitted(query);
        }}
      >
        <input
          type="search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="동네 이름 검색 (예: 구미동, 분당구)"
          aria-label="지명 검색"
          aria-controls={listId}
        />
        <button type="submit">검색</button>
      </form>
      <div id={listId} aria-live="polite">
        {outcome.kind === 'none' && <p className="search-msg">‘{outcome.query}’ 검색 결과가 없습니다.</p>}
        {outcome.kind === 'results' && (
          <ul className="search-results">
            {outcome.entries.map((e) => (
              <li key={e.code + e.name}>
                <button type="button" onClick={() => choose(e)}>
                  <span>{describeEntry(e)}</span>
                  <span className={`badge ${e.status === '공개' ? 'open' : 'planned'}`}>{e.status}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
        {notice && <p className="search-msg">{notice}</p>}
      </div>
    </div>
  );
}
