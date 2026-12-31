# tts-designer Skills

[한국어 문서](./README.ko.md)

Portable agent skills for `tts-designer`. `tts-voice-casting`, `tts-voice-street-casting`, and `tts-run` require the `tts-designer` MCP server (`/mcp`, `MCP_ENABLED=true`), while `tts-voice-scout` runs standalone without MCP.

## Included skills

| Skill | Input | Workflow |
|---|---|---|
| [`tts-voice-casting`](./tts-voice-casting/SKILL.md) | Vocal brief or guided interview | Craft English `VoiceDesign` instructions, audition, listen-verify, lock via `design_voice` (optional avatar). |
| [`tts-voice-scout`](./tts-voice-scout/SKILL.md) | Local file or YouTube/web URL | Standalone (no MCP): extract 20-40s solo speech, measure acoustic metrics (`ref_profile.json`), and output a `VoiceDesign` prompt. |
| [`tts-voice-street-casting`](./tts-voice-street-casting/SKILL.md) | Local file, URL, or `tts-voice-scout` profile | Run quantitative acoustic profiling + hybrid numeric/listening `VoiceDesign` audition loop into a clean original clone profile. |
| [`tts-run`](./tts-run/SKILL.md) | Script + profile ID or voice brief | Synthesize short or long scripts (MP3/WAV/FLAC, optional Whisper timestamps) and listen-verify. |

## Global installation

Inside this repository, `.agents/skills/` is already symlinked for automatic workspace discovery. To install globally for other projects:

```bash
# Antigravity / Gemini CLI
ln -s "$(pwd)/skills/tts-voice-casting" ~/.gemini/config/skills/tts-voice-casting
ln -s "$(pwd)/skills/tts-voice-scout" ~/.gemini/config/skills/tts-voice-scout
ln -s "$(pwd)/skills/tts-voice-street-casting" ~/.gemini/config/skills/tts-voice-street-casting
ln -s "$(pwd)/skills/tts-run" ~/.gemini/config/skills/tts-run

# Claude Code
ln -s "$(pwd)/skills/tts-voice-casting" ~/.claude/skills/tts-voice-casting
ln -s "$(pwd)/skills/tts-voice-scout" ~/.claude/skills/tts-voice-scout
ln -s "$(pwd)/skills/tts-voice-street-casting" ~/.claude/skills/tts-voice-street-casting
ln -s "$(pwd)/skills/tts-run" ~/.claude/skills/tts-run

# Codex / .agents-compatible workspace
ln -s "$(pwd)/skills/tts-voice-casting" ~/.codex/skills/tts-voice-casting
ln -s "$(pwd)/skills/tts-voice-scout" ~/.codex/skills/tts-voice-scout
ln -s "$(pwd)/skills/tts-voice-street-casting" ~/.codex/skills/tts-voice-street-casting
ln -s "$(pwd)/skills/tts-run" ~/.codex/skills/tts-run
```
