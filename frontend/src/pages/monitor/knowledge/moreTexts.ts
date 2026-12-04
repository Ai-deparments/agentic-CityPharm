/* Words the Knowledge view needs beyond the old page's (texts.ts): the singular the old page lacked ("1 passages");
   the refusal of a file too large, said before it is sent (the server's own sentence, web.too_big: sent, such a file
   often ended as the browser's "Failed to fetch"); and each delete button's name for a screen reader, which was only
   "Delete" on every row. Uzbek has no singular after a number. */
import type { Lang } from "../../../lib/i18n";

const en = {
  knPassages1: "1 passage",
  knTooBig: "The file is too large (over {mb} MB).",
  knDeleteFile: "Delete {name}",
};

const uz: typeof en = {
  knPassages1: "1 parcha",
  knTooBig: "Fayl juda katta ({mb} MB dan ortiq).",
  knDeleteFile: "{name} faylini o‘chirish",
};

export const moreTexts: Record<Lang, typeof en> = { en, uz };
