# tts-designer 스킬 가이드

[English](./README.md)

`tts-designer`용 휴대용 에이전트 스킬 모음입니다. 모든 스킬은 에이전트 세션에 `tts-designer` MCP 서버(`/mcp`, `MCP_ENABLED=true`)가 연결되어 있어야 동작합니다.

## 포함된 스킬

- [`tts-voice-casting`](./tts-voice-casting/SKILL.md): 신규 보이스 프로필 캐스팅. 자연어 뉘앙스나 가이드 인터뷰를 바탕으로 영어 음향 지시문을 작성해 `VoiceDesign` 오디션, 직접 청취 검증, `design_voice` 클론 고정(선택 아바타 썸네일 포함)까지 수행합니다.
- [`tts-voice-street-casting`](./tts-voice-street-casting/SKILL.md): 영상·오디오 스타일 스카우트 캐스팅. 로컬 파일이나 YouTube·웹 URL에서 10-20초 솔로 음성 구간을 추출해 5축 음향 분석을 거친 뒤, 반복 오디션과 A/B 비교 청취로 원본을 직접 클론하지 않는 스튜디오 품질의 새 프로필을 만듭니다.
- [`tts-run`](./tts-run/SKILL.md): 대본 즉시 합성. 대본과 기존 프로필 ID(또는 보이스 묘사)를 받아 카탈로그 조회나 즉석 보이스 생성 후 단문·장문 합성(MP3 등, 선택 Whisper 단어 타임스탬프)과 청취 검증을 처리합니다.

## 하네스 설치 방법

이 저장소 안에서는 `.agents/skills/tts-voice-casting`, `.agents/skills/tts-voice-street-casting`, `.agents/skills/tts-run`이 이미 심볼릭 링크로 연결되어 있어 바로 인식됩니다.

다른 프로젝트에서도 전역으로 사용하려면 아래 명령어로 링크를 거세요:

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
