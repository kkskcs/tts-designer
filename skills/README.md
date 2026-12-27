# tts-designer Skills

Portable, self-contained agent skills for `tts-designer`. Every skill requires the `tts-designer` MCP server (`/mcp`, `MCP_ENABLED=true`) to be connected in your agent session.

## Included Skills

- **[`tts-voice-casting`](./tts-voice-casting/SKILL.md)**: **신규 보이스 프로필 캐스팅** — 자연어 뉘앙스·요구사항(또는 가이드 인터뷰)을 바탕으로 영어 음향 지시문을 작성해 `VoiceDesign` 오디션 → 직접 청취 검증 → `design_voice` 클론 고정(+선택 아바타 썸네일)까지 수행합니다.
- **[`tts-voice-street-casting`](./tts-voice-street-casting/SKILL.md)**: **영상/오디오 스타일 스카우트 캐스팅** — 로컬 영상·오디오나 YouTube/웹 URL에서 10~20초 솔로 음성 구간을 추출해 5축 음향 분석 후, 반복 오디션과 A/B 비교 청취를 거쳐 원본을 직접 클론하지 않고 깨끗한 스튜디오 품질의 새 오리지널 프로필을 만듭니다.
- **[`tts-run`](./tts-run/SKILL.md)**: **대본 → 오디오 즉시 생성** — 대본과 기존 프로필 ID(또는 보이스 묘사)를 받아 카탈로그 조회 또는 즉석 보이스 생성 후 단문/장문 합성(`MP3` 등 + 선택 Whisper 단어 타임스탬프) 및 청취 검증까지 한 번에 처리합니다.

## Harness Installation

Inside this repository, `.agents/skills/tts-voice-casting`, `.agents/skills/tts-voice-street-casting`, and `.agents/skills/tts-run` are already symlinked for automatic workspace discovery.

To install into an external harness globally (so you can use them in any project):

```bash
# Antigravity / Gemini CLI
ln -s "$(pwd)/skills/tts-voice-casting" ~/.gemini/config/skills/tts-voice-casting
ln -s "$(pwd)/skills/tts-voice-street-casting" ~/.gemini/config/skills/tts-voice-street-casting
ln -s "$(pwd)/skills/tts-run" ~/.gemini/config/skills/tts-run

# Claude Code
ln -s "$(pwd)/skills/tts-voice-casting" ~/.claude/skills/tts-voice-casting
ln -s "$(pwd)/skills/tts-voice-street-casting" ~/.claude/skills/tts-voice-street-casting
ln -s "$(pwd)/skills/tts-run" ~/.claude/skills/tts-run

# Codex / .agents-compatible workspace
ln -s "$(pwd)/skills/tts-voice-casting" ~/.codex/skills/tts-voice-casting
ln -s "$(pwd)/skills/tts-voice-street-casting" ~/.codex/skills/tts-voice-street-casting
ln -s "$(pwd)/skills/tts-run" ~/.codex/skills/tts-run
```
