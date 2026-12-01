# Local File Compressor

A privacy-focused, 100% local file compression web application built with **FastAPI** (`PyMuPDF`, `Pillow`, `imageio-ffmpeg`, `fontTools`) and **Next.js** (`Tailwind CSS`). Compresses PDFs, images, videos, audio, Office documents, and fonts locally with zero cloud uploads.

## Supported Formats

- **PDFs (`.pdf`)**: 3-tier structural cleanup, metadata/thumbnail stripping, font subsetting, and smart image downsampling while keeping text 100% selectable.
- **Images (`.jpg`, `.jpeg`, `.png`, `.webp`, `.bmp`, `.tiff`, `.gif`)**: EXIF-safe optimization, lossless PNG/WebP, or quality-tuned JPEG/WebP compression.
- **Videos (`.mp4`, `.mov`, `.webm`, `.mkv`, `.avi`, `.m4v`)**: Local H.264 / VP9 encoding via bundled FFmpeg (zero manual FFmpeg install required).
- **Audio (`.mp3`, `.wav`, `.flac`, `.m4a`, `.ogg`, `.aac`)**: Bitrate-tiered MP3 / AAC / Vorbis compression.
- **Office Documents (`.docx`, `.pptx`, `.xlsx`)**: Optimizes embedded media images and repacks XML with maximum deflate compression.
- **Fonts (`.ttf`, `.otf`, `.woff`, `.woff2`)**: Compresses fonts to Brotli-backed `.woff2`.

## Single-Command Startup

### Windows

Double-click **`Start-File-Compressor-Windows.bat`** in File Explorer, or run in PowerShell:

```powershell
.\start.ps1
```

On first run, it automatically creates `backend\.venv`, installs Python & npm dependencies, builds Next.js, launches the FastAPI backend (`http://127.0.0.1:8000`) and Next.js frontend (`http://127.0.0.1:3001`), and opens the app in your browser (override ports with `-BackendPort` / `-FrontendPort`).

### macOS / Linux (Recommended — No Gatekeeper Warning)

Open **Terminal** and paste this single command (files cloned via Terminal do not trigger macOS Gatekeeper):

```bash
git clone https://github.com/sonubharat/pdf-compressor.git && cd pdf-compressor && chmod +x start.sh Start-File-Compressor-Mac.command && ./start.sh
```

*(If you downloaded the ZIP in a browser instead and see a Gatekeeper popup on `Start-File-Compressor-Mac.command`, run `xattr -dr com.apple.quarantine . && chmod +x start.sh Start-File-Compressor-Mac.command && ./start.sh` once in Terminal. If double-clicking `.command` opens in Chrome/browser instead of Terminal, right-click `Start-File-Compressor-Mac.command` → **Open With → Other...** → **Applications → Utilities → Terminal.app** and check **Always Open With**.)*

On first run, `start.sh` automatically creates `backend/.venv`, installs Python & Node dependencies, builds the Next.js app, starts both servers, and opens `http://127.0.0.1:3001` in your browser.

## API Reference

- `GET /api/health` — Health check and list of supported extensions.
- `POST /api/compress` — Multipart form-data accepting `file` and `level` (`low` | `balanced` | `aggressive`). Returns the compressed file stream with headers:
  - `X-Original-Size`
  - `X-Compressed-Size`
  - `X-Reduction-Percent`
  - `X-Media-Category`
  - `X-Output-Filename`
  - `X-Pages` / `X-Images-Optimized`

## Running Verification Tests

With both servers running:

```powershell
.\backend\.venv\Scripts\python.exe tests\verify_compression.py --frontend-url http://127.0.0.1:3001
```
