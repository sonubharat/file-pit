"""Universal local file compression engine: PDF, Image, Video, Audio, Office Docs, and Fonts."""

from __future__ import annotations

import io
import shutil
import subprocess
import zipfile
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Dict, Tuple

import fitz  # PyMuPDF
import imageio_ffmpeg
from fontTools.ttLib import TTFont
from PIL import Image, ImageOps


class CompressionLevel(str, Enum):
    LOW = "low"
    BALANCED = "balanced"
    AGGRESSIVE = "aggressive"


@dataclass(frozen=True)
class TierConfig:
    target_dpi: int | None
    jpeg_quality: int | None


TIER_CONFIGS: Dict[CompressionLevel, TierConfig] = {
    CompressionLevel.LOW: TierConfig(target_dpi=None, jpeg_quality=None),
    CompressionLevel.BALANCED: TierConfig(target_dpi=150, jpeg_quality=75),
    CompressionLevel.AGGRESSIVE: TierConfig(target_dpi=96, jpeg_quality=50),
}

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tiff", ".tif", ".gif"}
VIDEO_EXTS = {".mp4", ".mov", ".webm", ".mkv", ".avi", ".m4v"}
AUDIO_EXTS = {".mp3", ".wav", ".flac", ".m4a", ".ogg", ".aac"}
OFFICE_EXTS = {".docx", ".pptx", ".xlsx"}
FONT_EXTS = {".ttf", ".otf", ".woff", ".woff2"}

MEDIA_TYPES: Dict[str, Tuple[str, str]] = {
    ".pdf": ("application/pdf", "pdf"),
    ".jpg": ("image/jpeg", "image"),
    ".jpeg": ("image/jpeg", "image"),
    ".png": ("image/png", "image"),
    ".webp": ("image/webp", "image"),
    ".bmp": ("image/bmp", "image"),
    ".tiff": ("image/tiff", "image"),
    ".tif": ("image/tiff", "image"),
    ".gif": ("image/gif", "image"),
    ".mp4": ("video/mp4", "video"),
    ".mov": ("video/mp4", "video"),
    ".m4v": ("video/mp4", "video"),
    ".mkv": ("video/mp4", "video"),
    ".avi": ("video/mp4", "video"),
    ".webm": ("video/webm", "video"),
    ".mp3": ("audio/mpeg", "audio"),
    ".wav": ("audio/mpeg", "audio"),
    ".flac": ("audio/flac", "audio"),
    ".m4a": ("audio/mp4", "audio"),
    ".aac": ("audio/aac", "audio"),
    ".ogg": ("audio/ogg", "audio"),
    ".docx": ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", "document"),
    ".pptx": ("application/vnd.openxmlformats-officedocument.presentationml.presentation", "document"),
    ".xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "document"),
    ".ttf": ("font/woff2", "font"),
    ".otf": ("font/woff2", "font"),
    ".woff": ("font/woff2", "font"),
    ".woff2": ("font/woff2", "font"),
}


@dataclass
class CompressionResult:
    original_size: int
    compressed_size: int
    reduction_percent: float
    level: CompressionLevel
    category: str
    output_ext: str
    media_type: str
    pages: int = 0
    images_optimized: int = 0


def _build_result(
    original_size: int,
    output_path: Path,
    level: CompressionLevel,
    category: str,
    media_type: str,
    pages: int = 0,
    images_optimized: int = 0,
) -> CompressionResult:
    compressed_size = output_path.stat().st_size
    reduction = ((original_size - compressed_size) / original_size) * 100.0 if original_size > 0 else 0.0
    return CompressionResult(
        original_size=original_size,
        compressed_size=compressed_size,
        reduction_percent=round(reduction, 2),
        level=level,
        category=category,
        output_ext=output_path.suffix.lower(),
        media_type=media_type,
        pages=pages,
        images_optimized=images_optimized,
    )


def _strip_metadata_and_thumbnails(doc: fitz.Document) -> None:
    """Remove document metadata, XMP XML metadata, and per-page thumbnails."""
    doc.set_metadata({})
    try:
        doc.del_xml_metadata()
    except Exception:
        pass

    for page in doc:
        try:
            thumb_key = doc.xref_get_key(page.xref, "Thumb")
            if thumb_key[0] != "null":
                doc.xref_set_key(page.xref, "Thumb", "null")
        except Exception:
            pass


def _collect_image_max_display_inches(doc: fitz.Document) -> Dict[int, Tuple[float, float]]:
    """Map each image xref to its largest rendered (width_in, height_in) across all pages."""
    max_dims: Dict[int, Tuple[float, float]] = {}
    for page in doc:
        for info in page.get_image_info(xrefs=True):
            xref = info.get("xref", 0)
            bbox = info.get("bbox")
            if not xref or not bbox:
                continue
            w_in = max(abs(bbox[2] - bbox[0]) / 72.0, 0.01)
            h_in = max(abs(bbox[3] - bbox[1]) / 72.0, 0.01)
            prev_w, prev_h = max_dims.get(xref, (0.0, 0.0))
            max_dims[xref] = (max(prev_w, w_in), max(prev_h, h_in))
    return max_dims


def _optimize_pdf_images(doc: fitz.Document, target_dpi: int, jpeg_quality: int) -> int:
    """Downsample PDF images exceeding target_dpi and re-encode RGB images to JPEG."""
    max_dims = _collect_image_max_display_inches(doc)
    processed_xrefs: set[int] = set()
    optimized_count = 0

    for page in doc:
        for img_tuple in page.get_images(full=True):
            xref, smask = img_tuple[0], img_tuple[1]
            if xref in processed_xrefs:
                continue
            processed_xrefs.add(xref)

            try:
                extracted = doc.extract_image(xref)
            except Exception:
                continue
            if not extracted or not extracted.get("image"):
                continue

            orig_bytes: bytes = extracted["image"]
            orig_ext: str = extracted.get("ext", "").lower()

            try:
                pil_img = Image.open(io.BytesIO(orig_bytes))
                pil_img.load()
            except Exception:
                continue

            px_w, px_h = pil_img.size
            if px_w <= 0 or px_h <= 0:
                continue

            w_in, h_in = max_dims.get(xref, (px_w / 72.0, px_h / 72.0))
            eff_dpi = max(px_w / w_in, px_h / h_in)

            needs_resize = eff_dpi > target_dpi
            if needs_resize:
                scale = target_dpi / eff_dpi
                pil_img = pil_img.resize(
                    (max(1, int(round(px_w * scale))), max(1, int(round(px_h * scale)))),
                    Image.Resampling.LANCZOS,
                )

            buf = io.BytesIO()
            if smask == 0 and pil_img.mode in ("RGB", "L", "CMYK", "P"):
                if pil_img.mode in ("CMYK", "P"):
                    pil_img = pil_img.convert("RGB")
                pil_img.save(buf, format="JPEG", quality=jpeg_quality, optimize=True, progressive=True)
            elif needs_resize or orig_ext not in ("jpg", "jpeg"):
                if pil_img.mode == "P":
                    pil_img = pil_img.convert("RGBA")
                pil_img.save(buf, format="PNG", optimize=True)
            else:
                continue

            new_bytes = buf.getvalue()
            if len(new_bytes) < len(orig_bytes) or needs_resize:
                try:
                    page.replace_image(xref, stream=new_bytes)
                    optimized_count += 1
                except Exception:
                    continue

    return optimized_count


def compress_pdf(
    input_path: Path,
    output_path: Path,
    level: CompressionLevel = CompressionLevel.BALANCED,
) -> CompressionResult:
    """Compress a PDF file according to the specified tier without rasterizing text."""
    original_size = input_path.stat().st_size
    config = TIER_CONFIGS[level]

    doc = fitz.open(str(input_path))
    try:
        pages = len(doc)
        _strip_metadata_and_thumbnails(doc)

        images_optimized = 0
        if config.target_dpi is not None and config.jpeg_quality is not None:
            images_optimized = _optimize_pdf_images(
                doc,
                target_dpi=config.target_dpi,
                jpeg_quality=config.jpeg_quality,
            )

        try:
            doc.subset_fonts()
        except Exception:
            pass

        doc.save(str(output_path), garbage=4, deflate=True, clean=True)
    finally:
        doc.close()

    return _build_result(
        original_size,
        output_path,
        level,
        category="pdf",
        media_type="application/pdf",
        pages=pages,
        images_optimized=images_optimized,
    )


def compress_image(input_path: Path, output_path: Path, level: CompressionLevel) -> CompressionResult:
    """Compress standalone images (JPG, PNG, WebP, BMP, TIFF, GIF) using Pillow."""
    original_size = input_path.stat().st_size
    ext = input_path.suffix.lower()

    with Image.open(input_path) as img:
        img = ImageOps.exif_transpose(img)
        if level == CompressionLevel.AGGRESSIVE and max(img.size) > 1920:
            img.thumbnail((1920, 1920), Image.Resampling.LANCZOS)
        elif level == CompressionLevel.BALANCED and max(img.size) > 2560:
            img.thumbnail((2560, 2560), Image.Resampling.LANCZOS)

        buf = io.BytesIO()
        if ext in (".jpg", ".jpeg"):
            quality = 92 if level == CompressionLevel.LOW else (75 if level == CompressionLevel.BALANCED else 50)
            if img.mode not in ("RGB", "L"):
                img = img.convert("RGB")
            img.save(buf, format="JPEG", quality=quality, optimize=True, progressive=True)
            out_path = output_path.with_suffix(".jpg")
            media_type = "image/jpeg"
        elif ext == ".webp":
            quality = 92 if level == CompressionLevel.LOW else (75 if level == CompressionLevel.BALANCED else 50)
            img.save(buf, format="WEBP", quality=quality, method=6)
            out_path = output_path.with_suffix(".webp")
            media_type = "image/webp"
        elif ext in (".png", ".bmp", ".tiff", ".tif"):
            if level == CompressionLevel.LOW:
                img.save(buf, format="PNG", optimize=True)
                out_path = output_path.with_suffix(".png")
                media_type = "image/png"
            else:
                quality = 80 if level == CompressionLevel.BALANCED else 55
                img.save(buf, format="WEBP", quality=quality, method=6)
                out_path = output_path.with_suffix(".webp")
                media_type = "image/webp"
        else:
            # GIF
            img.save(buf, format="GIF", optimize=True)
            out_path = output_path.with_suffix(".gif")
            media_type = "image/gif"

    data = buf.getvalue()
    if len(data) < original_size:
        out_path.write_bytes(data)
    else:
        out_path = output_path.with_suffix(ext)
        shutil.copyfile(input_path, out_path)
        media_type = MEDIA_TYPES.get(ext, ("application/octet-stream", "image"))[0]

    return _build_result(original_size, out_path, level, category="image", media_type=media_type, images_optimized=1)


def _run_ffmpeg(args: list[str]) -> None:
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    proc = subprocess.run(
        [ffmpeg_exe, "-y", *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="replace")[-400:]
        raise RuntimeError(f"FFmpeg failed: {err}")


def compress_video(input_path: Path, output_path: Path, level: CompressionLevel) -> CompressionResult:
    """Compress video files (MP4, MOV, WebM, MKV, AVI) via bundled FFmpeg."""
    original_size = input_path.stat().st_size
    ext = input_path.suffix.lower()

    if ext == ".webm":
        out_path = output_path.with_suffix(".webm")
        crf = "24" if level == CompressionLevel.LOW else ("32" if level == CompressionLevel.BALANCED else "38")
        vf = [] if level == CompressionLevel.LOW else (["-vf", "scale='min(1920,iw)':-2"] if level == CompressionLevel.BALANCED else ["-vf", "scale='min(1280,iw)':-2"])
        _run_ffmpeg([
            "-i", str(input_path),
            *vf,
            "-c:v", "libvpx-vp9", "-crf", crf, "-b:v", "0",
            "-c:a", "libopus", "-b:a", "96k",
            str(out_path),
        ])
        media_type = "video/webm"
    else:
        out_path = output_path.with_suffix(".mp4")
        crf = "20" if level == CompressionLevel.LOW else ("26" if level == CompressionLevel.BALANCED else "32")
        audio_br = "192k" if level == CompressionLevel.LOW else ("128k" if level == CompressionLevel.BALANCED else "96k")
        vf = [] if level == CompressionLevel.LOW else (["-vf", "scale='min(1920,iw)':-2"] if level == CompressionLevel.BALANCED else ["-vf", "scale='min(1280,iw)':-2"])
        _run_ffmpeg([
            "-i", str(input_path),
            *vf,
            "-c:v", "libx264", "-preset", "fast", "-crf", crf,
            "-pix_fmt", "yuv420p", "-movflags", "+faststart",
            "-c:a", "aac", "-b:a", audio_br,
            str(out_path),
        ])
        media_type = "video/mp4"

    return _build_result(original_size, out_path, level, category="video", media_type=media_type)


def compress_audio(input_path: Path, output_path: Path, level: CompressionLevel) -> CompressionResult:
    """Compress audio files (MP3, WAV, FLAC, M4A, OGG, AAC) via bundled FFmpeg."""
    original_size = input_path.stat().st_size
    ext = input_path.suffix.lower()

    if ext in (".m4a", ".aac"):
        out_path = output_path.with_suffix(".m4a")
        br = "256k" if level == CompressionLevel.LOW else ("128k" if level == CompressionLevel.BALANCED else "64k")
        _run_ffmpeg(["-i", str(input_path), "-vn", "-c:a", "aac", "-b:a", br, str(out_path)])
        media_type = "audio/mp4"
    elif ext == ".ogg":
        out_path = output_path.with_suffix(".ogg")
        q = "6" if level == CompressionLevel.LOW else ("4" if level == CompressionLevel.BALANCED else "2")
        _run_ffmpeg(["-i", str(input_path), "-vn", "-c:a", "libvorbis", "-q:a", q, str(out_path)])
        media_type = "audio/ogg"
    else:
        out_path = output_path.with_suffix(".mp3")
        br = "256k" if level == CompressionLevel.LOW else ("128k" if level == CompressionLevel.BALANCED else "64k")
        _run_ffmpeg(["-i", str(input_path), "-vn", "-c:a", "libmp3lame", "-b:a", br, str(out_path)])
        media_type = "audio/mpeg"

    return _build_result(original_size, out_path, level, category="audio", media_type=media_type)


def compress_office_doc(input_path: Path, output_path: Path, level: CompressionLevel) -> CompressionResult:
    """Compress DOCX/PPTX/XLSX by optimizing embedded media images and re-packing with deflate."""
    original_size = input_path.stat().st_size
    ext = input_path.suffix.lower()
    out_path = output_path.with_suffix(ext)
    images_optimized = 0
    quality = 90 if level == CompressionLevel.LOW else (75 if level == CompressionLevel.BALANCED else 50)

    with zipfile.ZipFile(input_path, "r") as zin, zipfile.ZipFile(
        out_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9
    ) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            lower_name = item.filename.lower()
            if "/media/" in lower_name and lower_name.endswith((".png", ".jpg", ".jpeg")):
                try:
                    with Image.open(io.BytesIO(data)) as img:
                        if level == CompressionLevel.AGGRESSIVE and max(img.size) > 1600:
                            img.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
                        buf = io.BytesIO()
                        if lower_name.endswith(".png"):
                            img.save(buf, format="PNG", optimize=True)
                        else:
                            if img.mode not in ("RGB", "L"):
                                img = img.convert("RGB")
                            img.save(buf, format="JPEG", quality=quality, optimize=True)
                        new_data = buf.getvalue()
                        if len(new_data) < len(data):
                            data = new_data
                            images_optimized += 1
                except Exception:
                    pass
            zout.writestr(item, data)

    media_type = MEDIA_TYPES.get(ext, ("application/octet-stream", "document"))[0]
    return _build_result(
        original_size,
        out_path,
        level,
        category="document",
        media_type=media_type,
        images_optimized=images_optimized,
    )


def compress_font(input_path: Path, output_path: Path, level: CompressionLevel) -> CompressionResult:
    """Compress TTF/OTF/WOFF fonts to WOFF2 (Brotli) using fontTools."""
    original_size = input_path.stat().st_size
    out_path = output_path.with_suffix(".woff2")

    font = TTFont(str(input_path))
    try:
        if level == CompressionLevel.AGGRESSIVE and "DSIG" in font:
            del font["DSIG"]
        font.flavor = "woff2"
        font.save(str(out_path))
    finally:
        font.close()

    return _build_result(original_size, out_path, level, category="font", media_type="font/woff2")


def compress_any_file(
    input_path: Path,
    output_path: Path,
    level: CompressionLevel = CompressionLevel.BALANCED,
) -> CompressionResult:
    """Dispatch compression by file extension across PDF, Image, Video, Audio, Document, and Font."""
    ext = input_path.suffix.lower()
    if ext == ".pdf":
        return compress_pdf(input_path, output_path.with_suffix(".pdf"), level=level)
    if ext in IMAGE_EXTS:
        return compress_image(input_path, output_path, level=level)
    if ext in VIDEO_EXTS:
        return compress_video(input_path, output_path, level=level)
    if ext in AUDIO_EXTS:
        return compress_audio(input_path, output_path, level=level)
    if ext in OFFICE_EXTS:
        return compress_office_doc(input_path, output_path, level=level)
    if ext in FONT_EXTS:
        return compress_font(input_path, output_path, level=level)
    raise ValueError(f"Unsupported file type: {ext}")
