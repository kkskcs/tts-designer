"""Thin Typer CLI wrapper for serving, testing voices, and managing the TTS server."""

from __future__ import annotations

import asyncio
import base64
import json
from pathlib import Path
from typing import Optional

import httpx
import typer
import uvicorn

from tts_designer.audio import AudioFormat
from tts_designer.backends import apply_backend_model_defaults, resolve_backend
from tts_designer.config import get_settings, normalize_root_path
from tts_designer.engine import TTSEngine
from tts_designer.manager import ModelManager
from tts_designer.schemas import SpeechRequest, SpeechWithTimingsRequest
from tts_designer.voices import VoiceRegistry

app = typer.Typer(
    name="tts-designer",
    help="Local Apple Silicon TTS server and test CLI (Qwen3-TTS + mlx-whisper).",
    no_args_is_help=True,
)


@app.command()
def serve(
    host: Optional[str] = typer.Option(None, help="Bind host (defaults to TTS_HOST)."),
    port: Optional[int] = typer.Option(None, help="Bind port (defaults to TTS_PORT)."),
    root_path: Optional[str] = typer.Option(
        None,
        "--root-path",
        help="URL path prefix when served behind a reverse proxy (defaults to TTS_ROOT_PATH).",
    ),
    reload: bool = typer.Option(False, help="Enable uvicorn auto-reload for development."),
) -> None:
    """Start the FastAPI TTS server."""
    settings = get_settings()
    effective_root_path = normalize_root_path(
        root_path if root_path is not None else settings.tts_root_path
    )
    uvicorn.run(
        "tts_designer.server:create_app",
        factory=True,
        host=host or settings.tts_host,
        port=port or settings.tts_port,
        root_path=effective_root_path,
        proxy_headers=True,
        reload=reload,
    )


@app.command()
def speak(
    text: str = typer.Argument(..., help="Text to synthesize."),
    voice: str = typer.Option("sohee", "--voice", "-v", help="Voice profile ID."),
    output: Path = typer.Option(Path("outputs/output.mp3"), "--output", "-o", help="Output file path."),
    fmt: AudioFormat = typer.Option("mp3", "--format", "-f", help="Audio format (mp3, wav, opus, aac, flac, pcm)."),
    speed: float = typer.Option(1.0, "--speed", "-s", help="Speech speed (0.25 to 4.0)."),
    instruct: Optional[str] = typer.Option(None, "--instruct", "-i", help="Style/emotion instruction."),
    language: Optional[str] = typer.Option(None, "--language", "-l", help="Language override (e.g. Korean, English)."),
    timings: bool = typer.Option(False, "--timings", "-t", help="Also extract Whisper word timestamps."),
    url: Optional[str] = typer.Option(None, "--url", help="Server base URL (defaults to http://127.0.0.1:TTS_PORT)."),
    local: bool = typer.Option(False, "--local", help="Run in-process without the HTTP server."),
) -> None:
    """Synthesize speech via the running HTTP server (or --local in-process)."""
    settings = get_settings()
    output.parent.mkdir(parents=True, exist_ok=True)

    if local:
        async def _run_local() -> None:
            backend = resolve_backend(settings.tts_backend)
            apply_backend_model_defaults(settings, backend)
            mgr = ModelManager(idle_timeout_seconds=0.0, backend=backend)
            reg = VoiceRegistry(settings.effective_data_root())
            eng = TTSEngine(settings, mgr, reg, backend=backend)
            try:
                if timings:
                    resp = await eng.synthesize_with_timings(
                        SpeechWithTimingsRequest(
                            input=text,
                            voice=voice,
                            response_format=fmt,
                            speed=speed,
                            instructions=instruct,
                            language=language,
                        )
                    )
                    output.write_bytes(base64.b64decode(resp.audio_base64))
                    timings_path = output.with_suffix(output.suffix + ".timings.json")
                    timings_path.write_text(
                        json.dumps(resp.model_dump(exclude={"audio_base64"}), ensure_ascii=False, indent=2),
                        encoding="utf-8",
                    )
                    typer.echo(f"Saved {output} ({resp.duration_sec:.2f}s) and {timings_path}")
                    for w in resp.words:
                        typer.echo(f"  [{w.start:6.2f}s - {w.end:6.2f}s] {w.word}")
                else:
                    res = await eng.synthesize(
                        SpeechRequest(
                            input=text,
                            voice=voice,
                            response_format=fmt,
                            speed=speed,
                            instructions=instruct,
                            language=language,
                        )
                    )
                    output.write_bytes(res.encoded_bytes)
                    typer.echo(f"Saved {output} ({res.duration_sec:.2f}s, voice={res.voice})")
            finally:
                reg.close()
                await mgr.shutdown()

        asyncio.run(_run_local())
        return

    base_url = (url or f"http://127.0.0.1:{settings.tts_port}").rstrip("/")
    payload = {
        "model": "qwen3-tts",
        "input": text,
        "voice": voice,
        "response_format": fmt,
        "speed": speed,
        "instructions": instruct,
        "language": language,
    }

    with httpx.Client(timeout=300.0) as client:
        if timings:
            r = client.post(f"{base_url}/v1/audio/speech-with-timings", json=payload)
            r.raise_for_status()
            data = r.json()
            output.write_bytes(base64.b64decode(data["audio_base64"]))
            timings_path = output.with_suffix(output.suffix + ".timings.json")
            meta = {k: v for k, v in data.items() if k != "audio_base64"}
            timings_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
            typer.echo(f"Saved {output} ({data['duration_sec']:.2f}s) and {timings_path}")
            for w in data.get("words", []):
                typer.echo(f"  [{w['start']:6.2f}s - {w['end']:6.2f}s] {w['word']}")
        else:
            r = client.post(f"{base_url}/v1/audio/speech", json=payload)
            r.raise_for_status()
            output.write_bytes(r.content)
            dur = r.headers.get("X-Audio-Duration", "?")
            typer.echo(f"Saved {output} ({dur}s)")


@app.command()
def voices(
    url: Optional[str] = typer.Option(None, "--url", help="Server base URL."),
    local: bool = typer.Option(False, "--local", help="Read voice profiles directly from local data folder without HTTP."),
) -> None:
    """List configured voice profiles."""
    settings = get_settings()
    if local:
        reg = VoiceRegistry(settings.effective_data_root())
        try:
            for p in reg.list_profiles():
                ready, err = reg.is_ready(p)
                status_str = "ready" if ready else f"not ready ({err})"
                typer.echo(f"  - {p.name} [{p.mode}, {p.language}] {status_str} :: {p.description}")
        finally:
            reg.close()
        return

    base_url = (url or f"http://127.0.0.1:{settings.tts_port}").rstrip("/")
    r = httpx.get(f"{base_url}/v1/voices", timeout=10.0)
    r.raise_for_status()
    data = r.json()
    for v in data["voices"]:
        status_str = "ready" if v["ready"] else f"not ready ({v.get('error')})"
        typer.echo(f"  - {v['name']} [{v['mode']}, {v['language']}] {status_str} :: {v['description']}")


@app.command()
def health(
    url: Optional[str] = typer.Option(None, "--url", help="Server base URL."),
) -> None:
    """Check server health and loaded model status."""
    settings = get_settings()
    base_url = (url or f"http://127.0.0.1:{settings.tts_port}").rstrip("/")
    r = httpx.get(f"{base_url}/health", timeout=5.0)
    r.raise_for_status()
    typer.echo(json.dumps(r.json(), ensure_ascii=False, indent=2))


@app.command()
def unload(
    url: Optional[str] = typer.Option(None, "--url", help="Server base URL."),
) -> None:
    """Immediately unload cached TTS and Whisper models from RAM."""
    settings = get_settings()
    base_url = (url or f"http://127.0.0.1:{settings.tts_port}").rstrip("/")
    r = httpx.post(
        f"{base_url}/admin/unload",
        timeout=30.0,
    )
    r.raise_for_status()
    typer.echo(json.dumps(r.json(), ensure_ascii=False, indent=2))
