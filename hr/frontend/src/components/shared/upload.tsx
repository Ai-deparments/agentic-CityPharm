import { forwardRef, useId, useRef, useState, type DragEvent, type ReactNode } from "react";
import { FileText, FileUp, Upload, X } from "lucide-react";
import { cn } from "@/lib/cn";
import { useT } from "@/i18n";
import { Button } from "@/components/ui/button";
import { useFieldControl } from "@/components/ui/field";
import { controlShell } from "@/components/ui/input";
import { UploadIllustration } from "./illustrations";

const formatSize = (bytes: number) => (bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / (1024 * 1024)).toFixed(1)} MB`);

function filterFiles(list: FileList | readonly File[], accept: string | undefined, maxSizeMb: number | undefined) {
  const rules = (accept ?? "").split(",").map((rule) => rule.trim().toLowerCase()).filter(Boolean);
  const accepted: File[] = [];
  let rejected = 0;
  for (const file of Array.from(list)) {
    const name = file.name.toLowerCase();
    const type = file.type.toLowerCase();
    const typeOk =
      rules.length === 0 || rules.some((rule) => (rule.startsWith(".") ? name.endsWith(rule) : rule.endsWith("/*") ? type.startsWith(rule.slice(0, -1)) : type === rule));
    const sizeOk = maxSizeMb === undefined || file.size <= maxSizeMb * 1024 * 1024;
    if (typeOk && sizeOk) accepted.push(file);
    else rejected += 1;
  }
  return { accepted, rejected };
}

export interface UploadDropzoneProps {
  /** Controlled list of chosen files. Omit to let the component keep its own list. */
  value?: readonly File[];
  /** Called with the full list after every add / remove. */
  onChange?: (files: File[]) => void;
  /** Same syntax as `<input accept>`: ".pdf,.docx" or "image/*". */
  accept?: string;
  multiple?: boolean;
  maxSizeMb?: number;
  title?: ReactNode;
  subtitle?: ReactNode;
  buttonLabel?: string;
  /** Smaller illustration and paddings for narrow drawers / modals. */
  compact?: boolean;
  invalid?: boolean;
  disabled?: boolean;
  id?: string;
  className?: string;
  "aria-describedby"?: string;
}

/** Drop zone with the folder illustration (frames 27, 72). Click the button or drop files; chosen files are listed below. */
export function UploadDropzone({
  value,
  onChange,
  accept,
  multiple = true,
  maxSizeMb,
  title,
  subtitle,
  buttonLabel,
  compact = false,
  invalid: invalidProp,
  disabled = false,
  id,
  className,
  ...aria
}: UploadDropzoneProps) {
  const t = useT();
  const field = useFieldControl();
  const invalid = invalidProp ?? Boolean(field.invalid);
  const inputRef = useRef<HTMLInputElement>(null);
  const [inner, setInner] = useState<readonly File[]>([]);
  const [dragging, setDragging] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const files = value ?? inner;

  const commit = (next: File[]) => {
    setInner(next);
    onChange?.(next);
  };
  const add = (list: FileList | readonly File[]) => {
    const { accepted, rejected } = filterFiles(list, accept, maxSizeMb);
    setNotice(
      rejected > 0
        ? t("components.upload.skipped", {
            count: rejected,
            reason: maxSizeMb ? t("components.upload.reasonTypeOrSize", { max: maxSizeMb }) : t("components.upload.reasonType"),
          })
        : null,
    );
    if (accepted.length === 0) return;
    commit(multiple ? [...files, ...accepted] : [accepted[0]]);
  };
  const onDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setDragging(false);
    if (!disabled) add(event.dataTransfer.files);
  };

  return (
    <div className={cn("flex flex-col gap-3", className)}>
      <div
        onDragOver={(event) => {
          event.preventDefault();
          if (!disabled) setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        data-dragging={dragging || undefined}
        className={cn(
          "flex flex-col items-center justify-center rounded-card border bg-surface text-center transition-[border-color,background-color] duration-150 ease-out",
          compact ? "px-6 py-8" : "min-h-[420px] px-8 py-12",
          dragging ? "border-dashed border-brand bg-brand-soft/50" : invalid ? "border-danger" : "border-line",
          disabled && "opacity-55",
        )}
      >
        <UploadIllustration className={cn("transition-transform duration-200 ease-out", compact ? "w-[120px]" : "w-[180px]", dragging && "scale-105")} />
        <p className={cn("font-bold text-ink", compact ? "mt-4 text-base" : "mt-6 text-xl")}>{dragging ? t("components.upload.drop") : (title ?? t("components.upload.title"))}</p>
        <p className={cn("font-medium text-ink", compact ? "mt-1.5 text-xs" : "mt-3 text-sm")}>{subtitle ?? t("components.upload.subtitle")}</p>
        <Button className={compact ? "mt-5" : "mt-7"} size={compact ? "md" : "lg"} leadingIcon={<FileUp />} disabled={disabled} onClick={() => inputRef.current?.click()}>
          {buttonLabel ?? t("common.action.uploadFile")}
        </Button>
        <input
          ref={inputRef}
          id={id ?? field.id}
          type="file"
          className="sr-only"
          tabIndex={-1}
          accept={accept}
          multiple={multiple}
          disabled={disabled}
          onChange={(event) => {
            if (event.target.files) add(event.target.files);
            event.target.value = "";
          }}
          {...aria}
        />
      </div>
      {notice ? <p className="text-xs font-medium text-danger">{notice}</p> : null}
      {files.length > 0 ? (
        <ul className="flex flex-col gap-2">
          {files.map((file, index) => (
            <li key={`${file.name}-${index}`} className="flex items-center gap-3 rounded-control border border-line px-4 py-2.5">
              <span className="grid size-9 shrink-0 place-items-center rounded-sm bg-brand-soft text-brand">
                <FileText className="size-[18px]" />
              </span>
              <span className="min-w-0 flex-1">
                <span className="block truncate text-sm font-semibold text-ink">{file.name}</span>
                <span className="block text-xs font-medium text-ink-3">{formatSize(file.size)}</span>
              </span>
              <button
                type="button"
                aria-label={t("components.upload.removeNamed", { name: file.name })}
                onClick={() => commit(files.filter((_, i) => i !== index))}
                className="grid size-8 shrink-0 place-items-center rounded-sm text-ink-2 transition-colors duration-150 hover:bg-subtle hover:text-danger"
              >
                <X className="size-4" />
              </button>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

export interface FileFieldProps {
  value?: File | null;
  onChange?: (file: File | null) => void;
  /** Name shown when there is an already-uploaded file but no `File` object (edit forms). */
  fileName?: string | null;
  placeholder?: string;
  accept?: string;
  maxSizeMb?: number;
  invalid?: boolean;
  disabled?: boolean;
  id?: string;
  className?: string;
  "aria-describedby"?: string;
}

/** Single-line upload field: "Ilova yuklash" + upload icon (frame 34). Put the helper text in `<Field hint>`. */
export const FileField = forwardRef<HTMLButtonElement, FileFieldProps>(function FileField(
  { value, onChange, fileName, placeholder, accept, maxSizeMb, invalid: invalidProp, disabled = false, id, className, ...aria },
  ref,
) {
  const t = useT();
  const field = useFieldControl();
  const invalid = invalidProp ?? Boolean(field.invalid);
  const inputRef = useRef<HTMLInputElement>(null);
  const generatedId = useId();
  const [inner, setInner] = useState<File | null>(null);
  const file = value === undefined ? inner : value;
  const shownName = file?.name ?? fileName ?? null;

  const commit = (next: File | null) => {
    setInner(next);
    onChange?.(next);
  };

  return (
    <div className={cn(controlShell({ invalid, disabled }), "relative justify-between", className)}>
      <button
        ref={ref}
        id={id ?? field.id ?? generatedId}
        type="button"
        disabled={disabled}
        onClick={() => inputRef.current?.click()}
        aria-invalid={invalid || undefined}
        className="flex h-full min-w-0 flex-1 items-center gap-2 text-left outline-none"
        {...aria}
      >
        <span className={cn("truncate", !shownName && "text-ink-3")}>{shownName ?? placeholder ?? t("components.upload.attachment")}</span>
      </button>
      {shownName && !disabled ? (
        <button
          type="button"
          aria-label={t("components.upload.remove")}
          onClick={() => commit(null)}
          className="grid size-7 shrink-0 place-items-center rounded-sm text-ink-2 transition-colors duration-150 hover:bg-subtle hover:text-danger"
        >
          <X className="size-4" />
        </button>
      ) : (
        <Upload className="pointer-events-none size-5 shrink-0 text-ink" strokeWidth={1.75} aria-hidden />
      )}
      <input
        ref={inputRef}
        type="file"
        className="sr-only"
        tabIndex={-1}
        accept={accept}
        disabled={disabled}
        onChange={(event) => {
          const picked = event.target.files ? filterFiles(event.target.files, accept, maxSizeMb).accepted[0] : undefined;
          if (picked) commit(picked);
          event.target.value = "";
        }}
      />
    </div>
  );
});
