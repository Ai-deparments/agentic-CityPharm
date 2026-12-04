/* Words the detail panel shows beyond the old page's (texts.ts): what it left in English in both languages — the
   technical details' labels, the "AI" of the earlier messages, the states of runs and approvals the server sends as
   English words (the approvals' usual ones are texts.approvalStatus; an unknown state is still shown as the server
   wrote it) — and the singular it lacked ("1 searches"). Uzbek has no singular after a number: its form repeats the
   plural's text. */
import type { Lang } from "../../../lib/i18n";

const en = {
  idMessage: "message",
  idConversation: "conversation",
  idRuns: "runs",
  idSteps: "steps",
  ai: "AI",
  srcWebCalls1: "1 search",
  states: {
    running: "running",
    done: "done",
    refused: "refused",
    stopped: "stopped",
    failed: "failed",
    interrupted: "interrupted",
  } as Record<string, string>,
};

const uz: typeof en = {
  idMessage: "xabar",
  idConversation: "suhbat",
  idRuns: "ishlar",
  idSteps: "qadamlar",
  ai: "AI",
  srcWebCalls1: "1 ta qidiruv",
  states: {
    running: "bajarilmoqda",
    done: "bajarildi",
    refused: "rad etildi",
    stopped: "to‘xtatildi",
    failed: "xato",
    interrupted: "uzildi",
  },
};

export const moreTexts: Record<Lang, typeof en> = { en, uz };
