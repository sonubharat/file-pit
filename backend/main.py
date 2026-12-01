"""FastAPI backend for local, privacy-focused multi-format file compression."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from urllib.parse import quote

from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from compressor import (
    AUDIO_EXTS,
    FONT_EXTS,
    IMAGE_EXTS,
    OFFICE_EXTS,
    VIDEO_EXTS,
    CompressionLevel,
    compress_any_file,
)

SUPPORTED_EXTS = {".pdf"} | IMAGE_EXTS | VIDEO_EXTS | AUDIO_EXTS | OFFICE_EXTS | FONT_EXTS

app = FastAPI(
    title="Local File Compressor API",
    description="Privacy-focused local compression for PDFs, images, videos, audio, documents, and fonts.",
    version="2.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=[
        "X-Original-Size",
        "X-Compressed-Size",
        "X-Reduction-Percent",
        "X-Pages",
        "X-Images-Optimized",
        "X-Media-Category",
        "X-Output-Filename",
        "Content-Disposition",
    ],
)


def _cleanup_files(*paths: Path) -> None:
    """Delete temporary files immediately after serving the response."""
    for path in paths:
        try:
            if path.exists():
                path.unlink()
        except OSError:
            pass


@app.get("/api/health")
def health_check() -> dict[str, object]:
    return {
        "status": "ok",
        "supported_extensions": sorted(SUPPORTED_EXTS),
    }


@app.post("/api/compress")
async def compress_endpoint(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    level: CompressionLevel = Form(CompressionLevel.BALANCED),
) -> FileResponse:
    filename = file.filename or "upload.pdf"
    ext = Path(filename).suffix.lower()
    if ext not in SUPPORTED_EXTS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type '{ext}'. Supported: {', '.join(sorted(SUPPORTED_EXTS))}",
        )

    contents = await file.read()
    if not contents:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    if ext == ".pdf" and not contents.lstrip().startswith(b"%PDF"):
        raise HTTPException(status_code=400, detail="Invalid PDF file header.")

    fd_in, raw_in_path = tempfile.mkstemp(suffix=ext, prefix="comp_in_")
    fd_out, raw_out_path = tempfile.mkstemp(suffix=ext, prefix="comp_out_")
    os.close(fd_in)
    os.close(fd_out)

    in_path = Path(raw_in_path)
    out_path_base = Path(raw_out_path)
    actual_out_path = out_path_base

    try:
        in_path.write_bytes(contents)
        result = compress_any_file(in_path, out_path_base, level=level)
        actual_out_path = out_path_base.with_suffix(result.output_ext)
    except HTTPException:
        _cleanup_files(in_path, out_path_base, actual_out_path)
        raise
    except Exception as exc:
        _cleanup_files(in_path, out_path_base, actual_out_path)
        raise HTTPException(status_code=500, detail=f"Compression failed: {exc}") from exc

    # Clean up input (and unused base placeholder if extension changed) immediately
    _cleanup_files(in_path)
    if actual_out_path != out_path_base:
        _cleanup_files(out_path_base)
    background_tasks.add_task(_cleanup_files, actual_out_path)

    orig_stem = Path(filename).stem
    download_name = f"{orig_stem}_compressed_{level.value}{result.output_ext}"
    encoded_name = quote(download_name)

    return FileResponse(
        path=str(actual_out_path),
        media_type=result.media_type,
        headers={
            "Content-Disposition": f"attachment; filename=\"{download_name}\"; filename*=UTF-8''{encoded_name}",
            "X-Original-Size": str(result.original_size),
            "X-Compressed-Size": str(result.compressed_size),
            "X-Reduction-Percent": f"{result.reduction_percent:.2f}",
            "X-Pages": str(result.pages),
            "X-Images-Optimized": str(result.images_optimized),
            "X-Media-Category": result.category,
            "X-Output-Filename": download_name,
        },
    )
