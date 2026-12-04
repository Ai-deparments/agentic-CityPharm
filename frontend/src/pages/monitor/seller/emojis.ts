/* The emoji a shop's staff use answering customers, by group, each with the words that find it (Uzbek and English):
   built in, so the page needs nothing from the internet (no CDN; CSP 'self'). */

export interface EmojiGroup {
  id: string;
  icon: string;
  items: readonly (readonly [string, string])[];   // [emoji, words that find it]
}

export const EMOJI_GROUPS: readonly EmojiGroup[] = [
  { id: "faces", icon: "😊", items: [
    ["😀", "kulish tabassum smile grin"], ["😃", "kulish xursand happy smile"], ["😄", "kulish xursand laugh happy"],
    ["😁", "tishli kulish grin"], ["😊", "tabassum mamnun smile blush"], ["🙂", "tabassum smile"],
    ["😉", "ko'z qisish wink"], ["😍", "sevgi yoqdi love heart eyes"], ["🥰", "sevgi mehr love"],
    ["😘", "o'pich kiss"], ["😎", "zo'r cool"], ["🤩", "hayrat ajoyib wow star"], ["🥳", "bayram party celebrate"],
    ["😇", "farishta angel"], ["🤗", "quchoq hug"], ["🤔", "o'ylash think"], ["😌", "xotirjam relieved"],
    ["😅", "terlash xijolat sweat"], ["😂", "kulgi yig'lab laugh tears"], ["🤣", "qotib kulish rofl"],
    ["😢", "xafa yig'i sad cry"], ["😭", "yig'lash cry"], ["😔", "g'amgin pensive sad"], ["😟", "xavotir worried"],
    ["😮", "hayron surprised"], ["😲", "hayrat astonished"], ["😴", "uyqu sleep"], ["🙄", "zerikish eye roll"],
    ["😬", "noqulay awkward"], ["😐", "befarq neutral"]] },
  { id: "hands", icon: "👍", items: [
    ["👍", "yaxshi ha like ok yes"], ["👎", "yomon yo'q dislike no"], ["👌", "zo'r ok perfect"], ["👏", "qarsak bravo clap"],
    ["🙏", "rahmat iltimos thanks please"], ["🤝", "kelishuv qo'l handshake deal"], ["👋", "salom xayr hello bye wave"],
    ["✌️", "g'alaba peace victory"], ["🤞", "omad luck"], ["💪", "kuch kuchli strong"], ["👉", "o'ngga mana right"],
    ["👈", "chapga left"], ["👆", "tepada up"], ["👇", "pastda down"], ["✋", "to'xta stop hand"], ["🫶", "yurak qo'l love hands"],
    ["☝️", "bitta diqqat one attention"], ["🤙", "qo'ng'iroq call me"]] },
  { id: "signs", icon: "✅", items: [
    ["❤️", "yurak sevgi qizil heart love red"], ["🧡", "yurak to'q sariq heart orange"], ["💛", "yurak sariq heart yellow"],
    ["💚", "yurak yashil heart green"], ["💙", "yurak ko'k heart blue"], ["💜", "yurak binafsha heart purple"],
    ["🤍", "yurak oq heart white"], ["🖤", "yurak qora heart black"], ["💖", "yurak yaltiroq sparkling heart"],
    ["💯", "yuz foiz aniq hundred"], ["✅", "tayyor bajarildi ha done check yes"], ["✔️", "belgi check"],
    ["❌", "yo'q bekor no cancel"], ["❗", "muhim important"], ["❓", "savol question"], ["⚠️", "diqqat ogohlantirish warning"],
    ["⭐", "yulduz star"], ["🌟", "yulduz yaltiroq star glow"], ["✨", "yaltiroq yangi sparkles new"], ["🔥", "olov chegirma xit fire hot sale"],
    ["🎉", "tabrik bayram congrats party"], ["🎊", "bayram confetti"], ["🎁", "sovg'a gift present"], ["🆕", "yangi new"],
    ["🆓", "bepul free"], ["🔝", "top eng zo'r top"], ["➡️", "o'ngga strelka arrow right"], ["⬅️", "chapga strelka arrow left"],
    ["⬇️", "pastga strelka arrow down"], ["⬆️", "tepaga strelka arrow up"], ["📌", "eslatma pin"], ["📍", "manzil joy location pin"]] },
  { id: "shop", icon: "🛍️", items: [
    ["🛍️", "xarid paket shopping bags"], ["🛒", "savat xarid cart"], ["💳", "karta to'lov card payment"],
    ["💵", "pul naqd dollar cash money"], ["💰", "pul narx money price"], ["🏷️", "narx chegirma tag price sale"],
    ["🧾", "chek hisob receipt"], ["📦", "buyurtma quti posilka order package box"], ["🚚", "yetkazish dostavka delivery truck"],
    ["🏪", "do'kon store shop"], ["🏬", "savdo markazi mall"], ["⏰", "vaqt soat time alarm"], ["📅", "sana kun date calendar"],
    ["🕒", "soat vaqt clock"], ["📞", "telefon qo'ng'iroq phone call"], ["📱", "telefon raqam mobile"], ["💬", "xabar yozish chat message"],
    ["📩", "xat xabar message mail"], ["✉️", "xat konvert letter"], ["📸", "rasm foto photo camera"], ["🎀", "lenta sovg'a bow ribbon"],
    ["🛎️", "xizmat service bell"], ["🔖", "belgi bookmark"], ["💸", "chegirma pul uchdi discount money"]] },
  { id: "beauty", icon: "💆‍♀️", items: [
    ["💇‍♀️", "soch turmak haircut hair"], ["💆‍♀️", "massaj parvarish massage care"], ["💅", "tirnoq manikyur nails"],
    ["💄", "lab bo'yog'i lipstick makeup"], ["🧴", "krem shampun losyon lotion bottle shampoo"], ["🧼", "sovun soap"],
    ["🪮", "taroq comb hair"], ["✂️", "qaychi scissors"], ["🌸", "gul sakura flower blossom"], ["🌺", "gul flower hibiscus"],
    ["🌷", "lola gul tulip flower"], ["🌹", "atirgul gul rose flower"], ["🌿", "tabiiy o't natural herb"], ["🍃", "barg tabiiy leaf natural"],
    ["💧", "suv tomchi namlik water drop moisture"], ["🫧", "ko'pik bubbles foam"], ["🧖‍♀️", "spa parvarish sauna spa"],
    ["👩", "ayol woman"], ["👱‍♀️", "sariq soch ayol blonde woman"], ["💁‍♀️", "maslahat yordam info desk help"],
    ["🙋‍♀️", "savol qo'l raising hand"], ["👑", "toj qirolicha crown queen"], ["💎", "olmos premium diamond gem"],
    ["🌈", "kamalak rainbow"], ["☀️", "quyosh kun sun day"], ["🌙", "oy kecha moon night"]] },
];

/** Every emoji whose words hold all the typed words (each as the start of a word): "yurak", "del", "to'l". */
export function findEmoji(query: string): string[] {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return [];
  const out: string[] = [];
  for (const group of EMOJI_GROUPS) {
    for (const [emoji, names] of group.items) {
      const own = names.toLowerCase().split(/\s+/);
      if (words.every((w) => own.some((n) => n.startsWith(w))) && !out.includes(emoji)) out.push(emoji);
    }
  }
  return out;
}

/** The first words of an emoji, as a button's label for screen readers. */
export function emojiName(emoji: string): string {
  for (const group of EMOJI_GROUPS) {
    const found = group.items.find(([e]) => e === emoji);
    if (found) return found[1].split(" ").slice(0, 2).join(" ");
  }
  return emoji;
}
