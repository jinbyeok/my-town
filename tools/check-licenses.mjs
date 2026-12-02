#!/usr/bin/env node
// 라이선스 대장 생성과 검사 (LC-01~03, QA-11).
// - 배포물(웹앱 런타임 의존성)은 허용 목록의 라이선스만 통과한다.
// - 개발 도구는 대장에 기록만 한다(배포물에 들어가지 않음).
// 결과: registers/licenses.json

import { execFileSync } from 'node:child_process';
import { readFileSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');

// 상업적 이용·재배포 허용, 사용료 없음, 소스 공개 의무 없음 (LC-02)
const ALLOWED = new Set([
  'MIT', 'ISC', 'BSD-2-Clause', 'BSD-3-Clause', 'Apache-2.0', '0BSD', 'CC0-1.0', 'Zlib', 'Unlicense', 'BlueOak-1.0.0',
]);

// 채택 사유 (LC-01). 직접 의존성마다 적는다.
const REASONS = {
  three: 'WebGL 렌더링·glTF 로딩. 직접 구현은 비현실적',
  '3d-tiles-renderer': '3D Tiles 스트리밍·LRU 캐시·우선순위 큐',
  react: '패널·검색·설정 UI (인터뷰 결정)',
  'react-dom': 'React DOM 렌더러',
};

function npmTree(omitDev) {
  const args = ['ls', '--all', '--json', '--long'];
  if (omitDev) args.push('--omit=dev');
  const out = execFileSync(process.platform === 'win32' ? 'npm.cmd' : 'npm', args, {
    cwd: ROOT, encoding: 'utf8', maxBuffer: 64 * 2 ** 20, stdio: ['ignore', 'pipe', 'ignore'], shell: process.platform === 'win32',
  });
  return JSON.parse(out);
}

function collect(node, acc, isTop = false) {
  for (const [name, dep] of Object.entries(node.dependencies ?? {})) {
    if (!dep.version || dep.missing) continue;
    if (dep.resolved?.startsWith('file:') || name.startsWith('@my-town/')) {
      collect(dep, acc, true);
      continue;
    }
    const key = `${name}@${dep.version}`;
    if (!acc.has(key)) {
      let license = dep.license;
      if (!license && dep.path) {
        try {
          license = JSON.parse(readFileSync(join(dep.path, 'package.json'), 'utf8')).license;
        } catch { /* 없음 */ }
      }
      acc.set(key, { name, version: dep.version, license: typeof license === 'string' ? license : 'UNKNOWN', direct: isTop });
      collect(dep, acc);
    }
  }
}

function licenseOk(expr) {
  // "(MIT OR Apache-2.0)" 같은 선택형은 하나만 허용되면 통과
  return expr.replace(/[()]/g, '').split(/\s+OR\s+/i).some((l) => ALLOWED.has(l.trim()));
}

const runtime = new Map();
collect(npmTree(true), runtime, true);
const all = new Map();
collect(npmTree(false), all, true);

const entries = [...all.values()]
  .map((e) => ({
    ...e,
    usage: runtime.has(`${e.name}@${e.version}`) ? 'runtime' : 'dev',
    reason: REASONS[e.name],
  }))
  .sort((a, b) => a.usage.localeCompare(b.usage) || a.name.localeCompare(b.name));

const violations = entries.filter((e) => e.usage === 'runtime' && !licenseOk(e.license));
const missingReason = entries.filter((e) => e.usage === 'runtime' && e.direct && !e.reason);

writeFileSync(
  join(ROOT, 'registers', 'licenses.json'),
  JSON.stringify({ allowedForRuntime: [...ALLOWED], packages: entries }, null, 2) + '\n',
);

const rt = entries.filter((e) => e.usage === 'runtime');
console.log(`라이선스 대장: 런타임 ${rt.length}개, 개발 ${entries.length - rt.length}개 → registers/licenses.json`);
for (const v of violations) console.error(`허용되지 않은 런타임 라이선스: ${v.name}@${v.version} (${v.license})`);
for (const m of missingReason) console.error(`채택 사유가 없는 직접 의존성: ${m.name} (tools/check-licenses.mjs REASONS)`);
process.exit(violations.length || missingReason.length ? 1 : 0);
