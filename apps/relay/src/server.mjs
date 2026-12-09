#!/usr/bin/env node
// 실시간 버스 중계 단독 서버 (ADR-0021). 개발 서버(npm run dev)는 같은 중계기를 /live/ 에 붙이므로 따로 켤 필요가 없다.
// 배포할 때는 이 서버를 웹앱과 같은 주소의 /live/ 로 연결한다(역방향 프록시). 인증키는 이 서버에만 둔다(SE-05).
//
//   npm run live:relay   (LIVE_PORT 기본 8787, LIVE_HOST 기본 127.0.0.1 — 역방향 프록시 뒤에 둘 때는 그대로)
//   설정은 환경 변수나 저장소 루트의 .env.local 에서 읽는다(환경 변수가 먼저).

import { createServer } from 'node:http';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createRelayFromEnv, loadEnv } from './relay.mjs';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..', '..');
const relay = createRelayFromEnv({ root: ROOT });
const file = loadEnv(join(ROOT, '.env.local'));
const get = (name) => process.env[name] ?? file[name];
const port = Number(get('LIVE_PORT') || 8787);
const host = get('LIVE_HOST') || '127.0.0.1';
const allowOrigin = get('LIVE_ALLOW_ORIGIN'); // 웹앱을 다른 주소에서 열 때만 (예: https://map.example.kr)

createServer((req, res) => {
  if (allowOrigin) res.setHeader('Access-Control-Allow-Origin', allowOrigin);
  void relay.handle(req, res);
}).listen(port, host, () => {
  const s = relay.status();
  console.log(`실시간 버스 중계: http://${host}:${port}/live/status · ${s.mock ? '시험용 가짜 자료' : s.enabled ? '켜짐' : '인증키 없음'}`
    + ` · 노선마다 ${s.pollS}초 간격`);
});
