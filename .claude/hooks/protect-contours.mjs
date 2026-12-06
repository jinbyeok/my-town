// 등고선 보호 훅 (ADR-0018). 에이전트가 등고선(지형 표고) 관련 파일이나 명령을 건드리려 하면 운영자에게 먼저 묻는다.
// Claude Code PreToolUse 훅: 표준 입력으로 도구 호출(JSON)을 받아, 해당하면 permissionDecision "ask" 를 낸다.
// 이 훅이 실패해도 작업을 막지 않도록, 읽지 못한 입력은 그냥 통과시킨다 (규칙은 CLAUDE.md 에도 있다).
import { readFileSync } from 'node:fs';
import process from 'node:process';

// 파일 도구(Edit·Write 등)로 고치면 묻는 경로
const PROTECTED_PATHS = [
  [/pipeline\/src\/mytown_pipeline\/(contours|contourlock|roadheights|terrain)\.py$/, '등고선 보간·잠금·도로 높이·지형 메시 코드'],
  [/pipeline\/tests\/test_(contours|contour_lock|roadheights)\.py$/, '등고선 시험'],
  [/registers\/contour-lock\.json$/, '등고선 잠금 기록'],
  [/(^|\/)data\/contour-lock\//, '잠근 등고선 보관본'],
  [/(^|\/)data\/cache\/(contour|roadheights)\//, '등고선·도로 높이 캐시'],
  [/\/ngii-contour\//, '등고선 원자료'],
  [/docs\/adr\/00(07|17|18)-/, '등고선 설계 결정(ADR-0007·0017·0018)'],
  [/\.claude\/hooks\/protect-contours\.mjs$/, '등고선 보호 훅'],
  [/\.claude\/settings(\.local)?\.json$/, '훅 설정'],
];

// 셸 명령에서 보면 묻는 낱말 (쓰기 동작과 함께 나올 때)
const PROTECTED_WORDS =
  /contours\.py|contourlock\.py|roadheights\.py|terrain\.py|test_contours\.py|test_contour_lock\.py|test_roadheights\.py|contour-lock|data\/cache\/contour|data\/cache\/roadheights|ngii-contour|00(07|17|18)-|protect-contours|\.claude\/settings/i;
const WRITE_OPS =
  /\b(rm|mv|cp|tee|truncate|unlink|del|copy|move|ren)\b|\bsed\s+-[a-z]*i|\bperl\s+-[a-z]*i|>|\b(Remove|Move|Copy|Rename|New|Set|Clear)-Item\b|\b(Set|Add|Clear)-Content\b|\bOut-File\b|\bgit\s+(checkout|restore|rm|mv|reset|apply|stash|clean)\b|write_text|write_bytes|\.write\(|open\([^)]*['"][wa+]|shutil\.|os\.(remove|unlink|rename|replace)|rmtree|savez/i;
// 잠금을 만들거나 끄는 명령은 그 자체로 등고선을 바꾸는 일이다
const ALWAYS_ASK = /mytown_pipeline\s+contour-lock\b|--contour-lock(\s+|=)['"]?none\b/i;

function ask(reason) {
  process.stdout.write(JSON.stringify({
    hookSpecificOutput: {
      hookEventName: 'PreToolUse',
      permissionDecision: 'ask',
      permissionDecisionReason:
        `등고선 보호(ADR-0018): ${reason}. 운영자가 등고선 수정을 요청했거나 승인한 경우에만 허용하세요.`,
    },
  }));
  process.exit(0);
}

let input;
try {
  input = JSON.parse(readFileSync(0, 'utf8'));
} catch {
  process.exit(0);
}
const tool = String(input?.tool_name ?? '');
const ti = input?.tool_input ?? {};

if (['Edit', 'Write', 'MultiEdit', 'NotebookEdit'].includes(tool)) {
  const file = String(ti.file_path ?? ti.notebook_path ?? '').replace(/\\/g, '/');
  for (const [re, what] of PROTECTED_PATHS) {
    if (re.test(file)) ask(`${what}(${file})를 고치려 합니다`);
  }
} else if (tool === 'Bash' || tool === 'PowerShell') {
  const cmd = String(ti.command ?? '').replace(/\\/g, '/');
  if (ALWAYS_ASK.test(cmd)) ask('등고선을 다시 잠그거나 잠금을 끄는 명령입니다');
  // 출력 버리기·합치기(2>&1, >/dev/null, >$null)는 쓰기로 보지 않는다
  const bare = cmd.replace(/\d*>&\d+/g, '').replace(/\d*>\s*(\/dev\/null|\$null|NUL)\b/gi, '');
  const word = bare.match(PROTECTED_WORDS);
  if (word && WRITE_OPS.test(bare)) ask(`셸 명령이 등고선 관련 대상(${word[0]})을 바꿀 수 있습니다`);
}
process.exit(0);
