import { useState, type DragEvent } from "react";
import { UploadIcon, cx } from "./ui";

/**
 * Shared upload surface (registration, timetable): a dashed brand-red drop zone with the upload icon in brand red,
 * a "Browse files" link and a visually hidden file input. Brand tokens only. The highlight on drag-over is stronger
 * (solid brand border, light-red fill) than at rest. The file input is visually hidden, so `focus-within` draws the keyboard focus ring on the zone.
 */
export function FileDrop({ id, accept, inputLabel, file, onFile, hint, prompt = "Choose a file or drag and drop" }: {
  id: string; accept: string; inputLabel: string; file: File | null; onFile: (f: File | null) => void; hint: string; prompt?: string;
}) {
  const [drag, setDrag] = useState(false);
  function onDrop(e: DragEvent) {
    e.preventDefault(); setDrag(false);
    const f = e.dataTransfer.files?.[0];
    if (f) onFile(f);
  }
  return (
    <div data-testid="file-drop" data-dragging={drag} onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)} onDrop={onDrop}
      className={cx("mx-auto flex max-w-md flex-col items-center rounded-xl border-2 border-dashed px-4 py-6 text-center transition-colors focus-within:border-brand focus-within:ring-4 focus-within:ring-brand/25", drag ? "border-brand bg-brand-light" : "border-brand/40 bg-surface")}>
      <span className="flex h-16 w-16 items-center justify-center rounded-xl border-2 border-dashed border-brand/40 bg-brand-light text-brand"><UploadIcon /></span>
      <p className="mt-4 text-lg font-semibold text-ink">{file ? file.name : prompt}</p>
      <p className="mt-1 text-xs text-ink-muted">{hint}</p>
      <label htmlFor={id} className="mt-3 cursor-pointer text-xs font-semibold text-brand hover:text-brand-dark hover:underline">Browse files</label>
      <input id={id} type="file" accept={accept} aria-label={inputLabel} className="sr-only" onChange={(e) => onFile(e.target.files?.[0] ?? null)} />
    </div>
  );
}
