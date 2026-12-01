# Local PDF Compressor

A privacy-focused, 100% local PDF compression web application built with **FastAPI** (`PyMuPDF` + `Pillow`) and **Next.js** (`Tailwind CSS`). Compresses both image-heavy and text-heavy PDFs while preserving selectable text, embedded fonts, and page dimensions.

## Features

- **100% Local & Private:** Files are processed locally in temporary storage and deleted immediately after the compressed PDF is streamed back. No external APIs or telemetry.
- **3 Compression Tiers:**
  - `low` (**Low / Lossless**): Structural cleanup (`garbage=4`, `deflate=True`, `clean=True`), metadata/XMP/thumbnail stripping, and font subsetting.
  - `balanced` (**Balanced**): Structural cleanup + downsamples embedded images `> 150 DPI` to `150 DPI` + re-encodes RGB images to JPEG (quality `75`).
  - `aggressive` (**Aggressive**): Structural cleanup + downsamples embedded images `> 96 DPI` to `96 DPI` + re-encodes RGB images to JPEG (quality `50`).
- **Text & Layout Preservation:** Never rasterizes pages into flat images; text remains selectable and searchable.
- **Swiss/Apple Minimalist UI:** Drag-and-drop single or multi-file upload, optional target size indicator, real-time progress, Before/After size comparison with `% saved` badge, and 1-click download.

## Single-Command Startup

### Windows

Double-click **`Start-PDF-Compressor-Windows.bat`** in File Explorer, or run in PowerShell:

```powershell
.\start.ps1
```

On first run, it automatically creates `backend\.venv`, installs Python & npm dependencies, builds Next.js, launches the FastAPI backend (`http://127.0.0.1:8000`) and Next.js frontend (`http://127.0.0.1:3001`), and opens the app in your browser (override ports with `-BackendPort` / `-FrontendPort`).

### macOS / Linux (Recommended — No Gatekeeper Warning)

Open **Terminal** and paste this single command (files cloned or downloaded via Terminal do not trigger macOS Gatekeeper):

```bash
cd ~/Downloads/pdf-compressor-main && xattr -dr com.apple.quarantine . && chmod +x Start-PDF-Compressor-Mac.command start.sh && ./start.sh
```

*(If you downloaded the ZIP in a browser instead and see a Gatekeeper popup on `Start-PDF-Compressor-Mac.command`, run `xattr -dr com.apple.quarantine . && chmod +x start.sh Start-PDF-Compressor-Mac.command && ./start.sh` once in Terminal. If double-clicking `.command` opens in Chrome/browser instead of Terminal, right-click `Start-PDF-Compressor-Mac.command` → **Open With → Other...** → **Applications → Utilities → Terminal.app** and check **Always Open With**.)*

On first run, `start.sh` automatically creates `backend/.venv`, installs Python & Node dependencies, builds the Next.js app, starts both servers, and opens `http://127.0.0.1:3001` in your browser.

## API Reference

- `GET /api/health` — Health check (`{"status": "ok"}`).
- `POST /api/compress` — Multipart form-data accepting `file` (PDF) and `level` (`low` | `balanced` | `aggressive`). Returns the compressed PDF stream with headers:
  - `X-Original-Size`
  - `X-Compressed-Size`
  - `X-Reduction-Percent`
  - `X-Pages`
  - `X-Images-Optimized`

## Running Verification Tests

With both servers running:

```powershell
.\backend\.venv\Scripts\python.exe tests\verify_compression.py --frontend-url http://127.0.0.1:3001
```
