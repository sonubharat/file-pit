"""PDF structural optimization and image downsampling engine using PyMuPDF and Pillow."""

from __future__ import annotations

import io
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Dict, Tuple

import fitz  # PyMuPDF
from PIL import Image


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


@dataclass
class CompressionResult:
    original_size: int
    compressed_size: int
    reduction_percent: float
    level: CompressionLevel
    pages: int
    images_optimized: int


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
            if not xref:
                continue
            bbox = info.get("bbox")
            if not bbox:
                continue
            w_in = max(abs(bbox[2] - bbox[0]) / 72.0, 0.01)
            h_in = max(abs(bbox[3] - bbox[1]) / 72.0, 0.01)
            prev_w, prev_h = max_dims.get(xref, (0.0, 0.0))
            max_dims[xref] = (max(prev_w, w_in), max(prev_h, h_in))
    return max_dims


def _optimize_images(doc: fitz.Document, target_dpi: int, jpeg_quality: int) -> int:
    """Downsample images exceeding target_dpi and re-encode RGB images to JPEG."""
    max_dims = _collect_image_max_display_inches(doc)
    processed_xrefs: set[int] = set()
    optimized_count = 0

    for page in doc:
        for img_tuple in page.get_images(full=True):
            xref = img_tuple[0]
            smask = img_tuple[1]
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
                new_w = max(1, int(round(px_w * scale)))
                new_h = max(1, int(round(px_h * scale)))
                pil_img = pil_img.resize((new_w, new_h), Image.Resampling.LANCZOS)

            # Re-encode RGB/L/CMYK images without alpha mask to JPEG; keep PNG for masked/alpha
            buf = io.BytesIO()
            if smask == 0 and pil_img.mode in ("RGB", "L", "CMYK", "P"):
                if pil_img.mode in ("CMYK", "P"):
                    pil_img = pil_img.convert("RGB")
                pil_img.save(
                    buf,
                    format="JPEG",
                    quality=jpeg_quality,
                    optimize=True,
                    progressive=True,
                )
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
            images_optimized = _optimize_images(
                doc,
                target_dpi=config.target_dpi,
                jpeg_quality=config.jpeg_quality,
            )

        try:
            doc.subset_fonts()
        except Exception:
            pass

        doc.save(
            str(output_path),
            garbage=4,
            deflate=True,
            clean=True,
        )
    finally:
        doc.close()

    compressed_size = output_path.stat().st_size
    if original_size > 0:
        reduction = ((original_size - compressed_size) / original_size) * 100.0
    else:
        reduction = 0.0

    return CompressionResult(
        original_size=original_size,
        compressed_size=compressed_size,
        reduction_percent=round(reduction, 2),
        level=level,
        pages=pages,
        images_optimized=images_optimized,
    )
