import { useEffect, useRef, useState, type ReactNode } from "react";
import { AlignCenter, AlignLeft, AlignRight, Bold, Italic, Link2, List, Smile, Underline } from "lucide-react";
import { cn } from "@/lib/cn";
import { useT } from "@/i18n";
import { Button } from "@/components/ui/button";
import { FieldReset, useFieldControl } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";

const EMOJI = ["😀", "😊", "😉", "😍", "🤔", "😎", "🥳", "👍", "👏", "🙏", "💪", "🎉", "🔥", "✅", "⭐", "❤️", "📌", "📅", "💼", "🚀"];
const ALLOWED_TAGS = new Set(["B", "STRONG", "I", "EM", "U", "A", "UL", "OL", "LI", "P", "DIV", "BR", "SPAN"]);

type Align = "left" | "center" | "right";

/** A block's alignment: `data-align` (what this editor writes) or, in text saved earlier, an inline `text-align` /
 *  `align`. Read from the attribute's text: the platform's CSP (style-src 'self') never applies an inline style, so
 *  alignment is carried by the attribute and styled in globals.css (`.hr-prose [data-align]`). */
const alignOf = (element: Element): Align => {
  const value = (element.getAttribute("data-align") ?? /text-align\s*:\s*(center|right)/i.exec(element.getAttribute("style") ?? "")?.[1] ?? element.getAttribute("align") ?? "").toLowerCase();
  return value === "center" || value === "right" ? value : "left";
};

/** Keeps formatting tags only; drops scripts, styles (alignment is kept as `data-align`), event handlers and non-http links. */
export function sanitizeHtml(html: string): string {
  if (typeof document === "undefined") return "";
  const template = document.createElement("template");
  template.innerHTML = html;
  const walk = (node: Node) => {
    for (const child of Array.from(node.childNodes)) {
      if (child.nodeType === Node.ELEMENT_NODE) {
        const element = child as HTMLElement;
        if (!ALLOWED_TAGS.has(element.tagName)) {
          if (["SCRIPT", "STYLE", "IFRAME", "OBJECT"].includes(element.tagName)) element.remove();
          else {
            walk(element);
            element.replaceWith(...Array.from(element.childNodes));
          }
          continue;
        }
        const align = alignOf(element);
        const href = element.getAttribute("href");
        for (const attribute of Array.from(element.attributes)) element.removeAttribute(attribute.name);
        if (align !== "left") element.setAttribute("data-align", align);
        if (element.tagName === "A" && href && /^(https?:|mailto:)/i.test(href)) {
          element.setAttribute("href", href);
          element.setAttribute("target", "_blank");
          element.setAttribute("rel", "noopener noreferrer");
        }
        walk(element);
      } else if (child.nodeType !== Node.TEXT_NODE) {
        child.remove();
      }
    }
  };
  walk(template.content);
  return template.innerHTML;
}

const isEmptyHtml = (html: string) => html.replace(/<br\s*\/?>(\s)*/gi, "").replace(/<(div|p)>\s*<\/(div|p)>/gi, "").trim() === "";

export interface RichTextEditorProps {
  /** HTML string. */
  value?: string;
  onChange?: (html: string) => void;
  placeholder?: string;
  /** Minimum height of the writing area in px. Default 180. */
  minHeight?: number;
  invalid?: boolean;
  disabled?: boolean;
  id?: string;
  className?: string;
  "aria-label"?: string;
  "aria-describedby"?: string;
  onBlur?: () => void;
}

function ToolButton({ label, active, onClick, children }: { label: string; active?: boolean; onClick: () => void; children: ReactNode }) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      aria-pressed={active}
      onMouseDown={(event) => event.preventDefault()}
      onClick={onClick}
      className={cn(
        "grid size-9 place-items-center rounded-sm text-ink transition-colors duration-150 ease-out hover:bg-subtle [&_svg]:size-5",
        active && "bg-brand-soft text-brand hover:bg-brand-soft",
      )}
    >
      {children}
    </button>
  );
}

/** Lightweight contenteditable editor with the reference toolbar: B, I, U, emoji, link, bullet list, align. Value in / out as HTML. */
export function RichTextEditor({ value = "", onChange, placeholder, minHeight = 180, invalid: invalidProp, disabled = false, id, className, onBlur, ...aria }: RichTextEditorProps) {
  const t = useT();
  const resolvedPlaceholder = placeholder ?? t("components.editor.placeholder");
  const field = useFieldControl();
  const invalid = invalidProp ?? Boolean(field.invalid);
  const editorRef = useRef<HTMLDivElement>(null);
  const lastEmitted = useRef<string | null>(null);
  const savedRange = useRef<Range | null>(null);
  const [active, setActive] = useState({ bold: false, italic: false, underline: false, list: false, align: "left" as Align });
  const [linkOpen, setLinkOpen] = useState(false);
  const [emojiOpen, setEmojiOpen] = useState(false);
  const [url, setUrl] = useState("");

  // Sync external value → DOM, but never while the change came from typing here.
  useEffect(() => {
    const editor = editorRef.current;
    if (!editor || value === lastEmitted.current) return;
    editor.innerHTML = sanitizeHtml(value);
    lastEmitted.current = value;
  }, [value]);

  const emit = () => {
    const editor = editorRef.current;
    if (!editor) return;
    const html = isEmptyHtml(editor.innerHTML) ? "" : sanitizeHtml(editor.innerHTML);
    if (html === "" && editor.innerHTML !== "") editor.innerHTML = "";
    lastEmitted.current = html;
    onChange?.(html);
  };

  /** The editor's top-level blocks (lines, lists) the selection touches. */
  const selectedBlocks = (): HTMLElement[] => {
    const editor = editorRef.current;
    const selection = window.getSelection();
    if (!editor || !selection || selection.rangeCount === 0) return [];
    const range = selection.getRangeAt(0);
    if (!editor.contains(range.commonAncestorContainer)) return [];
    return Array.from(editor.children).filter((child): child is HTMLElement => child instanceof HTMLElement && child.tagName !== "BR" && range.intersectsNode(child));
  };

  const refresh = () => {
    if (typeof document === "undefined") return;
    const state = (command: string) => {
      try {
        return document.queryCommandState(command);
      } catch {
        return false;
      }
    };
    setActive({
      bold: state("bold"),
      italic: state("italic"),
      underline: state("underline"),
      list: state("insertUnorderedList"),
      align: alignOf(selectedBlocks()[0] ?? document.createElement("div")),
    });
  };

  const saveSelection = () => {
    const selection = window.getSelection();
    const editor = editorRef.current;
    if (selection && selection.rangeCount > 0 && editor?.contains(selection.anchorNode)) savedRange.current = selection.getRangeAt(0).cloneRange();
  };
  const restoreSelection = () => {
    const editor = editorRef.current;
    if (!editor) return;
    editor.focus();
    const selection = window.getSelection();
    if (savedRange.current && selection) {
      selection.removeAllRanges();
      selection.addRange(savedRange.current);
    }
  };

  const run = (command: string, argument?: string) => {
    if (disabled) return;
    editorRef.current?.focus();
    document.execCommand(command, false, argument);
    emit();
    refresh();
  };

  /** Alignment without an inline style (execCommand's justify* writes one, which the CSP refuses): the block gets `data-align`. */
  const align = (next: Align) => {
    if (disabled) return;
    editorRef.current?.focus();
    let blocks = selectedBlocks();
    if (blocks.length === 0) {
      document.execCommand("formatBlock", false, "div"); // a first line typed straight into the editor has no block yet
      blocks = selectedBlocks();
    }
    for (const block of blocks) {
      block.removeAttribute("style");
      if (next === "left") block.removeAttribute("data-align");
      else block.setAttribute("data-align", next);
    }
    emit();
    refresh();
  };

  const nextAlign = active.align === "left" ? "center" : active.align === "center" ? "right" : "left";
  const AlignIcon = active.align === "center" ? AlignCenter : active.align === "right" ? AlignRight : AlignLeft;

  const applyLink = () => {
    const href = /^(https?:|mailto:)/i.test(url.trim()) ? url.trim() : url.trim() ? `https://${url.trim()}` : "";
    setLinkOpen(false);
    setUrl("");
    if (!href) return;
    restoreSelection();
    const selection = window.getSelection();
    if (selection && selection.isCollapsed) document.execCommand("insertHTML", false, `<a href="${href.replace(/"/g, "&quot;")}">${href.replace(/</g, "&lt;")}</a>`);
    else document.execCommand("createLink", false, href);
    emit();
  };

  return (
    <div
      className={cn(
        "overflow-hidden rounded-control border bg-surface transition-[border-color,box-shadow] duration-150 ease-out",
        invalid ? "border-danger focus-within:shadow-focus-danger" : "border-line focus-within:border-focus focus-within:shadow-focus",
        disabled && "pointer-events-none bg-disabled opacity-70",
        className,
      )}
    >
      <div role="toolbar" aria-label={t("components.editor.toolbar")} className="flex flex-wrap items-center gap-1.5 border-b border-line px-4 py-2.5">
        <ToolButton label={t("components.editor.bold")} active={active.bold} onClick={() => run("bold")}>
          <Bold strokeWidth={2.25} />
        </ToolButton>
        <ToolButton label={t("components.editor.italic")} active={active.italic} onClick={() => run("italic")}>
          <Italic />
        </ToolButton>
        <ToolButton label={t("components.editor.underline")} active={active.underline} onClick={() => run("underline")}>
          <Underline />
        </ToolButton>
        <Popover open={emojiOpen} onOpenChange={(next) => (next ? (saveSelection(), setEmojiOpen(true)) : setEmojiOpen(false))}>
          <PopoverTrigger asChild>
            <button type="button" aria-label={t("components.editor.emoji")} title={t("components.editor.emoji")} onMouseDown={(event) => event.preventDefault()} className="grid size-9 place-items-center rounded-sm text-ink transition-colors duration-150 hover:bg-subtle [&_svg]:size-5">
              <Smile />
            </button>
          </PopoverTrigger>
          <PopoverContent padding="sm" className="grid w-[232px] grid-cols-5 gap-1" onCloseAutoFocus={(event) => event.preventDefault()}>
            {EMOJI.map((emoji) => (
              <button
                key={emoji}
                type="button"
                className="grid size-10 place-items-center rounded-sm text-xl transition-colors duration-150 hover:bg-subtle"
                onClick={() => {
                  setEmojiOpen(false);
                  restoreSelection();
                  document.execCommand("insertText", false, emoji);
                  emit();
                }}
              >
                {emoji}
              </button>
            ))}
          </PopoverContent>
        </Popover>
        <Popover open={linkOpen} onOpenChange={(next) => (next ? (saveSelection(), setLinkOpen(true)) : setLinkOpen(false))}>
          <PopoverTrigger asChild>
            <button type="button" aria-label={t("components.editor.link")} title={t("components.editor.link")} onMouseDown={(event) => event.preventDefault()} className="grid size-9 place-items-center rounded-sm text-ink transition-colors duration-150 hover:bg-subtle [&_svg]:size-5">
              <Link2 />
            </button>
          </PopoverTrigger>
          <PopoverContent className="flex w-[320px] items-center gap-2" onCloseAutoFocus={(event) => event.preventDefault()}>
            <FieldReset>
            <Input
              size="sm"
              autoFocus
              placeholder="https://"
              aria-label={t("components.editor.linkAddress")}
              value={url}
              onChange={(event) => setUrl(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter") {
                  event.preventDefault();
                  applyLink();
                }
              }}
            />
            <Button size="sm" onClick={applyLink}>
              {t("common.action.add")}
            </Button>
            </FieldReset>
          </PopoverContent>
        </Popover>
        <ToolButton label={t("components.editor.bulletList")} active={active.list} onClick={() => run("insertUnorderedList")}>
          <List />
        </ToolButton>
        <ToolButton label={t(nextAlign === "center" ? "components.editor.alignCenter" : nextAlign === "right" ? "components.editor.alignRight" : "components.editor.alignLeft")} active={active.align !== "left"} onClick={() => align(nextAlign)}>
          <AlignIcon />
        </ToolButton>
      </div>
      <div
        ref={editorRef}
        id={id ?? field.id}
        role="textbox"
        aria-multiline="true"
        aria-invalid={invalid || undefined}
        aria-label={aria["aria-label"] ?? resolvedPlaceholder}
        aria-describedby={aria["aria-describedby"] ?? field.describedBy}
        contentEditable={!disabled}
        suppressContentEditableWarning
        data-placeholder={resolvedPlaceholder}
        className="hr-prose overflow-y-auto px-[18px] py-4 font-medium outline-none"
        style={{ minHeight, maxHeight: Math.max(minHeight * 2, 360) }}
        onInput={emit}
        onKeyUp={refresh}
        onMouseUp={refresh}
        onFocus={refresh}
        onBlur={() => {
          saveSelection();
          onBlur?.();
        }}
        onPaste={(event) => {
          event.preventDefault();
          document.execCommand("insertText", false, event.clipboardData.getData("text/plain"));
        }}
      />
    </div>
  );
}

export interface RichTextContentProps {
  html: string;
  className?: string;
}

/** Safely renders HTML produced by `RichTextEditor` (sanitised again on output). */
export function RichTextContent({ html, className }: RichTextContentProps) {
  return <div className={cn("hr-prose", className)} dangerouslySetInnerHTML={{ __html: sanitizeHtml(html) }} />;
}
