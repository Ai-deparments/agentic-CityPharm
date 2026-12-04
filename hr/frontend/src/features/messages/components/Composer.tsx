import { useRef, useState, type KeyboardEvent } from "react";
import { BarChart3, FileText, Image as ImageIcon, Mic, Paperclip, SendHorizontal, UserRound } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { toast } from "sonner";
import { useT, type MessageKey } from "@/i18n";
import { cn } from "@/lib/cn";
import type { SendMessageInput } from "../api/messages";

const ATTACHMENTS = [
  { key: "contact", labelKey: "messages.composer.attachContact", Icon: UserRound },
  { key: "poll", labelKey: "messages.composer.attachPoll", Icon: BarChart3 },
  { key: "document", labelKey: "messages.composer.attachDocument", Icon: FileText },
  { key: "image", labelKey: "messages.composer.attachImage", Icon: ImageIcon },
] as const satisfies readonly { key: string; labelKey: MessageKey; Icon: typeof UserRound }[];

const pad = (value: number) => String(value).padStart(2, "0");

interface ComposerProps {
  conversationId: string;
  disabled?: boolean;
  pending?: boolean;
  onSend: (input: SendMessageInput) => void;
}

/** Frame 129 / 130 composer: attachment button (stacked menu), input, green round mic / send button. */
export function Composer({ conversationId, disabled = false, pending = false, onSend }: ComposerProps) {
  const t = useT();
  const [text, setText] = useState("");
  const [menuOpen, setMenuOpen] = useState(false);
  const [recording, setRecording] = useState<number | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const timerRef = useRef<number | null>(null);

  const canSend = text.trim().length > 0;

  const send = () => {
    if (!canSend || disabled || pending) return;
    onSend({ conversationId, kind: "text", text: text.trim() });
    setText("");
  };

  const onKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      send();
    }
  };

  const toggleRecording = () => {
    if (recording === null) {
      setRecording(0);
      timerRef.current = window.setInterval(() => setRecording((value) => (value ?? 0) + 1), 1000);
      return;
    }
    if (timerRef.current) window.clearInterval(timerRef.current);
    const seconds = Math.max(1, recording);
    setRecording(null);
    onSend({ conversationId, kind: "voice", durationSec: seconds });
  };

  const pickImage = (file: File | null) => {
    if (!file) return;
    if (!file.type.startsWith("image/")) {
      toast.error(t("messages.composer.onlyImages"));
      return;
    }
    const reader = new FileReader();
    reader.onload = () => onSend({ conversationId, kind: "image", imageUrl: String(reader.result), text: text.trim() || undefined });
    reader.onerror = () => toast.error(t("messages.composer.imageReadError"));
    reader.readAsDataURL(file);
    setText("");
  };

  const onAttachment = (key: (typeof ATTACHMENTS)[number]["key"]) => {
    setMenuOpen(false);
    if (key === "image" || key === "document") {
      fileRef.current?.click();
      return;
    }
    toast.info(key === "contact" ? t("messages.composer.contactUnavailable") : t("messages.composer.pollUnavailable"));
  };

  const sendAria = canSend ? t("messages.composer.send") : recording !== null ? t("messages.composer.stopAndSend") : t("messages.composer.record");

  return (
    <div className="relative flex items-center gap-3 border-t border-line px-6 py-4">
      <div className="relative">
        <AnimatePresence>
          {menuOpen ? (
            <motion.ul
              key="attachment-menu"
              role="menu"
              aria-label={t("messages.composer.attachments")}
              initial="hidden"
              animate="shown"
              exit="hidden"
              className="absolute bottom-[calc(100%+10px)] left-[-4px] flex flex-col gap-2.5"
            >
              {ATTACHMENTS.map(({ key, labelKey, Icon }, index) => (
                <motion.li
                  key={key}
                  variants={{
                    hidden: { opacity: 0, y: 8, scale: 0.9, transition: { duration: 0.12 } },
                    shown: { opacity: 1, y: 0, scale: 1, transition: { duration: 0.18, delay: (ATTACHMENTS.length - 1 - index) * 0.04 } },
                  }}
                >
                  <button
                    type="button"
                    role="menuitem"
                    aria-label={t(labelKey)}
                    title={t(labelKey)}
                    onClick={() => onAttachment(key)}
                    className="grid size-12 place-items-center rounded-full bg-primary text-primary-fg shadow-raised outline-none transition-[background-color,transform] duration-150 hover:bg-primary-hover active:scale-95 focus-visible:ring-2 focus-visible:ring-brand/60"
                  >
                    <Icon className="size-5" strokeWidth={1.6} />
                  </button>
                </motion.li>
              ))}
            </motion.ul>
          ) : null}
        </AnimatePresence>
        <button
          type="button"
          aria-label={t("messages.composer.addAttachment")}
          aria-expanded={menuOpen}
          aria-haspopup="menu"
          disabled={disabled}
          onClick={() => setMenuOpen((open) => !open)}
          className={cn(
            "grid size-10 place-items-center rounded-full text-ink outline-none transition-[background-color,transform] duration-150 hover:bg-subtle focus-visible:ring-2 focus-visible:ring-brand/60 disabled:opacity-40",
            menuOpen && "rotate-45 bg-subtle",
          )}
        >
          <Paperclip className="size-[22px]" strokeWidth={1.6} />
        </button>
        <input
          ref={fileRef}
          type="file"
          accept="image/*,.pdf,.doc,.docx"
          className="sr-only"
          tabIndex={-1}
          onChange={(event) => {
            pickImage(event.target.files?.[0] ?? null);
            event.target.value = "";
          }}
        />
      </div>

      {recording !== null ? (
        <div className="flex h-12 flex-1 items-center gap-3 rounded-full bg-danger-soft px-5 text-sm font-semibold text-danger" role="status" aria-live="polite">
          <span className="size-2.5 animate-pulse rounded-full bg-danger" aria-hidden />
          {t("messages.composer.recording", { time: `${pad(Math.floor(recording / 60))}:${pad(recording % 60)}` })}
          <button
            type="button"
            className="ml-auto text-xs font-semibold text-ink-2 hover:text-ink"
            onClick={() => {
              if (timerRef.current) window.clearInterval(timerRef.current);
              setRecording(null);
            }}
          >
            {t("common.action.cancel")}
          </button>
        </div>
      ) : (
        <input
          type="text"
          aria-label={t("messages.composer.messageAria")}
          placeholder={t("messages.composer.placeholder")}
          value={text}
          disabled={disabled}
          onChange={(event) => setText(event.target.value)}
          onKeyDown={onKeyDown}
          className="h-12 flex-1 bg-transparent text-sm font-medium text-ink outline-none placeholder:text-ink-3 disabled:opacity-50"
        />
      )}

      <button
        type="button"
        aria-label={sendAria}
        disabled={disabled || pending}
        onClick={canSend ? send : toggleRecording}
        className={cn(
          "grid size-14 shrink-0 place-items-center rounded-full text-white shadow-[0_8px_20px_-6px_rgba(78,167,101,0.6)] outline-none transition-[background-color,transform] duration-150 hover:bg-brand-hover active:scale-95 focus-visible:ring-2 focus-visible:ring-brand/60 focus-visible:ring-offset-2 disabled:opacity-60",
          recording !== null ? "bg-danger hover:bg-danger-hover" : "bg-brand",
        )}
      >
        {canSend ? <SendHorizontal className="size-5" strokeWidth={1.8} /> : <Mic className="size-5" strokeWidth={1.8} />}
      </button>
    </div>
  );
}
