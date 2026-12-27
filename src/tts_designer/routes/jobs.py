"""Async speech job queue, status, audio, timings, and chunk preview routes."""

from __future__ import annotations

from fastapi import FastAPI, HTTPException, Query, Request, Response, status
from fastapi.responses import FileResponse

from tts_designer.audio import MEDIA_TYPES
from tts_designer.routes import AppContext
from tts_designer.schemas import JobListResponse, SpeechJobRequest, SpeechJobStatusResponse


def register_job_routes(application: FastAPI, ctx: AppContext) -> None:
    def _parse_job_ids(raw_ids: list[str] | None) -> list[str] | None:
        if not raw_ids:
            return None
        parsed: list[str] = []
        for entry in raw_ids:
            for part in str(entry).split(","):
                clean = part.strip()
                if clean:
                    parsed.append(clean)
        return parsed or None

    def _get_job_audio_response(job_id: str):
        job = ctx.job_store.get(job_id)
        if job is None or job.status != "done" or job.result is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job audio not found.")
        if job.audio_bytes is not None:
            return Response(
                content=job.audio_bytes,
                media_type=MEDIA_TYPES[job.result.format],
                headers={"Cache-Control": "no-cache"},
            )
        if job.result.history_id:
            audio_path = ctx.hist_store.get_audio_path(job.result.history_id)
            if audio_path is not None:
                return FileResponse(
                    audio_path,
                    media_type=MEDIA_TYPES[job.result.format],
                    headers={"Cache-Control": "no-cache"},
                )
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job audio not found.")

    def _get_job_chunk_audio_response(job_id: str, chunk_index: int):
        job = ctx.job_store.get(job_id)
        if job is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Job not found.",
            )
        with job.chunks_lock:
            wav_bytes = job.chunk_wavs.get(chunk_index)
        if wav_bytes is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Chunk preview is not available.",
            )
        return Response(
            content=wav_bytes,
            media_type="audio/wav",
            headers={"Cache-Control": "no-store"},
        )

    def _get_job_timings_payload(job_id: str) -> dict:
        job = ctx.job_store.get(job_id)
        if job is None or job.status != "done" or job.timings_payload is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job timings not found.")
        return job.timings_payload

    @application.get(
        "/v1/jobs",
        response_model=JobListResponse,
        tags=["TTS API"],
        summary="List active (running/queued) and recently finished speech jobs",
    )
    async def api_list_speech_jobs(
        request: Request,
        include_recent: bool = Query(default=False),
        limit: int = Query(default=20, ge=1, le=500),
        ids: list[str] | None = Query(default=None),
    ) -> JobListResponse:
        return ctx.job_store.list_response(
            root_path=ctx.request_root_path(request),
            url_prefix="/v1",
            include_recent=include_recent,
            limit=limit,
            ids=_parse_job_ids(ids),
        )

    @application.post(
        "/v1/jobs/speech",
        status_code=status.HTTP_202_ACCEPTED,
        response_model=SpeechJobStatusResponse,
        tags=["TTS API"],
        summary="Start an async speech synthesis job",
    )
    async def api_create_speech_job(
        request: Request,
        payload: SpeechJobRequest,
    ) -> SpeechJobStatusResponse:
        job = ctx.job_store.start_job(payload, source="api")
        return ctx.job_store.to_response(
            job,
            root_path=ctx.request_root_path(request),
            url_prefix="/v1",
        )

    @application.get(
        "/v1/jobs/{job_id}",
        response_model=SpeechJobStatusResponse,
        tags=["TTS API"],
        summary="Get async speech job status, progress, and download URLs",
    )
    async def api_get_speech_job(
        request: Request,
        job_id: str,
    ) -> SpeechJobStatusResponse:
        job = ctx.job_store.get(job_id)
        if job is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found.")
        return ctx.job_store.to_response(
            job,
            root_path=ctx.request_root_path(request),
            url_prefix="/v1",
        )

    @application.get(
        "/v1/jobs/{job_id}/audio",
        tags=["TTS API"],
        summary="Download completed async speech job audio",
    )
    async def api_get_speech_job_audio(job_id: str):
        return _get_job_audio_response(job_id)

    @application.get(
        "/v1/jobs/{job_id}/timings",
        tags=["TTS API"],
        summary="Get completed async speech job word timestamps JSON",
    )
    async def api_get_speech_job_timings(job_id: str) -> dict:
        return _get_job_timings_payload(job_id)

    @application.post(
        "/v1/jobs/{job_id}/cancel",
        response_model=SpeechJobStatusResponse,
        tags=["TTS API"],
        summary="Cancel a queued or running speech job",
    )
    async def api_cancel_speech_job(
        request: Request,
        job_id: str,
    ) -> SpeechJobStatusResponse:
        job = ctx.job_store.cancel_job(job_id)
        if job is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found.")
        return ctx.job_store.to_response(
            job,
            root_path=ctx.request_root_path(request),
            url_prefix="/v1",
        )

    @application.delete(
        "/v1/jobs/{job_id}",
        response_model=SpeechJobStatusResponse,
        tags=["TTS API"],
        summary="Cancel a queued or running speech job",
    )
    async def api_delete_speech_job(
        request: Request,
        job_id: str,
    ) -> SpeechJobStatusResponse:
        return await api_cancel_speech_job(request, job_id)

    @application.get(
        "/admin/jobs",
        response_model=JobListResponse,
        include_in_schema=False,
    )
    async def admin_list_speech_jobs(
        request: Request,
        include_recent: bool = Query(default=False),
        limit: int = Query(default=20, ge=1, le=500),
        ids: list[str] | None = Query(default=None),
    ) -> JobListResponse:
        return ctx.job_store.list_response(
            root_path=ctx.request_root_path(request),
            url_prefix="/admin",
            include_recent=include_recent,
            limit=limit,
            ids=_parse_job_ids(ids),
        )

    @application.post(
        "/admin/jobs/speech",
        status_code=status.HTTP_202_ACCEPTED,
        response_model=SpeechJobStatusResponse,
        include_in_schema=False,
    )
    async def admin_create_speech_job(
        request: Request,
        payload: SpeechJobRequest,
    ) -> SpeechJobStatusResponse:
        job = ctx.job_store.start_job(payload, source="studio")
        return ctx.job_store.to_response(
            job,
            root_path=ctx.request_root_path(request),
            url_prefix="/admin",
        )

    @application.get(
        "/admin/jobs/{job_id}",
        response_model=SpeechJobStatusResponse,
        include_in_schema=False,
    )
    async def admin_get_speech_job(
        request: Request,
        job_id: str,
    ) -> SpeechJobStatusResponse:
        job = ctx.job_store.get(job_id)
        if job is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found.")
        return ctx.job_store.to_response(
            job,
            root_path=ctx.request_root_path(request),
            url_prefix="/admin",
        )

    @application.post(
        "/admin/jobs/{job_id}/cancel",
        response_model=SpeechJobStatusResponse,
        include_in_schema=False,
    )
    async def admin_cancel_speech_job(
        request: Request,
        job_id: str,
    ) -> SpeechJobStatusResponse:
        job = ctx.job_store.cancel_job(job_id)
        if job is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found.")
        return ctx.job_store.to_response(
            job,
            root_path=ctx.request_root_path(request),
            url_prefix="/admin",
        )

    @application.delete(
        "/admin/jobs/{job_id}",
        response_model=SpeechJobStatusResponse,
        include_in_schema=False,
    )
    async def admin_delete_speech_job(
        request: Request,
        job_id: str,
    ) -> SpeechJobStatusResponse:
        return await admin_cancel_speech_job(request, job_id)

    @application.get(
        "/admin/jobs/{job_id}/audio",
        include_in_schema=False,
    )
    async def admin_get_speech_job_audio(job_id: str):
        return _get_job_audio_response(job_id)

    @application.get(
        "/admin/jobs/{job_id}/timings",
        include_in_schema=False,
    )
    async def admin_get_speech_job_timings(job_id: str) -> dict:
        return _get_job_timings_payload(job_id)

    @application.get(
        "/admin/jobs/{job_id}/chunks/{chunk_index}",
        include_in_schema=False,
    )
    async def admin_get_speech_job_chunk_audio(job_id: str, chunk_index: int):
        return _get_job_chunk_audio_response(job_id, chunk_index)
