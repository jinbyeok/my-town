// 동별 원자료 폴더 (ADR-0024): data/raw/<시도>/<시군구>/<구>/<읍면동>/ — region.json 의 parents·name 그대로.
// 파이프라인의 Region.raw_dir (pipeline/src/mytown_pipeline/config.py) 과 같은 규칙이다. 한쪽을 바꾸면 다른 쪽도 바꾼다.
// 맨 위의 '_' 폴더(_shared, _batch)는 여러 동이 함께 쓰는 자료 몫이라 행정구역 이름으로 쓰지 않는다.
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

const BAD_CHARS = /[/\\:*?"<>|]/; // Windows 파일 이름 금지 문자 포함

/** 행정구역 이름 하나를 원자료 폴더 이름으로. 쓸 수 없으면 오류. */
export function rawPart(value, regionId) {
  const s = typeof value === 'string' ? value : '';
  if (!s || s !== s.trim() || s === '.' || s === '..' || s.startsWith('_') || BAD_CHARS.test(s)) {
    throw new Error(`${regionId}: 원자료 폴더 이름으로 쓸 수 없는 행정구역 이름입니다: ${JSON.stringify(value)}`);
  }
  return s;
}

/** 이 동의 원자료 폴더 (root: 저장소 루트, region: region.json 내용). */
export function regionRawDir(root, region) {
  const parts = [...(region.parents ?? []), region.name].map((p) => rawPart(p, region.id));
  return join(root, 'data', 'raw', ...parts);
}

/** regions/<지역 ID>/region.json 을 읽어 그 동의 원자료 폴더. */
export function regionRawDirById(root, id) {
  return regionRawDir(root, JSON.parse(readFileSync(join(root, 'regions', id, 'region.json'), 'utf8')));
}
