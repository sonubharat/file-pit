"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  ArrowRight,
  Check,
  Download,
  FileAudio,
  FileText,
  FileVideo,
  Image as ImageIcon,
  Loader2,
  ShieldCheck,
  Trash2,
  Type,
  Upload,
  X,
} from "lucide-react";

type CompressionLevel = "low" | "balanced" | "aggressive";
type MediaCategory = "pdf" | "image" | "video" | "audio" | "document" | "font";

interface TierOption {
  id: CompressionLevel;
  label: string;
  subtitle: string;
  detail: string;
}

const TIERS: TierOption[] = [
  {
    id: "low",
    label: "Low / Lossless",
    subtitle: "High fidelity",
    detail: "PDF cleanup & font subsetting, high-quality media & lossless PNG",
  },
  {
    id: "balanced",
    label: "Balanced",
    subtitle: "Recommended",
    detail: "150 DPI / Q75 images, 1080p H.264 video, 128k audio, WOFF2 fonts",
  },
  {
    id: "aggressive",
    label: "Aggressive",
    subtitle: "Maximum savings",
    detail: "96 DPI / Q50 images, 720p H.264 video, 64k audio, smallest size",
  },
];

const SUPPORTED_ACCEPT =
  ".pdf,.jpg,.jpeg,.png,.webp,.bmp,.tiff,.tif,.gif,.mp4,.mov,.webm,.mkv,.avi,.m4v,.mp3,.wav,.flac,.m4a,.ogg,.aac,.docx,.pptx,.xlsx,.ttf,.otf,.woff,.woff2";

const SUPPORTED_EXTS = new Set(SUPPORTED_ACCEPT.split(","));

function detectCategory(filename: string): MediaCategory {
  const ext = filename.slice(filename.lastIndexOf(".")).toLowerCase();
  if (ext === ".pdf") return "pdf";
  if ([".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tiff", ".tif", ".gif"].includes(ext))
    return "image";
  if ([".mp4", ".mov", ".webm", ".mkv", ".avi", ".m4v"].includes(ext)) return "video";
  if ([".mp3", ".wav", ".flac", ".m4a", ".ogg", ".aac"].includes(ext)) return "audio";
  if ([".ttf", ".otf", ".woff", ".woff2"].includes(ext)) return "font";
  return "document";
}

function CategoryIcon({ category }: { category: MediaCategory }) {
  switch (category) {
    case "image":
      return <ImageIcon className="w-4 h-4 text-neutral-700" />;
    case "video":
      return <FileVideo className="w-4 h-4 text-neutral-700" />;
    case "audio":
      return <FileAudio className="w-4 h-4 text-neutral-700" />;
    case "font":
      return <Type className="w-4 h-4 text-neutral-700" />;
    default:
      return <FileText className="w-4 h-4 text-neutral-700" />;
  }
}

type FileStatus = "queued" | "compressing" | "done" | "error";

interface CompressionJob {
  id: string;
  file: File;
  category: MediaCategory;
  status: FileStatus;
  progress: number;
  level: CompressionLevel;
  originalSize: number;
  compressedSize?: number;
  reductionPercent?: number;
  downloadUrl?: string;
  downloadName?: string;
  errorMessage?: string;
}

function formatBytes(bytes: number): string {
  if (bytes === 0) return "0 B";
  const units = ["B", "KB", "MB", "GB"];
  const idx = Math.min(Math.floor(Math.log(bytes) / Math.log(1024)), units.length - 1);
  const value = bytes / Math.pow(1024, idx);
  return `${value.toFixed(idx === 0 ? 0 : 2)} ${units[idx]}`;
}

export default function Home() {
  const [jobs, setJobs] = useState<CompressionJob[]>([]);
  const [selectedLevel, setSelectedLevel] = useState<CompressionLevel>("balanced");
  const [targetSizeMb, setTargetSizeMb] = useState<string>("");
  const [isDragging, setIsDragging] = useState(false);
  const [isProcessing, setIsProcessing] = useState(false);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const jobsRef = useRef<CompressionJob[]>([]);

  useEffect(() => {
    jobsRef.current = jobs;
  }, [jobs]);

  useEffect(() => {
    return () => {
      jobsRef.current.forEach((job) => {
        if (job.downloadUrl) {
          URL.revokeObjectURL(job.downloadUrl);
        }
      });
    };
  }, []);

  const addFiles = useCallback(
    (incoming: FileList | File[]) => {
      const validFiles = Array.from(incoming).filter((f) => {
        const dotIdx = f.name.lastIndexOf(".");
        if (dotIdx === -1) return false;
        return SUPPORTED_EXTS.has(f.name.slice(dotIdx).toLowerCase());
      });
      if (validFiles.length === 0) return;

      const newJobs: CompressionJob[] = validFiles.map((file) => ({
        id: `${file.name}-${file.size}-${crypto.randomUUID()}`,
        file,
        category: detectCategory(file.name),
        status: "queued",
        progress: 0,
        level: selectedLevel,
        originalSize: file.size,
      }));

      setJobs((prev) => [...prev, ...newJobs]);
    },
    [selectedLevel]
  );

  const handleDrop = useCallback(
    (e: React.DragEvent<HTMLDivElement>) => {
      e.preventDefault();
      setIsDragging(false);
      if (e.dataTransfer.files?.length) {
        addFiles(e.dataTransfer.files);
      }
    },
    [addFiles]
  );

  const handleDragOver = useCallback((e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setIsDragging(true);
  }, []);

  const handleDragLeave = useCallback((e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setIsDragging(false);
  }, []);

  const removeJob = (id: string) => {
    setJobs((prev) => {
      const target = prev.find((j) => j.id === id);
      if (target?.downloadUrl) {
        URL.revokeObjectURL(target.downloadUrl);
      }
      return prev.filter((j) => j.id !== id);
    });
  };

  const clearAll = () => {
    jobs.forEach((j) => {
      if (j.downloadUrl) URL.revokeObjectURL(j.downloadUrl);
    });
    setJobs([]);
  };

  const compressJob = async (job: CompressionJob, level: CompressionLevel): Promise<void> => {
    setJobs((prev) =>
      prev.map((j) =>
        j.id === job.id
          ? {
              ...j,
              status: "compressing",
              progress: 30,
              level,
              errorMessage: undefined,
            }
          : j
      )
    );

    const formData = new FormData();
    formData.append("file", job.file);
    formData.append("level", level);

    const apiBase = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";

    try {
      const response = await fetch(`${apiBase}/api/compress`, {
        method: "POST",
        body: formData,
      });

      if (!response.ok) {
        let detail = `Server returned ${response.status}`;
        try {
          const errJson = await response.json();
          if (errJson?.detail) detail = errJson.detail;
        } catch {
          // ignore parse errors
        }
        throw new Error(detail);
      }

      setJobs((prev) =>
        prev.map((j) => (j.id === job.id ? { ...j, progress: 80 } : j))
      );

      const blob = await response.blob();
      const origHeader = response.headers.get("X-Original-Size");
      const compHeader = response.headers.get("X-Compressed-Size");
      const redHeader = response.headers.get("X-Reduction-Percent");
      const outNameHeader = response.headers.get("X-Output-Filename");

      const originalSize = origHeader ? Number(origHeader) : job.file.size;
      const compressedSize = compHeader ? Number(compHeader) : blob.size;
      const reductionPercent = redHeader
        ? Number(redHeader)
        : originalSize > 0
          ? ((originalSize - compressedSize) / originalSize) * 100
          : 0;

      const dotIdx = job.file.name.lastIndexOf(".");
      const stem = dotIdx !== -1 ? job.file.name.slice(0, dotIdx) : job.file.name;
      const ext = dotIdx !== -1 ? job.file.name.slice(dotIdx) : "";
      const downloadName = outNameHeader || `${stem}_compressed_${level}${ext}`;
      const downloadUrl = URL.createObjectURL(blob);

      setJobs((prev) =>
        prev.map((j) => {
          if (j.id !== job.id) return j;
          if (j.downloadUrl) URL.revokeObjectURL(j.downloadUrl);
          return {
            ...j,
            status: "done",
            progress: 100,
            level,
            originalSize,
            compressedSize,
            reductionPercent,
            downloadUrl,
            downloadName,
          };
        })
      );
    } catch (err) {
      const message = err instanceof Error ? err.message : "Compression failed";
      setJobs((prev) =>
        prev.map((j) =>
          j.id === job.id
            ? {
                ...j,
                status: "error",
                progress: 0,
                errorMessage: message,
              }
            : j
        )
      );
    }
  };

  const handleCompressAll = async () => {
    if (isProcessing || jobs.length === 0) return;
    setIsProcessing(true);
    try {
      const toProcess = jobs.filter(
        (j) => j.status === "queued" || j.status === "error" || j.level !== selectedLevel
      );
      const targets = toProcess.length > 0 ? toProcess : jobs;
      for (const job of targets) {
        await compressJob(job, selectedLevel);
      }
    } finally {
      setIsProcessing(false);
    }
  };

  const triggerDownload = (job: CompressionJob) => {
    if (!job.downloadUrl || !job.downloadName) return;
    const a = document.createElement("a");
    a.href = job.downloadUrl;
    a.download = job.downloadName;
    document.body.appendChild(a);
    a.click();
    a.remove();
  };

  const parsedTargetBytes =
    targetSizeMb.trim() !== "" && !Number.isNaN(Number(targetSizeMb))
      ? Number(targetSizeMb) * 1024 * 1024
      : null;

  const completedJobs = jobs.filter((j) => j.status === "done");
  const totalOriginal = completedJobs.reduce((acc, j) => acc + j.originalSize, 0);
  const totalCompressed = completedJobs.reduce(
    (acc, j) => acc + (j.compressedSize ?? j.originalSize),
    0
  );
  const totalSavedPercent =
    totalOriginal > 0 ? ((totalOriginal - totalCompressed) / totalOriginal) * 100 : 0;

  return (
    <main className="min-h-screen flex flex-col items-center px-4 py-12 sm:px-6 lg:px-8">
      <div className="w-full max-w-3xl space-y-8">
        {/* Header */}
        <header className="flex flex-col sm:flex-row sm:items-end sm:justify-between gap-4 border-b border-neutral-200 pb-6">
          <div>
            <div className="inline-flex items-center gap-1.5 text-xs font-medium tracking-wide uppercase text-neutral-500 mb-2">
              <ShieldCheck className="w-3.5 h-3.5 text-emerald-600" />
              <span>100% Local &amp; Private</span>
            </div>
            <h1 className="text-2xl sm:text-3xl font-semibold tracking-tight text-neutral-950">
              File Compressor
            </h1>
            <p className="text-sm text-neutral-500 mt-1">
              Compress PDFs, images, videos, audio, Office docs, and fonts locally with zero cloud uploads.
            </p>
            <div className="flex flex-wrap gap-1.5 mt-3">
              {["PDF", "JPG / PNG / WebP", "MP4 / MOV / WebM", "MP3 / WAV / FLAC", "DOCX / PPTX / XLSX", "TTF / OTF → WOFF2"].map(
                (badge) => (
                  <span
                    key={badge}
                    className="rounded-md bg-neutral-100 border border-neutral-200 px-2 py-0.5 text-[11px] font-medium text-neutral-600"
                  >
                    {badge}
                  </span>
                )
              )}
            </div>
          </div>
          {jobs.length > 0 && (
            <button
              type="button"
              onClick={clearAll}
              disabled={isProcessing}
              className="inline-flex items-center gap-1.5 text-xs font-medium text-neutral-500 hover:text-neutral-900 transition-colors disabled:opacity-40 self-start sm:self-auto cursor-pointer shrink-0"
            >
              <Trash2 className="w-3.5 h-3.5" />
              Clear queue
            </button>
          )}
        </header>

        {/* Tier Selector + Optional Target Size */}
        <section aria-label="Compression settings" className="space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            {TIERS.map((tier) => {
              const active = selectedLevel === tier.id;
              return (
                <button
                  key={tier.id}
                  type="button"
                  data-testid={`tier-${tier.id}`}
                  onClick={() => setSelectedLevel(tier.id)}
                  className={`text-left p-4 rounded-xl border transition-all cursor-pointer ${
                    active
                      ? "bg-white border-neutral-900 shadow-sm ring-1 ring-neutral-900"
                      : "bg-white/60 border-neutral-200 hover:border-neutral-300"
                  }`}
                >
                  <div className="flex items-center justify-between mb-1">
                    <span className="text-sm font-semibold text-neutral-950">
                      {tier.label}
                    </span>
                    {active && <Check className="w-4 h-4 text-neutral-900" />}
                  </div>
                  <div className="text-xs font-medium text-neutral-500 mb-1.5">
                    {tier.subtitle}
                  </div>
                  <p className="text-xs text-neutral-400 leading-relaxed">{tier.detail}</p>
                </button>
              );
            })}
          </div>

          {/* Optional Target Size Indicator */}
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 bg-white border border-neutral-200 rounded-xl px-4 py-3">
            <div className="flex items-center gap-2">
              <label
                htmlFor="target-size-input"
                className="text-xs font-medium text-neutral-700"
              >
                Target size indicator (optional)
              </label>
              <span className="text-xs text-neutral-400">
                Flags files exceeding your limit
              </span>
            </div>
            <div className="flex items-center gap-2">
              <input
                id="target-size-input"
                type="number"
                min="0.1"
                step="0.5"
                placeholder="e.g. 2.0"
                value={targetSizeMb}
                onChange={(e) => setTargetSizeMb(e.target.value)}
                className="w-24 rounded-lg border border-neutral-200 px-2.5 py-1 text-xs text-neutral-900 focus:outline-none focus:border-neutral-900"
              />
              <span className="text-xs font-medium text-neutral-500">MB</span>
            </div>
          </div>
        </section>

        {/* Drop Zone */}
        <section aria-label="Upload files">
          <div
            onDrop={handleDrop}
            onDragOver={handleDragOver}
            onDragLeave={handleDragLeave}
            onClick={() => fileInputRef.current?.click()}
            data-testid="drop-zone"
            className={`group relative rounded-2xl border-2 border-dashed transition-all p-10 text-center cursor-pointer ${
              isDragging
                ? "border-neutral-900 bg-neutral-100/80"
                : "border-neutral-300 bg-white hover:border-neutral-400"
            }`}
          >
            <input
              ref={fileInputRef}
              type="file"
              accept={SUPPORTED_ACCEPT}
              multiple
              data-testid="file-input"
              className="hidden"
              onChange={(e) => {
                if (e.target.files?.length) {
                  addFiles(e.target.files);
                  e.target.value = "";
                }
              }}
            />
            <div className="mx-auto w-11 h-11 rounded-full bg-neutral-100 flex items-center justify-center mb-3 group-hover:bg-neutral-200/70 transition-colors">
              <Upload className="w-5 h-5 text-neutral-700" />
            </div>
            <p className="text-sm font-medium text-neutral-900">
              Drop files here, or <span className="underline underline-offset-4">browse</span>
            </p>
            <p className="text-xs text-neutral-400 mt-1">
              Bulk upload supported • Processed locally and deleted immediately after download
            </p>
          </div>
        </section>

        {/* File Queue & Results */}
        {jobs.length > 0 && (
          <section aria-label="Compression queue" className="space-y-4">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-neutral-900">
                Files ({jobs.length})
              </h2>
              <button
                type="button"
                data-testid="compress-button"
                onClick={handleCompressAll}
                disabled={isProcessing}
                className="inline-flex items-center gap-2 rounded-lg bg-neutral-950 px-4 py-2 text-xs font-medium text-white hover:bg-neutral-800 transition-colors disabled:opacity-50 cursor-pointer"
              >
                {isProcessing ? (
                  <>
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                    Compressing...
                  </>
                ) : (
                  <>
                    Compress {jobs.length > 1 ? "All" : "File"}
                    <ArrowRight className="w-3.5 h-3.5" />
                  </>
                )}
              </button>
            </div>

            <div className="divide-y divide-neutral-200 rounded-xl border border-neutral-200 bg-white overflow-hidden">
              {jobs.map((job) => {
                const meetsTarget =
                  parsedTargetBytes !== null && job.compressedSize !== undefined
                    ? job.compressedSize <= parsedTargetBytes
                    : null;

                return (
                  <div
                    key={job.id}
                    data-testid={`job-row-${job.file.name}`}
                    className="p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-4"
                  >
                    <div className="flex items-start gap-3 min-w-0">
                      <div className="w-9 h-9 rounded-lg bg-neutral-100 flex items-center justify-center shrink-0 mt-0.5">
                        <CategoryIcon category={job.category} />
                      </div>
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center gap-2">
                          <p className="text-sm font-medium text-neutral-900 truncate">
                            {job.file.name}
                          </p>
                          <span className="rounded bg-neutral-100 px-1.5 py-0.5 text-[10px] font-medium uppercase text-neutral-500">
                            {job.category}
                          </span>
                        </div>

                        {job.status === "queued" && (
                          <p className="text-xs text-neutral-500 mt-0.5">
                            {formatBytes(job.originalSize)} • Ready ({selectedLevel})
                          </p>
                        )}

                        {job.status === "compressing" && (
                          <div className="mt-1.5 space-y-1">
                            <div className="flex items-center justify-between text-xs text-neutral-500">
                              <span>Optimizing ({job.level})...</span>
                              <span>{job.progress}%</span>
                            </div>
                            <div className="h-1.5 w-48 bg-neutral-100 rounded-full overflow-hidden">
                              <div
                                className="h-full bg-neutral-900 transition-all duration-300"
                                style={{ width: `${job.progress}%` }}
                              />
                            </div>
                          </div>
                        )}

                        {job.status === "done" && job.compressedSize !== undefined && (
                          <div className="mt-1 flex flex-wrap items-center gap-2 text-xs">
                            <span className="text-neutral-500">
                              Before:{" "}
                              <strong className="font-medium text-neutral-700">
                                {formatBytes(job.originalSize)}
                              </strong>
                            </span>
                            <ArrowRight className="w-3 h-3 text-neutral-400" />
                            <span className="text-neutral-500">
                              After:{" "}
                              <strong className="font-semibold text-neutral-950">
                                {formatBytes(job.compressedSize)}
                              </strong>
                            </span>
                            <span
                              data-testid="reduction-badge"
                              className={`inline-flex items-center rounded-full px-2 py-0.5 text-[11px] font-medium ${
                                (job.reductionPercent ?? 0) > 0
                                  ? "bg-emerald-50 text-emerald-700 border border-emerald-200"
                                  : "bg-neutral-100 text-neutral-600 border border-neutral-200"
                              }`}
                            >
                              {(job.reductionPercent ?? 0) > 0
                                ? `-${job.reductionPercent?.toFixed(1)}% saved`
                                : "Optimized"}
                            </span>
                            {meetsTarget !== null && (
                              <span
                                className={`inline-flex items-center rounded-full px-2 py-0.5 text-[11px] font-medium ${
                                  meetsTarget
                                    ? "bg-emerald-50 text-emerald-700"
                                    : "bg-amber-50 text-amber-700"
                                }`}
                              >
                                {meetsTarget
                                  ? `Under ${targetSizeMb} MB`
                                  : `Above ${targetSizeMb} MB`}
                              </span>
                            )}
                          </div>
                        )}

                        {job.status === "error" && (
                          <p className="text-xs text-red-600 mt-0.5">
                            {job.errorMessage || "Failed to compress"}
                          </p>
                        )}
                      </div>
                    </div>

                    <div className="flex items-center gap-2 self-end sm:self-center shrink-0">
                      {job.status === "done" && job.downloadUrl && (
                        <button
                          type="button"
                          data-testid={`download-${job.file.name}`}
                          onClick={() => triggerDownload(job)}
                          className="inline-flex items-center gap-1.5 rounded-lg border border-neutral-200 bg-white px-3 py-1.5 text-xs font-medium text-neutral-900 hover:bg-neutral-50 transition-colors cursor-pointer"
                        >
                          <Download className="w-3.5 h-3.5" />
                          Download
                        </button>
                      )}
                      <button
                        type="button"
                        aria-label={`Remove ${job.file.name}`}
                        onClick={() => removeJob(job.id)}
                        disabled={job.status === "compressing"}
                        className="p-1.5 text-neutral-400 hover:text-neutral-700 transition-colors disabled:opacity-40 cursor-pointer"
                      >
                        <X className="w-4 h-4" />
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>

            {completedJobs.length > 1 && (
              <div className="flex items-center justify-between rounded-xl bg-neutral-100 px-4 py-3 text-xs text-neutral-700">
                <span>
                  Batch total: <strong>{formatBytes(totalOriginal)}</strong> →{" "}
                  <strong>{formatBytes(totalCompressed)}</strong>
                </span>
                <span className="font-semibold text-emerald-700">
                  {totalSavedPercent.toFixed(1)}% total saved
                </span>
              </div>
            )}
          </section>
        )}
      </div>
    </main>
  );
}
