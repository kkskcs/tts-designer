# tts-designer Skills

[한국어 문서](./README.ko.md)

Portable, self-contained agent skills for `tts-designer`. Every skill requires the `tts-designer` MCP server (`/mcp`, `MCP_ENABLED=true`) to be connected in your agent session.

## Included skills

- [`tts-voice-casting`](./tts-voice-casting/SKILL.md): Cast a new voice profile from natural-language nuances or a guided interview using English acoustic `VoiceDesign` auditions, direct audio review, and `design_voice` clone locking (with optional avatar thumbnail).
- [`tts-voice-street-casting`](./tts-voice-street-casting/SKILL.md): Scout vocal style from a local file or YouTube/web URL, run 5-axis acoustic analysis on a 10-20s solo speech clip, and iterate A/B `VoiceDesign` auditions into a clean original clone profile without direct cloning.
- [`tts-run`](./tts-run/SKILL.md): Synthesize a script into finished audio (MP3, WAV, FLAC, etc.) with optional Whisper word timestamps using an existing profile ID or a fresh voice description.

## Harness installation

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
