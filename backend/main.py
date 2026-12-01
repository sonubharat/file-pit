"""FastAPI backend for local, privacy-focused PDF compression."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from urllib.parse import quote

from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from compressor import CompressionLevel, compress_pdf

app = FastAPI(
    title="Local PDF Compressor API",
    description="Privacy-focused local PDF structural optimization & image downsampling",
    version="1.0.0",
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
def health_check() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/compress")
async def compress_endpoint(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    level: CompressionLevel = Form(CompressionLevel.BALANCED),
) -> FileResponse:
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        if file.content_type != "application/pdf":
            raise HTTPException(status_code=400, detail="Only PDF files are supported.")

    contents = await file.read()
    if not contents:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    if not contents.lstrip().startswith(b"%PDF"):
        raise HTTPException(status_code=400, detail="Invalid PDF file header.")

    fd_in, raw_in_path = tempfile.mkstemp(suffix=".pdf", prefix="pdfcomp_in_")
    fd_out, raw_out_path = tempfile.mkstemp(suffix=".pdf", prefix="pdfcomp_out_")
    os.close(fd_in)
    os.close(fd_out)

    in_path = Path(raw_in_path)
    out_path = Path(raw_out_path)

    try:
        in_path.write_bytes(contents)
        result = compress_pdf(in_path, out_path, level=level)
    except HTTPException:
        _cleanup_files(in_path, out_path)
        raise
    except Exception as exc:
        _cleanup_files(in_path, out_path)
        raise HTTPException(status_code=500, detail=f"Compression failed: {exc}") from exc

    # Clean up input immediately and output right after FileResponse finishes streaming
    _cleanup_files(in_path)
    background_tasks.add_task(_cleanup_files, out_path)

    orig_stem = Path(file.filename or "document.pdf").stem
    download_name = f"{orig_stem}_compressed_{level.value}.pdf"
    encoded_name = quote(download_name)

    return FileResponse(
        path=str(out_path),
        media_type="application/pdf",
        headers={
            "Content-Disposition": f"attachment; filename=\"{download_name}\"; filename*=UTF-8''{encoded_name}",
            "X-Original-Size": str(result.original_size),
            "X-Compressed-Size": str(result.compressed_size),
            "X-Reduction-Percent": f"{result.reduction_percent:.2f}",
            "X-Pages": str(result.pages),
            "X-Images-Optimized": str(result.images_optimized),
        },
    )
