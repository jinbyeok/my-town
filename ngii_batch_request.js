/*
 * 국토정보플랫폼 1:1,000 수치지형도 도시별 일괄 신청 스크립트 (브라우저 콘솔용)
 *
 * 준비물: ngii_sheets_by_city.json (도시별 도엽 목록)
 *
 * 사용법
 *  1) map.ngii.go.kr 에 로그인한 탭에서 F12 → Console 을 열고 이 파일 전체를 붙여넣어 실행합니다.
 *  2) 화면 오른쪽 위 상자에서 ngii_sheets_by_city.json 을 고릅니다. (같은 탭에서는 한 번만)
 *  3) 도시를 입력합니다.  예) 성남 / 서울 송파구 / 경기 광주 / 성남, 하남   (? 를 입력하면 도시 목록)
 *  4) 보낼 묶음 범위를 입력합니다.  예) 1 (첫 묶음만) / 2-5 / all
 *     처음에는 1 로 첫 묶음만 보내 응답과 신청내역을 확인하세요.
 *  5) 이어서 보내려면 스크립트를 다시 실행하고 같은 도시를 입력합니다. 다음 범위가 기본값으로 들어 있습니다.
 *
 * 이 스크립트는 "신청 등록" 요청(shbtInsertNRM.do)만 100장씩 차례로 보냅니다.
 * 파일 내려받기는 신청내역 화면에서 진행해야 할 수 있습니다.
 */
(async () => {
  'use strict';

  // ───────── 설정 ─────────
  const CONFIG = {
    url: 'https://map.ngii.go.kr/pd/shbtManage/shbtInsertNRM.do',
    common: {
      orderGb: 'online',
      birthy: '1986-08-28',
      purchsPurps: 'CAAAC00002', // 제작 및 활용 > 내비, 인터넷 등 지도서비스
    },
    itemDefaults: {
      orderTp: '0',
      mapScale: '1000',
      mapHistoryNo: '0',
      mapKind: '0',
      ext: 'dxf',
    },
    chunkSize: 100,     // 한 번에 보낼 도엽 수 (사이트 제한 100)
    delayMs: 3000,      // 요청 사이 대기 시간(ms)
    reloadJson: false,  // true: 같은 탭에서 다시 실행할 때 JSON 을 새로 고릅니다
  };
  const FIELD_ORDER = ['orderTp', 'mapScale', 'mapNo', 'mapName', 'mapHistoryNo', 'mapKind', 'ext'];

  // ───────── 도시별 도엽 목록(JSON) 읽기 ─────────
  function pickFile(title) {
    return new Promise((resolve, reject) => {
      const box = document.createElement('div');
      box.style.cssText = 'position:fixed;top:16px;right:16px;z-index:2147483647;background:#fff;color:#111;'
        + 'border:2px solid #1a73e8;border-radius:8px;padding:14px 16px;font:14px sans-serif;box-shadow:0 4px 16px rgba(0,0,0,.3)';
      const label = document.createElement('div');
      label.textContent = title;
      label.style.cssText = 'font-weight:bold;margin-bottom:8px';
      const input = document.createElement('input');
      input.type = 'file';
      input.accept = '.json,application/json';
      input.addEventListener('change', () => {
        const file = input.files && input.files[0];
        box.remove();
        if (file) resolve(file); else reject(new Error('파일을 고르지 않았습니다.'));
      });
      box.appendChild(label);
      box.appendChild(input);
      document.body.appendChild(box);
      console.log('화면 오른쪽 위 상자에서 ngii_sheets_by_city.json 을 골라 주세요.');
    });
  }

  async function loadData() {
    if (globalThis.__ngiiCityData && !CONFIG.reloadJson) return globalThis.__ngiiCityData;
    const file = await pickFile('도시별 도엽 목록 선택 (ngii_sheets_by_city.json)');
    const data = JSON.parse(new TextDecoder('utf-8').decode(await file.arrayBuffer()).replace(/^\uFEFF/, ''));
    if (!data || !data.cities) throw new Error('ngii_sheets_by_city.json 형식이 아닙니다 (cities 항목 없음).');
    globalThis.__ngiiCityData = data;
    return data;
  }

  // ───────── 도시 이름 맞추기 ─────────
  const SIDO_SHORT = { 충청북도: '충북', 충청남도: '충남', 전라남도: '전남', 경상북도: '경북', 경상남도: '경남' };

  function buildRegions(data) {
    const regions = [];
    for (const [cityKey, city] of Object.entries(data.cities)) {
      for (const [district, d] of Object.entries(city.districts)) {
        const aliases = new Set();
        const add = (s) => { if (s && s.length >= 2) aliases.add(s); };
        const [sido, cityName] = cityKey.split(' ');
        const sidoShort = sido.replace(/(특별자치도|특별자치시|특별시|광역시|도)$/, '');
        add(sido); add(sidoShort); add(SIDO_SHORT[sido]);
        if (/(특별시|광역시|특별자치시)$/.test(sido)) add(sidoShort + '시'); // 서울시, 부산시 …
        if (cityName) { add(cityName); add(cityName.replace(/(시|군)$/, '')); }
        add(cityKey); add(cityKey.replace(/\s/g, ''));
        if (district !== '전체') {
          add(district); add(district.replace(/\s/g, ''));
          if (/^도엽 /.test(district)) add(district.replace(/^도엽 /, ''));
          else add(district.replace(/(구|군)$/, ''));
        }
        const label = district === '전체' ? cityKey : `${cityKey} ${district}`;
        regions.push({ cityKey, district, label, aliases, sheets: d.sheets });
      }
    }
    return regions;
  }

  // "성남", "서울 송파구", "경기 광주" 처럼 띄어 쓴 낱말이 모두 맞는 지역을 찾습니다.
  function matchOne(regions, query) {
    const tokens = query.trim().split(/\s+/).filter(Boolean);
    if (!tokens.length) return [];
    const exact = regions.filter((r) => tokens.every((t) => r.aliases.has(t)));
    if (exact.length) return exact;
    return regions.filter((r) => tokens.every((t) => r.label.includes(t))); // 정확히 맞는 이름이 없으면 부분 일치
  }

  function matchQuery(regions, input) {
    const matched = new Map();
    const missing = [];
    for (const q of input.split(',').map((s) => s.trim()).filter(Boolean)) {
      const hit = matchOne(regions, q);
      if (!hit.length) missing.push(q);
      for (const r of hit) matched.set(r.label, r);
    }
    return { matched: [...matched.values()], missing };
  }

  function showCityList(data) {
    const table = {};
    for (const [cityKey, city] of Object.entries(data.cities)) {
      const names = Object.keys(city.districts).filter((d) => d !== '전체');
      table[cityKey] = { 도엽수: city.sheetCount, 구: names.join(', ') };
    }
    console.table(table);
  }

  // ───────── 요청 만들기 ─────────
  function buildBody(chunk) {
    const p = new URLSearchParams();
    for (const [k, v] of Object.entries(CONFIG.common)) p.append(k, v);
    chunk.forEach((item, i) => {
      for (const k of FIELD_ORDER) p.append(`data[${i}][${k}]`, item[k]);
    });
    return p.toString();
  }

  function csrfHeaders() {
    const token = document.querySelector('meta[name="_csrf"]')?.content;
    const header = document.querySelector('meta[name="_csrf_header"]')?.content;
    return token && header ? { [header]: token } : {};
  }

  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

  // ───────── 실행 ─────────
  const data = await loadData();
  const regions = buildRegions(data);

  // 1) 도시 입력
  let matched;
  let cityInput;
  for (;;) {
    cityInput = prompt(
      '신청할 도시를 입력하세요.\n'
      + '예) 성남 / 서울 송파구 / 경기 광주 / 성남, 하남\n'
      + '도시 목록을 보려면 ? 를 입력하세요. (목록은 콘솔에 표시됩니다)',
      globalThis.__ngiiLast ? globalThis.__ngiiLast.input : '',
    );
    if (cityInput === null) { console.log('취소했습니다. 아무것도 보내지 않았습니다.'); return; }
    cityInput = cityInput.trim();
    if (!cityInput) continue;
    if (cityInput === '?' || cityInput === '목록') { showCityList(data); alert('도시 목록을 콘솔에 표시했습니다. 확인을 누르면 다시 입력할 수 있습니다.'); continue; }
    const res = matchQuery(regions, cityInput);
    if (res.missing.length) {
      alert(`찾지 못한 이름: ${res.missing.join(', ')}\n? 를 입력하면 도시 목록을 볼 수 있습니다.`);
      continue;
    }
    matched = res.matched;
    break;
  }

  // 2) 도엽 모으기 (경계에 걸쳐 여러 구에 든 도엽은 한 번만)
  const byNo = new Map();
  for (const r of matched) for (const [mapNo, mapName] of r.sheets) if (!byNo.has(mapNo)) byNo.set(mapNo, mapName);
  const sheets = [...byNo.entries()]
    .sort((a, b) => (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0))
    .map(([mapNo, mapName]) => ({ ...CONFIG.itemDefaults, mapNo, mapName }));
  const chunks = [];
  for (let i = 0; i < sheets.length; i += CONFIG.chunkSize) chunks.push(sheets.slice(i, i + CONFIG.chunkSize));

  const byCity = new Map();
  for (const r of matched) {
    if (!byCity.has(r.cityKey)) byCity.set(r.cityKey, []);
    byCity.get(r.cityKey).push(r.district === '전체' ? `${r.sheets.length}장` : `${r.district} ${r.sheets.length}`);
  }
  const cityLines = [...byCity.entries()].map(([k, v]) => ` · ${k}: ${v.join(', ')}`);
  const shown = cityLines.length > 12 ? [...cityLines.slice(0, 12), ` … 외 ${cityLines.length - 12}곳`] : cityLines;
  console.log(`[${cityInput}] ${matched.length}개 지역, 도엽 ${sheets.length}장 → ${chunks.length}묶음`);
  console.log(cityLines.join('\n'));

  // 3) 보낼 묶음 범위 입력
  const key = sheets.length + ':' + sheets[0].mapNo + ':' + sheets[sheets.length - 1].mapNo;
  const last = globalThis.__ngiiLast;
  const defaultRange = last && last.key === key && last.to < chunks.length ? `${last.to + 1}-${chunks.length}` : '1';
  let from;
  let to;
  for (;;) {
    const ans = prompt(
      `[${cityInput}] 도엽 ${sheets.length}장 → ${chunks.length}묶음 (${CONFIG.chunkSize}장씩)\n${shown.join('\n')}\n\n`
      + '보낼 묶음 번호를 입력하세요.\n'
      + ' 1 → 첫 묶음만 (처음에는 이것으로 시험)\n'
      + ` 2-5 → 2~5번 묶음   /   all → 1~${chunks.length}번 전부\n`
      + '취소를 누르면 아무것도 보내지 않습니다.',
      defaultRange,
    );
    if (ans === null) { console.log('취소했습니다. 아무것도 보내지 않았습니다.'); return; }
    const a = ans.trim().toLowerCase();
    let m;
    if (a === 'all' || a === '전체' || a === '전부') { from = 1; to = chunks.length; }
    else if ((m = a.match(/^(\d+)$/))) { from = to = Number(m[1]); }
    else if ((m = a.match(/^(\d+)\s*[-~]\s*(\d+)$/))) { from = Number(m[1]); to = Number(m[2]); }
    if (from >= 1 && to >= from && to <= chunks.length) break;
    from = to = undefined;
    alert(`범위를 알아볼 수 없습니다: "${ans}"\n1 부터 ${chunks.length} 사이에서 1, 2-5, all 중 한 가지 형태로 입력하세요.`);
  }

  // 4) 차례로 보내기
  const results = [];
  let lastOk = from - 1;
  let stopped = '';
  for (let b = from; b <= to; b++) {
    const chunk = chunks[b - 1];
    console.log(`[${b}/${chunks.length}] ${chunk.length}장 요청: ${chunk[0].mapNo} ~ ${chunk[chunk.length - 1].mapNo}`);
    let res;
    let text;
    try {
      res = await fetch(CONFIG.url, {
        method: 'POST',
        credentials: 'include',
        headers: {
          'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8',
          'X-Requested-With': 'XMLHttpRequest',
          ...csrfHeaders(),
        },
        body: buildBody(chunk),
      });
      text = await res.text();
    } catch (e) {
      console.error('  요청 실패', e);
      stopped = `${b}번 묶음 요청이 실패했습니다.`;
      break;
    }
    let parsed = text;
    try { parsed = JSON.parse(text); } catch (_) { /* JSON 이 아니면 원문 그대로 */ }
    results.push({ batch: b, status: res.status, response: parsed, sheets: chunk.map((c) => c.mapNo) });
    console.log(`  → HTTP ${res.status}`, parsed);
    if (res.redirected && /login/i.test(res.url)) { stopped = `${b}번 묶음에서 로그인 페이지로 이동됐습니다. 다시 로그인하세요.`; break; }
    if (!res.ok) { stopped = `${b}번 묶음에서 서버가 오류(HTTP ${res.status})를 돌려줬습니다.`; break; }
    lastOk = b;
    if (b < to) await sleep(CONFIG.delayMs);
  }

  globalThis.__ngiiResults = results; // 콘솔에서 __ngiiResults 로 응답을 다시 볼 수 있습니다.
  globalThis.__ngiiLast = { input: cityInput, key, to: lastOk };
  const done = lastOk >= from ? `${from}~${lastOk}번 묶음을 보냈습니다.` : '보낸 묶음이 없습니다.';
  const next = lastOk < chunks.length ? `남은 묶음: ${lastOk + 1}~${chunks.length}번. 스크립트를 다시 실행하면 이 범위가 기본값으로 들어갑니다.` : '이 도시는 끝까지 보냈습니다.';
  const msg = [stopped, `[${cityInput}] ${done}`, next, '서버 응답은 콘솔과 __ngiiResults 에서 확인하세요.'].filter(Boolean).join('\n');
  (stopped ? console.error : console.log)(msg);
  alert(msg);
})();
