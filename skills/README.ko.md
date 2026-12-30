# tts-designer 스킬 가이드

[English](./README.md)

`tts-designer`용 휴대용 에이전트 스킬 모음입니다. 모든 스킬은 `tts-designer` MCP 서버(`/mcp`, `MCP_ENABLED=true`) 연결이 필요합니다.

## 포함된 스킬

| 스킬 | 입력 | 워크플로우 |
|---|---|---|
| [`tts-voice-casting`](./tts-voice-casting/SKILL.md) | 목소리 묘사 또는 가이드 인터뷰 | 영어 `VoiceDesign` 지시문 작성, 오디션, 직접 청취 검증, `design_voice` 클론 고정 (선택 아바타 포함). |
| [`tts-voice-street-casting`](./tts-voice-street-casting/SKILL.md) | 로컬 파일 또는 YouTube/웹 URL | 10-20초 솔로 음성 추출 및 5축 음향 분석 후 반복 A/B 오디션으로 원본 복제 없는 새 프로필 생성. |
| [`tts-run`](./tts-run/SKILL.md) | 대본 + 프로필 ID 또는 목소리 묘사 | 단문·장문 대본을 완성 오디오(MP3/WAV/FLAC, 선택 Whisper 타임스탬프)로 합성 및 청취 검증. |

## 전역 설치

이 저장소 안에서는 `.agents/skills/`가 심볼릭 링크로 이미 연결되어 있습니다. 다른 프로젝트에서도 전역으로 쓰려면 아래 명령어로 링크를 거세요:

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
