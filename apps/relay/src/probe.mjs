#!/usr/bin/env node
// 실시간 버스 확인 (ADR-0021): 인증키로 실제 API를 몇 번만 불러 중계 설정이 맞는지 본다. 사용자 PC에서 실행한다
// (에이전트 작업 환경에서는 인증키로 국내 API를 부르지 않음).
//
//   npm run live:probe                          구미동 가운데 근처 정류소로 확인
//   npm run live:probe -- --at 127.1271,37.3595 그 경위도 근처 정류소로 (정자역 등)
//   npm run live:probe -- --stop 206000123      그 정류소아이디로
//
// 부르는 것 (모두 합쳐 10번 안팎): 경기도_정류소 조회(주변정류소 1, 정류소경유노선 1), TAGO 버스위치정보(도시코드 1,
// 노선별버스위치 노선마다 1~3). 인증키는 화면과 파일에 남기지 않는다.

import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { GBIS_BASE, cityCandidates, createRelay, loadEnv, normalizeKey } from './relay.mjs';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..', '..');
const AROUND = 'busstationservice/v2/getBusStationAroundListv2';

function parseArgs(argv) {
  const out = { at: [127.1105, 37.3396], stop: null };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === '--at') out.at = String(argv[++i] ?? '').split(',').map(Number);
    else if (a === '--stop') out.stop = String(argv[++i] ?? '');
    else throw new Error(`알 수 없는 인자: ${a}`);
  }
  if (out.at.length !== 2 || out.at.some((v) => !Number.isFinite(v))) throw new Error('--at 은 경도,위도 입니다');
  return out;
}

async function nearestStop(key, [lon, lat]) {
  const url = new URL(`${GBIS_BASE}/${AROUND}`);
  url.searchParams.set('serviceKey', key);
  url.searchParams.set('format', 'json');
  url.searchParams.set('x', String(lon));
  url.searchParams.set('y', String(lat));
  const json = JSON.parse(await (await fetch(url, { signal: AbortSignal.timeout(10000) })).text());
  const list = json?.response?.msgBody?.busStationAroundList;
  const rows = Array.isArray(list) ? list : list ? [list] : [];
  return rows.sort((a, b) => Number(a.distance) - Number(b.distance))[0] ?? null;
}

async function main(argv) {
  const opts = parseArgs(argv);
  const env = { ...loadEnv(join(ROOT, '.env.local')), ...process.env };
  const key = normalizeKey(env.DATA_GO_KR_KEY);
  if (!key) throw new Error('.env.local 에 DATA_GO_KR_KEY 가 없습니다');
  const redact = (s) => String(s).replaceAll(key, '<key>').replaceAll(encodeURIComponent(key), '<key>');
  const prefix = env.TAGO_ROUTE_PREFIX ?? 'GGB';
  const fallback = String(env.TAGO_CITY_CODES ?? '').split(',').map((s) => s.trim()).filter(Boolean);
  const quotaPath = join(ROOT, 'data', 'cache', 'live', 'quota.json');
  const relay = createRelay({ key, routePrefix: prefix, fallbackCities: fallback, quotaPath, log: (m) => console.log('  ' + redact(m)) });

  console.log('1. TAGO 도시코드 목록');
  const cities = await relay.cities();
  if (!cities.length) {
    console.log('   받지 못했습니다 — TAGO 버스위치정보 활용신청(도시코드 목록 조회)을 확인해 주세요');
  } else {
    const gg = cities.filter((c) => /^31/.test(c.code) || /성남|용인|수원|광주|하남/.test(c.name));
    console.log(`   ${cities.length}곳. 경기도로 보이는 곳: ${gg.map((c) => `${c.name}=${c.code}`).join(', ') || '없음'}`);
    const sn = cities.find((c) => c.name.startsWith('성남'));
    console.log(`   성남시: ${sn ? sn.code : '목록에 없음 — TAGO가 성남시 버스를 주지 않을 수 있습니다'}`);
  }

  let stationId = opts.stop;
  if (!stationId) {
    console.log(`2. ${opts.at.join(',')} 근처 정류소 (경기도_정류소 조회)`);
    const s = await nearestStop(key, opts.at);
    if (!s) throw new Error('근처 정류소를 찾지 못했습니다 — --at 을 바꿔 주세요');
    stationId = String(s.stationId);
    console.log(`   ${s.stationName} (정류소아이디 ${stationId}, 번호${s.mobileNo}, ${s.distance} m)`);
  }

  console.log(`3. 정류소 ${stationId} 를 지나는 노선`);
  const routes = await relay.stopRoutes(stationId);
  if (routes.status !== 'ok') throw new Error(`노선을 받지 못했습니다: ${routes.status} ${routes.note ?? ''}`);
  console.log(`   ${routes.routes.length}개: ${routes.routes.slice(0, 12).map((r) => `${r.routeName}(${r.region ?? '?'})`).join(', ')}`);

  console.log(`4. 노선별 버스 위치 (TAGO, 노선 ID = '${prefix}' + 경기버스정보 노선아이디)`);
  let found = 0;
  for (const r of routes.routes.slice(0, 3)) {
    const cands = cityCandidates(r.region, cities, fallback);
    const got = await relay.routeVehicles(r.routeId, r.region ?? '');
    const withPos = got.vehicles?.length ?? 0;
    const items = got.counts?.items ?? 0;
    if (got.status === 'ok') found += 1;
    console.log(`   ${r.routeName}: 도시 후보 [${cands.join(', ') || '없음'}] → ${got.status}`
      + (got.status === 'ok' ? ` · 도시 ${got.cityCode} · 버스 ${items}대 중 좌표 있음 ${withPos}대` : ` · ${got.note ?? ''}`));
    if (got.vehicles?.[0]) {
      const v = got.vehicles[0];
      console.log(`     예: ${v.routeName} ${v.id} · ${v.nodeName ?? '?'}(순번 ${v.nodeOrd ?? '?'}) · ${v.lon}, ${v.lat}`);
    }
    if (got.status === 'quota' || got.status === 'denied') break;
  }
  const q = relay.status().quota;
  console.log(`오늘 중계 호출 수: TAGO ${q.tago.calls}/${q.tago.limit} · 경기버스정보 ${q.gbis.calls}/${q.gbis.limit}`);
  if (found) {
    console.log('확인됨: 이 설정으로 실시간 버스를 쓸 수 있습니다 (npm run dev → 정류소 누르기 → 노선 고르기)');
    return 0;
  }
  console.log('버스를 찾지 못했습니다. 운행 시간이 아니면 낮에 다시 확인해 주세요. 운행 중인데도 없으면 TAGO 노선 ID 형식이'
    + ` '${prefix}'+노선아이디가 아니거나 도시 코드가 다른 것입니다 — 결과를 그대로 알려 주시면 맞춰 고치겠습니다.`);
  return 2;
}

main(process.argv.slice(2)).then((code) => process.exit(code), (err) => {
  console.error(String(err?.message ?? err));
  process.exit(1);
});
