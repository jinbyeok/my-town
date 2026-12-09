import { createReadStream, existsSync, statSync } from 'node:fs';
import { extname, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
import type { Connect, Plugin } from 'vite';
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import { createRelayFromEnv, type Relay } from '../relay/src/relay.mjs';

// 개발·미리보기 서버에서 /tiles/* 를 파이프라인 산출물 폴더로 연결한다.
// 배포 환경에서는 타일을 객체 저장소·CDN에 두고 VITE_TILES_BASE_URL 로 가리킨다.
const HERE = fileURLToPath(new URL('.', import.meta.url));
const TILES_DIR = resolve(HERE, process.env.TILES_DIR ?? '../../data/build/tiles');

const TYPES: Record<string, string> = {
  '.json': 'application/json; charset=utf-8',
  '.glb': 'model/gltf-binary',
  '.png': 'image/png',
  '.pmtiles': 'application/octet-stream',
};

function tilesMiddleware(): Connect.NextHandleFunction {
  return (req, res, next) => {
    const url = decodeURIComponent((req.url ?? '').split('?')[0] ?? '');
    if (!url.startsWith('/tiles/')) return next();
    const file = resolve(TILES_DIR, '.' + url.slice('/tiles'.length));
    if (!file.startsWith(TILES_DIR + sep) || !existsSync(file) || !statSync(file).isFile()) {
      res.statusCode = 404;
      res.end('not found');
      return;
    }
    res.setHeader('Content-Type', TYPES[extname(file)] ?? 'application/octet-stream');
    res.setHeader('Cache-Control', url.endsWith('/current.json') ? 'no-cache' : 'public, max-age=31536000, immutable');
    createReadStream(file).pipe(res);
  };
}

const serveTiles = (): Plugin => ({
  name: 'my-town-serve-tiles',
  configureServer: (server) => void server.middlewares.use(tilesMiddleware()),
  configurePreviewServer: (server) => void server.middlewares.use(tilesMiddleware()),
});

// 실시간 버스 중계 (ADR-0021): /live/* 를 같은 서버에서 처리한다. 인증키(.env.local 의 DATA_GO_KR_KEY)는 이 서버
// 프로세스만 읽고 화면 코드에는 들어가지 않는다(VITE_ 로 시작하지 않는 값). 배포는 apps/relay/src/server.mjs.
const liveRelay = (): Plugin => {
  let relay: Relay | null = null;
  const mount = (server: { middlewares: Connect.Server; config: { logger: { warn(msg: string): void } } }) => {
    relay ??= createRelayFromEnv({ root: resolve(HERE, '../..'), log: (m) => server.config.logger.warn(m) });
    const r = relay;
    server.middlewares.use((req, res, next) => void r.handle(req, res, next));
  };
  return { name: 'my-town-live-relay', configureServer: mount, configurePreviewServer: mount };
};

export default defineConfig({
  plugins: [react(), serveTiles(), liveRelay()],
  server: { port: 5173 },
  build: { target: 'es2022', sourcemap: true },
});
