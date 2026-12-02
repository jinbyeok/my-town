import { createReadStream, existsSync, statSync } from 'node:fs';
import { extname, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
import type { Connect, Plugin } from 'vite';
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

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

export default defineConfig({
  plugins: [react(), serveTiles()],
  server: { port: 5173 },
  build: { target: 'es2022', sourcemap: true },
});
