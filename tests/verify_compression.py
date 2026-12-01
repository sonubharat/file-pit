"""Automated synthetic PDF generation, API verification, and Playwright UI E2E suite."""

from __future__ import annotations

import argparse
import io
import os
import random
import struct
import subprocess
import sys
import tempfile
import wave
import zipfile
from pathlib import Path
from typing import Dict, List, Tuple

import fitz  # PyMuPDF
import httpx
import imageio_ffmpeg
from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright

ROOT_DIR = Path(__file__).resolve().parent.parent
ARTIFACTS_DIR = ROOT_DIR / "tests" / "artifacts"

HEAVY_TEXTS = [
    "Page 1: High-resolution quarterly financial report. Selectable text must remain intact.",
    "Page 2: Engineering architecture diagrams and rasterized photographic assets.",
    "Page 3: Appendix with uncompressed 300 DPI imagery and verifiable text layer.",
]

TEXT_PDF_LINES = [
    "Privacy-Focused Local PDF Compression Verification Document",
    "Section 1: Vector graphics, embedded TrueType fonts, and redundant metadata.",
    "Section 2: All glyphs and selectable text must survive lossless and lossy tiers.",
    "Section 3: Page dimensions and structural integrity check.",
]


def _make_300dpi_image_bytes(seed: int, width: int = 2100, height: int = 2100) -> bytes:
    """Create a rich, high-res 2100x2100 (7x7 in @ 300 DPI) uncompressed-style PNG."""
    rng = random.Random(seed)
    img = Image.new("RGB", (width, height))
    pixels = img.load()
    # Create smooth gradient + fine pseudo-random texture so PNG stays large (~3MB/page)
    for y in range(height):
        r_base = int(255 * (y / height))
        for x in range(width):
            g_base = int(255 * (x / width))
            b_base = (r_base ^ g_base) & 0xFF
            noise = rng.randint(-18, 18)
            pixels[x, y] = (
                max(0, min(255, r_base + noise)),
                max(0, min(255, g_base + noise)),
                max(0, min(255, b_base + noise)),
            )

    draw = ImageDraw.Draw(img)
    draw.rectangle([100, 100, width - 100, height - 100], outline=(255, 255, 255), width=8)
    buf = io.BytesIO()
    img.save(buf, format="PNG", compress_level=1)
    return buf.getvalue()


def generate_test_heavy_pdf(out_path: Path) -> Path:
    """Generate a 3-page PDF with selectable text and 300 DPI images (~5MB+)."""
    doc = fitz.open()
    for idx, text in enumerate(HEAVY_TEXTS):
        page = doc.new_page(width=612, height=792)  # 8.5 x 11 inches
        page.insert_text((54, 54), text, fontsize=14, fontname="helv")
        img_bytes = _make_300dpi_image_bytes(seed=100 + idx)
        # 7.0 x 7.0 inches = 504 x 504 pt -> 2100px / 7in = 300 DPI
        rect = fitz.Rect(54, 90, 558, 594)
        page.insert_image(rect, stream=img_bytes)

    doc.save(str(out_path), deflate=False)
    doc.close()
    size_mb = out_path.stat().st_size / (1024 * 1024)
    print(f"[GEN] {out_path.name}: {size_mb:.2f} MB ({out_path.stat().st_size:,} bytes)")
    assert out_path.stat().st_size >= 5 * 1024 * 1024, (
        f"Expected test_heavy.pdf >= 5MB, got {size_mb:.2f} MB"
    )
    return out_path


def generate_test_text_pdf(out_path: Path) -> Path:
    """Generate a text-and-vector PDF with redundant metadata and embedded fonts."""
    doc = fitz.open()
    font_candidates = [
        Path(r"C:\Windows\Fonts\arial.ttf"),
        Path(r"C:\Windows\Fonts\calibri.ttf"),
        Path(r"C:\Windows\Fonts\consola.ttf"),
    ]
    font_path = next((p for p in font_candidates if p.exists()), None)

    for page_idx in range(3):
        page = doc.new_page(width=612, height=792)
        if font_path:
            page.insert_font(fontname="EmbeddedCustom", fontfile=str(font_path))
            fname = "EmbeddedCustom"
        else:
            fname = "helv"

        y = 72
        for line in TEXT_PDF_LINES:
            page.insert_text((54, y), f"[P{page_idx + 1}] {line}", fontsize=12, fontname=fname)
            y += 28

        # Vector shapes
        page.draw_rect(fitz.Rect(54, 220, 558, 420), color=(0.1, 0.2, 0.6), width=2)
        page.draw_circle(fitz.Point(306, 320), 60, color=(0.8, 0.2, 0.2), width=2)
        page.draw_line(fitz.Point(54, 450), fitz.Point(558, 450), color=(0.2, 0.2, 0.2), width=1.5)

    # Redundant metadata & XMP
    doc.set_metadata(
        {
            "title": "Redundant Metadata Test PDF " + ("X" * 500),
            "author": "Automated Test Suite " + ("Y" * 300),
            "subject": "Compression Verification " + ("Z" * 300),
            "keywords": "pdf, compression, test, redundant, metadata",
            "creator": "PyMuPDF Generator",
            "producer": "PyMuPDF Producer",
        }
    )
    doc.save(str(out_path), deflate=False, garbage=0)
    doc.close()
    print(f"[GEN] {out_path.name}: {out_path.stat().st_size:,} bytes")
    return out_path


def verify_pdf_text_and_dims(
    pdf_bytes: bytes,
    expected_pages_text: List[str],
    expected_width: float = 612.0,
    expected_height: float = 792.0,
) -> None:
    """Assert every page's text is 100% selectable/intact and page dimensions match."""
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        assert len(doc) == len(expected_pages_text), (
            f"Expected {len(expected_pages_text)} pages, got {len(doc)}"
        )
        for idx, expected_snippet in enumerate(expected_pages_text):
            page = doc[idx]
            rect = page.rect
            assert abs(rect.width - expected_width) < 1.0, (
                f"Page {idx + 1} width changed: {rect.width}"
            )
            assert abs(rect.height - expected_height) < 1.0, (
                f"Page {idx + 1} height changed: {rect.height}"
            )
            extracted = " ".join(page.get_text("text").split())
            expected_norm = " ".join(expected_snippet.split())
            assert expected_norm in extracted, (
                f"Text loss on page {idx + 1}! Expected '{expected_norm}' in '{extracted}'"
            )
    finally:
        doc.close()


def run_api_tests(backend_url: str, heavy_path: Path, text_path: Path) -> Dict[Tuple[str, str], dict]:
    """Upload both PDFs across all 3 tiers and verify headers, ratios, and text integrity."""
    results: Dict[Tuple[str, str], dict] = {}
    tiers = ["low", "balanced", "aggressive"]

    with httpx.Client(timeout=120.0) as client:
        health = client.get(f"{backend_url}/api/health")
        assert health.status_code == 200, f"Backend health check failed: {health.text}"

        for pdf_label, pdf_path, expected_texts in [
            ("test_heavy.pdf", heavy_path, HEAVY_TEXTS),
            (
                "test_text.pdf",
                text_path,
                [f"[P{i + 1}] " + " ".join(TEXT_PDF_LINES) for i in range(3)],
            ),
        ]:
            raw_bytes = pdf_path.read_bytes()
            for tier in tiers:
                resp = client.post(
                    f"{backend_url}/api/compress",
                    files={"file": (pdf_path.name, raw_bytes, "application/pdf")},
                    data={"level": tier},
                )
                assert resp.status_code == 200, (
                    f"API error for {pdf_label} ({tier}): {resp.status_code} {resp.text}"
                )

                orig_size = int(resp.headers["X-Original-Size"])
                comp_size = int(resp.headers["X-Compressed-Size"])
                red_pct = float(resp.headers["X-Reduction-Percent"])

                assert orig_size == len(raw_bytes), "X-Original-Size mismatch"
                assert comp_size == len(resp.content), "X-Compressed-Size mismatch"

                if pdf_label == "test_heavy.pdf":
                    verify_pdf_text_and_dims(resp.content, HEAVY_TEXTS)
                    if tier == "balanced":
                        assert red_pct >= 60.0, (
                            f"test_heavy.pdf balanced reduction {red_pct:.2f}% < 60%"
                        )
                    elif tier == "aggressive":
                        assert red_pct >= 80.0, (
                            f"test_heavy.pdf aggressive reduction {red_pct:.2f}% < 80%"
                        )
                else:
                    # Check every page's extracted text matches the original PDF 100%
                    orig_doc = fitz.open(str(pdf_path))
                    comp_doc = fitz.open(stream=resp.content, filetype="pdf")
                    assert len(comp_doc) == len(orig_doc) == 3
                    for p_idx in range(3):
                        orig_txt = " ".join(orig_doc[p_idx].get_text("text").split())
                        comp_txt = " ".join(comp_doc[p_idx].get_text("text").split())
                        assert orig_txt == comp_txt, (
                            f"Text mismatch in {pdf_label} ({tier}) page {p_idx + 1}:\n"
                            f"ORIG: {orig_txt}\nCOMP: {comp_txt}"
                        )
                    orig_doc.close()
                    comp_doc.close()

                results[(pdf_label, tier)] = {
                    "orig_size": orig_size,
                    "comp_size": comp_size,
                    "reduction_percent": red_pct,
                }
                print(
                    f"[API PASS] {pdf_label} | tier={tier:<10} | "
                    f"{orig_size:,} -> {comp_size:,} bytes ({red_pct:.2f}% saved)"
                )

    return results


def run_extra_media_api_tests(backend_url: str) -> None:
    """Verify Image, Video, Audio, Office Document, and Font compression via POST /api/compress."""
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp = Path(tmp_dir)

        # 1. Image (.png)
        img_path = tmp / "sample.png"
        img = Image.new("RGB", (800, 600))
        draw = ImageDraw.Draw(img)
        for y in range(600):
            draw.line([(0, y), (800, y)], fill=(y % 255, (y * 2) % 255, 180))
        img.save(img_path, format="PNG", compress_level=0)

        # 2. Audio (.wav)
        wav_path = tmp / "sample.wav"
        with wave.open(str(wav_path), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(44100)
            frames = b"".join(struct.pack("<h", int(10000 * ((i % 100) / 100.0 - 0.5))) for i in range(44100))
            wf.writeframes(frames)

        # 3. Video (.mp4 via bundled ffmpeg)
        mp4_path = tmp / "sample.mp4"
        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
        subprocess.run(
            [
                ffmpeg, "-y", "-f", "lavfi", "-i", "testsrc=duration=1:size=640x480:rate=24",
                "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
                "-c:v", "libx264", "-crf", "10", "-c:a", "aac",
                str(mp4_path),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True,
        )

        # 4. Office Document (.docx ZIP with embedded media)
        docx_path = tmp / "sample.docx"
        with zipfile.ZipFile(docx_path, "w", compression=zipfile.ZIP_STORED) as zf:
            zf.writestr("[Content_Types].xml", "<Types></Types>")
            zf.writestr("word/document.xml", "<w:document><w:body><w:p>Hello</w:p></w:body></w:document>")
            zf.writestr("word/media/image1.png", img_path.read_bytes())

        # 5. Font (.ttf)
        ttf_path = Path(r"C:\Windows\Fonts\arial.ttf")
        test_items = [
            ("image", img_path, "balanced"),
            ("audio", wav_path, "balanced"),
            ("video", mp4_path, "aggressive"),
            ("document", docx_path, "balanced"),
        ]
        if ttf_path.exists():
            test_items.append(("font", ttf_path, "balanced"))

        with httpx.Client(timeout=120.0) as client:
            for category, path, tier in test_items:
                raw = path.read_bytes()
                resp = client.post(
                    f"{backend_url}/api/compress",
                    files={"file": (path.name, raw, "application/octet-stream")},
                    data={"level": tier},
                )
                assert resp.status_code == 200, f"{category} failed: {resp.status_code} {resp.text}"
                comp_size = int(resp.headers["X-Compressed-Size"])
                red_pct = float(resp.headers["X-Reduction-Percent"])
                assert comp_size > 0 and comp_size < len(raw), (
                    f"{category} did not shrink: {len(raw)} -> {comp_size}"
                )
                print(
                    f"[MEDIA PASS] {category:<8} ({path.name}) | {len(raw):,} -> {comp_size:,} bytes ({red_pct:.2f}% saved)"
                )


def run_playwright_tests(
    frontend_url: str, heavy_path: Path, text_path: Path, headless: bool = False
) -> None:
    """Exercise the Next.js UI end-to-end with Playwright across all 3 tiers."""
    console_errors: List[str] = []
    page_errors: List[str] = []
    http_500s: List[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless, slow_mo=0 if headless else 120)
        context = browser.new_context(accept_downloads=True)
        page = context.new_page()

        page.on(
            "console",
            lambda msg: console_errors.append(msg.text) if msg.type == "error" else None,
        )
        page.on("pageerror", lambda err: page_errors.append(str(err)))
        page.on(
            "response",
            lambda res: http_500s.append(f"{res.status} {res.url}")
            if res.status >= 500
            else None,
        )

        page.goto(frontend_url, wait_until="networkidle")

        for tier in ["low", "balanced", "aggressive"]:
            # Select tier
            page.get_by_test_id(f"tier-{tier}").click()

            # Upload both PDFs
            file_input = page.get_by_test_id("file-input")
            file_input.set_input_files([str(heavy_path), str(text_path)])

            # Click compress
            compress_btn = page.get_by_test_id("compress-button")
            compress_btn.click()

            # Wait for both download buttons to appear
            dl_heavy = page.get_by_test_id(f"download-{heavy_path.name}")
            dl_text = page.get_by_test_id(f"download-{text_path.name}")
            dl_heavy.wait_for(state="visible", timeout=60000)
            dl_text.wait_for(state="visible", timeout=60000)

            # Verify download works and produces a valid PDF with intact text
            with page.expect_download() as download_info:
                dl_heavy.click()
            download = download_info.value
            with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
                tmp_path = Path(tmp.name)
            try:
                download.save_as(str(tmp_path))
                verify_pdf_text_and_dims(tmp_path.read_bytes(), HEAVY_TEXTS)
            finally:
                tmp_path.unlink(missing_ok=True)

            print(f"[UI PASS] Uploaded & compressed both PDFs via UI on tier={tier}")

            # Clear queue before next tier
            page.get_by_role("button", name="Clear queue").click()

        browser.close()

    assert not console_errors, f"Console errors detected: {console_errors}"
    assert not page_errors, f"Page errors detected: {page_errors}"
    assert not http_500s, f"HTTP 500+ responses detected: {http_500s}"
    print("[UI PASS] Zero console errors, page errors, or HTTP 500s.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify PDF Compressor backend & UI.")
    parser.add_argument("--backend-url", default="http://127.0.0.1:8000")
    parser.add_argument("--frontend-url", default="http://127.0.0.1:3000")
    parser.add_argument("--headless", action="store_true", help="Run Playwright headless")
    args = parser.parse_args()

    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    heavy_path = generate_test_heavy_pdf(ARTIFACTS_DIR / "test_heavy.pdf")
    text_path = generate_test_text_pdf(ARTIFACTS_DIR / "test_text.pdf")

    run_api_tests(args.backend_url, heavy_path, text_path)
    run_extra_media_api_tests(args.backend_url)
    run_playwright_tests(
        args.frontend_url, heavy_path, text_path, headless=args.headless
    )
    print("\nALL VERIFICATION CHECKS PASSED 100%!")
    return 0


if __name__ == "__main__":
    sys.exit(main())
