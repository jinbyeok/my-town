import { existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { gunzipSync } from 'node:zlib';
import { afterEach, describe, expect, it } from 'vitest';
import { FatalError, OUT_DIR, fetchDataset, pageUrl, parseArgs, parsePage, resolveRegions } from './fetch-safetydata.mjs';

const KEY = 'TEST+KEY/=';
const quiet = () => {};
const fast = { log: quiet, pauseMs: 0, backoffS: [0, 0] };

/**
 * 가짜 재난안전데이터 서버: total 건을 쪽으로 나눠 준다. 실제 시설이 아닌 시험 값.
 * byEmd: { 읍면동코드: 건수 } 를 주면 emdCd 로 거른다. ignoreEmd 면 emdCd 를 무시하고 섞어 준다.
 */
function fakeServer(total, { fail = {}, byEmd = null, ignoreEmd = false, ip = true } = {}) {
  const calls = [];
  const impl = async (url) => {
    const u = new URL(url);
    calls.push(u);
    const page = Number(u.searchParams.get('pageNo'));
    const rows = Number(u.searchParams.get('numOfRows'));
    if (u.searchParams.get('serviceKey') !== KEY) {
      return new Response(JSON.stringify({ header: { resultCode: '30', resultMsg: 'SERVICE KEY IS NOT REGISTERED ERROR', errorMsg: '등록되지 않은 서비스키' }, body: null }));
    }
    if (!ip) {
      return new Response(JSON.stringify({ header: { resultCode: '32', resultMsg: 'UNREGISTERED IP ERROR', errorMsg: '등록되지 않은 IP' }, body: null }));
    }
    const emd = u.searchParams.get('emdCd');
    if (byEmd) {
      const codes = emd && !ignoreEmd ? [emd] : Object.keys(byEmd);
      const all = codes.flatMap((c) => Array.from({ length: byEmd[c] ?? 0 }, (_, i) => ({ c, i })));
      const body = all.slice((page - 1) * rows, page * rows).map(({ c, i }) => ({
        SN: `${c}-${i + 1}`, XMAP_CRTS: String(14150000 + i), YMAP_CRTS: String(4495000 + i), STDG_EMD_CD: c, FCLT_TYPE: '가로등' }));
      return new Response(JSON.stringify({ header: { resultCode: '00' }, totalCount: all.length, body }));
    }
    if (fail[page]) {
      fail[page] -= 1;
      return new Response('busy', { status: 503 });
    }
    const body = [];
    for (let i = (page - 1) * rows; i < Math.min(total, page * rows); i++) {
      body.push({ SN: String(i + 1), XMAP_CRTS: String(14150000 + i), YMAP_CRTS: String(4495000 + i), FCLT_TYPE: '가로등' });
    }
    return new Response(JSON.stringify({ header: { resultCode: '00', resultMsg: 'NORMAL SERVICE' }, numOfRows: rows, pageNo: page, totalCount: total, body }));
  };
  return { impl, calls };
}

const dirs = [];
function tempRoot() {
  const d = mkdtempSync(join(tmpdir(), 'safetydata-'));
  dirs.push(d);
  return d;
}
afterEach(() => {
  for (const d of dirs.splice(0)) rmSync(d, { recursive: true, force: true });
});

describe('fetch-safetydata', () => {
  it('요청 주소는 serviceKey(대문자 K)·returnType·쪽 번호를 쓴다', () => {
    const u = new URL(pageUrl('https://example.test/', 'DSSP-IF-00084', 'a+b', 3));
    expect(u.pathname).toBe('/V2/api/DSSP-IF-00084');
    expect(u.searchParams.get('serviceKey')).toBe('a+b');
    expect(u.searchParams.get('returnType')).toBe('json');
    expect(u.searchParams.get('pageNo')).toBe('3');
    expect(u.searchParams.get('numOfRows')).toBe('1000');
  });

  it('응답을 읽고, 인증키 오류는 다시 시도하지 않는 오류로 본다', () => {
    expect(parsePage('{"header":{"resultCode":"00"},"totalCount":2,"body":[{"SN":"1"},{"SN":"2"}]}'))
      .toEqual({ records: [{ SN: '1' }, { SN: '2' }], totalCount: 2 });
    expect(() => parsePage('{"header":{"resultCode":"30","errorMsg":"등록되지 않은 서비스키"},"body":null}'))
      .toThrow(FatalError);
    expect(() => parsePage('<html>')).toThrow(/JSON/);
  });

  it('전국을 쪽으로 받아 응답 그대로 저장하고, 다 받으면 manifest 에 complete 로 적는다', async () => {
    const root = tempRoot();
    const server = fakeServer(2500, { fail: { 2: 1 } });
    const r = await fetchDataset({ root, dataset: 'streetlights', key: KEY, api: 'DSSP-IF-00084', base: 'https://x.test',
      fetchImpl: server.impl, today: '2026-12-06', ...fast });
    expect(r.manifest.complete).toBe(true);
    expect(r.manifest.pages).toBe(3);
    expect(r.manifest.files.map((f) => [f.name, f.count])).toEqual([
      ['pages/p00001.json.gz', 1000], ['pages/p00002.json.gz', 1000], ['pages/p00003.json.gz', 500]]);
    expect(r.manifest.fields).toEqual(['FCLT_TYPE', 'SN', 'XMAP_CRTS', 'YMAP_CRTS']);
    const dir = join(root, OUT_DIR, 'streetlights');
    const page3 = JSON.parse(gunzipSync(readFileSync(join(dir, 'pages', 'p00003.json.gz'))).toString('utf8'));
    expect(page3.body.at(-1).SN).toBe('2500');
    // 인증키는 어디에도 남기지 않는다
    for (const name of ['manifest.json', 'state.json']) expect(readFileSync(join(dir, name), 'utf8')).not.toContain('TEST');
    expect(readFileSync(join(root, OUT_DIR, 'quota-streetlights.json'), 'utf8')).not.toContain('TEST');
  });

  it('하루 한도에 닿으면 멈추고, 다음 날 받지 않은 쪽부터 이어 받는다', async () => {
    const root = tempRoot();
    const server = fakeServer(4500);
    const opts = { root, dataset: 'securitylights', key: KEY, api: 'DSSP-IF-00083', base: 'https://x.test',
      fetchImpl: server.impl, dailyLimit: 2, ...fast };
    const day1 = await fetchDataset({ ...opts, today: '2026-12-06' });
    expect(day1.stoppedForQuota).toBe(true);
    expect(day1.manifest.complete).toBe(false);
    expect(day1.manifest.files).toHaveLength(2);
    const again = await fetchDataset({ ...opts, today: '2026-12-06' });
    expect(again.calls).toBe(0);
    const day2 = await fetchDataset({ ...opts, today: '2026-12-07' });
    expect(day2.calls).toBe(2);
    const day3 = await fetchDataset({ ...opts, today: '2026-12-08' });
    expect(day3.manifest.complete).toBe(true);
    expect(server.calls.map((u) => u.searchParams.get('pageNo'))).toEqual(['1', '2', '3', '4', '5']);
    expect(readdirSync(join(root, OUT_DIR, 'securitylights', 'pages'))).toHaveLength(5);
  });

  it('동별 받기: emdCd 로 요청해 emd/<코드>/ 에 두고, 등이 없는 동도 받았음으로 남긴다', async () => {
    const root = tempRoot();
    const server = fakeServer(0, { byEmd: { 41135114: 1500, 41135103: 3 } });
    const base = { root, dataset: 'streetlights', key: KEY, api: 'DSSP-IF-00084', base: 'https://x.test',
      fetchImpl: server.impl, today: '2026-12-08', ...fast };
    const gumi = await fetchDataset({ ...base, emd: '41135114' });
    expect(gumi.manifest.complete).toBe(true);
    expect(gumi.manifest.emdCd).toBe('41135114');
    expect(gumi.manifest.totalCount).toBe(1500);
    expect(gumi.manifest.uniqueIds).toBe(1500);
    expect(gumi.manifest.emdCounts).toEqual({ 41135114: 1500 });
    expect(server.calls.map((u) => [u.searchParams.get('emdCd'), u.searchParams.get('pageNo')]))
      .toEqual([['41135114', '1'], ['41135114', '2']]);
    expect(existsSync(join(root, OUT_DIR, 'streetlights', 'emd', '41135114', 'pages', 'p00002.json.gz'))).toBe(true);
    const empty = await fetchDataset({ ...base, emd: '41135199' });
    expect(empty.manifest.totalCount).toBe(0);
    expect(empty.manifest.complete).toBe(true);
    expect(empty.manifest.files).toHaveLength(1);
    // 이미 받은 동은 다시 부르지 않는다
    expect((await fetchDataset({ ...base, emd: '41135114' })).calls).toBe(0);
  });

  it('동별 받기: API가 emdCd 를 무시하면(다른 동 행이 섞이면) 받은 것을 버리고 멈춘다', async () => {
    const root = tempRoot();
    const server = fakeServer(0, { byEmd: { 41135103: 2, 41135114: 2 }, ignoreEmd: true });
    await expect(fetchDataset({ root, dataset: 'securitylights', key: KEY, api: 'DSSP-IF-00083', base: 'https://x.test',
      fetchImpl: server.impl, emd: '41135114', ...fast })).rejects.toThrow(/거르지 않는/);
    expect(existsSync(join(root, OUT_DIR, 'securitylights', 'emd', '41135114'))).toBe(false);
  });

  it('등록되지 않은 IP 는 다시 시도하지 않고 공인 IP 를 등록하라고 알린다', async () => {
    const root = tempRoot();
    const server = fakeServer(10, { ip: false });
    await expect(fetchDataset({ root, dataset: 'streetlights', key: KEY, api: 'DSSP-IF-00084', base: 'https://x.test',
      fetchImpl: server.impl, emd: '41135114', ...fast })).rejects.toThrow(/공인 IP/);
    expect(server.calls).toHaveLength(1);
  });

  it('명령줄: --region 은 여러 번·쉼표로, 지역 ID 는 끝부분만 줘도 region.json 의 코드를 찾는다', () => {
    expect(parseArgs(['streetlights', '--region', 'gumi,jeongja', '--region=sunae', '--restart'])).toEqual({
      datasets: ['streetlights'], regions: ['gumi', 'jeongja', 'sunae'], emd: [], allRegions: false, restart: true });
    expect(() => parseArgs(['--what'])).toThrow(FatalError);
    const root = tempRoot();
    for (const [id, code] of [['seongnam-bundang-gumi', '41135114'], ['seongnam-bundang-jeongja', '41135103'], ['x-nocode', null]]) {
      mkdirSync(join(root, 'regions', id), { recursive: true });
      writeFileSync(join(root, 'regions', id, 'region.json'), JSON.stringify({ id, name: id, ...(code ? { code } : {}) }));
    }
    expect(resolveRegions(root, ['gumi', 'seongnam-bundang-jeongja'])).toEqual([
      { id: 'seongnam-bundang-gumi', name: 'seongnam-bundang-gumi', code: '41135114' },
      { id: 'seongnam-bundang-jeongja', name: 'seongnam-bundang-jeongja', code: '41135103' }]);
    expect(() => resolveRegions(root, ['nowhere'])).toThrow(/찾지 못했습니다/);
    expect(() => resolveRegions(root, ['nocode'])).toThrow(/법정동 코드/);
  });

  it('인증키가 틀리면 바로 멈춘다', async () => {
    const root = tempRoot();
    const server = fakeServer(10);
    await expect(fetchDataset({ root, dataset: 'streetlights', key: 'WRONG', api: 'DSSP-IF-00084', base: 'https://x.test',
      fetchImpl: server.impl, ...fast })).rejects.toThrow(/등록되지 않은 인증키/);
    expect(server.calls).toHaveLength(1);
  });
});
