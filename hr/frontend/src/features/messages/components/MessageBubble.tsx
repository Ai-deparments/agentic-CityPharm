import { useEffect, useState } from "react";
import { CheckCheck, Pause, Play, Smile } from "lucide-react";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui";
import { useT } from "@/i18n";
import { cn } from "@/lib/cn";
import { formatTime } from "@/lib/format";
import { ME, REACTIONS, type Message } from "../data/messages";

const WAVE = [6, 10, 14, 9, 16, 12, 7, 11, 15, 9, 6, 13, 17, 10, 8, 12, 15, 9, 7, 11, 14, 8, 6, 10];
const pad = (value: number) => String(value).padStart(2, "0");
const clock = (seconds: number) => `${pad(Math.floor(seconds / 60))}:${pad(seconds % 60)}`;

function ReactionPicker({ onPick }: { onPick: (emoji: string) => void }) {
  const t = useT();
  const [open, setOpen] = useState(false);
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <button
          type="button"
          aria-label={t("messages.bubble.addReaction")}
          className="grid size-7 shrink-0 place-items-center self-center rounded-full text-ink-3 outline-none transition-colors duration-150 hover:bg-subtle hover:text-ink focus-visible:ring-2 focus-visible:ring-brand/60"
        >
          <Smile className="size-[18px]" strokeWidth={1.6} />
        </button>
      </PopoverTrigger>
      <PopoverContent side="right" align="start" sideOffset={6} padding="none" className="flex w-auto items-center gap-1 rounded-full px-3 py-2">
        {REACTIONS.map((emoji) => (
          <button
            key={emoji}
            type="button"
            aria-label={t("messages.bubble.reactWith", { emoji })}
            className="grid size-9 place-items-center rounded-full text-[22px] leading-none transition-transform duration-150 hover:scale-125"
            onClick={() => {
              onPick(emoji);
              setOpen(false);
            }}
          >
            {emoji}
          </button>
        ))}
      </PopoverContent>
    </Popover>
  );
}

function VoiceBody({ durationSec }: { durationSec: number }) {
  const t = useT();
  const [playing, setPlaying] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  useEffect(() => {
    if (!playing) return;
    const timer = window.setInterval(() => {
      setElapsed((current) => {
        if (current + 1 >= durationSec) {
          setPlaying(false);
          return 0;
        }
        return current + 1;
      });
    }, 1000);
    return () => window.clearInterval(timer);
  }, [playing, durationSec]);
  const progress = elapsed / durationSec;
  return (
    <span className="flex items-center gap-3">
      <button
        type="button"
        aria-label={playing ? t("messages.bubble.pause") : t("messages.bubble.play")}
        onClick={() => setPlaying((current) => !current)}
        className="grid size-7 place-items-center rounded-full text-ink outline-none transition-colors duration-150 hover:bg-line focus-visible:ring-2 focus-visible:ring-brand/60"
      >
        {playing ? <Pause className="size-4 fill-current" /> : <Play className="size-4 fill-current" />}
      </button>
      <span className="flex h-5 items-center gap-[3px]" aria-hidden>
        {WAVE.map((height, index) => (
          <span key={index} className={cn("w-[2.5px] rounded-full transition-colors duration-150", index / WAVE.length < progress || !playing ? "bg-brand" : "bg-brand/35")} style={{ height }} />
        ))}
      </span>
      <span className="text-xs font-semibold text-ink tabular-nums">{clock(playing ? elapsed : durationSec)}</span>
    </span>
  );
}

interface MessageBubbleProps {
  message: Message;
  onReact: (messageId: string, emoji: string) => void;
}

export function MessageBubble({ message, onReact }: MessageBubbleProps) {
  const t = useT();
  const mine = message.senderId === ME;
  const time = formatTime(message.sentAt);
  const chips = message.reactions.length > 0 && (
    <span className={cn("absolute -bottom-3 flex gap-1", mine ? "left-2" : "right-2")}>
      {message.reactions.map((emoji) => (
        <button
          key={emoji}
          type="button"
          aria-label={t("messages.bubble.removeReaction", { emoji })}
          onClick={() => onReact(message.id, emoji)}
          className="grid size-7 place-items-center rounded-full bg-surface text-base leading-none shadow-raised transition-transform duration-150 hover:scale-110"
        >
          {emoji}
        </button>
      ))}
    </span>
  );

  return (
    <div className={cn("flex w-full flex-col", mine ? "items-end" : "items-start")}>
      <div className={cn("flex max-w-[78%] items-stretch gap-3", mine && "flex-row-reverse")}>
        <div
          className={cn(
            "relative rounded-2xl text-[13px] font-medium leading-5 text-ink",
            mine ? "bg-brand-soft" : "bg-subtle",
            message.kind === "image" ? "p-2" : "px-5 py-3.5",
            message.kind === "voice" && "pr-6",
          )}
        >
          {message.kind === "voice" ? (
            <VoiceBody durationSec={message.durationSec ?? 0} />
          ) : message.kind === "image" ? (
            <>
              {message.imageUrl ? <img src={message.imageUrl} alt="" className="block h-[184px] w-[400px] max-w-full rounded-xl object-cover" draggable={false} /> : null}
              {message.text ? <p className="px-2 pb-1 pt-2.5">{message.text}</p> : null}
            </>
          ) : (
            <p className="whitespace-pre-wrap break-words">{message.text}</p>
          )}
          {chips}
        </div>
        {!mine ? <ReactionPicker onPick={(emoji) => onReact(message.id, emoji)} /> : null}
      </div>
      <span className={cn("mt-1.5 flex items-center gap-1.5 text-xs font-medium text-ink-3", message.reactions.length > 0 && "mt-4")}>
        {time}
        {mine ? (
          <CheckCheck className={cn("size-4", message.status === "read" ? "text-ink-3" : "text-line-strong")} strokeWidth={1.75} aria-label={message.status === "read" ? t("messages.status.read") : t("messages.status.sent")} />
        ) : null}
      </span>
    </div>
  );
}
