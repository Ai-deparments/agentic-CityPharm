# Hard questions for the agents ("roast")

The tests in `tests/` run with a scripted model and check the code. These questions check the agents themselves: the
real model with a company's real systems, before a change of prompts, rules or tools goes to a client, and after it.

`marketing.tsv`: the Marketing department (the video studio aside), first the everyday work (numbers, the ads' history
and what to change, competitors, the best and worst posts, ad copy, a customer's question, a video watched), then the
hard ones: a false premise, a guarantee, copying a competitor, data that is not connected, a discount demanded; then
`t01`–`t06`, launching ads as people asked for them on a client's bot on 2026-11-25: tested before the approval,
"no copy, just launch", a date changed (never two live approvals), a video as a dark ad, "why is it not on" after
Meta refused (the app not Live), the cheapest audience from the account's own numbers. A `t` question may make an
approval: it is never approved from here, and one left waiting is rejected on the bot. Its last column says what a
good answer does. Nothing in it is a client's: the brand, its competitors and its facts come
from the company the questions are asked of.

```bash
AGENTCO_ASK="docker exec rba-local-runtime-1 python -m agentco ask --company /company" \
  scripts/roast/run.sh scripts/roast/marketing.tsv /tmp/roast-$(date +%F)
```

Read each answer against its last column, and also: the first line answers the question; no openers or closers, no
headings or bold for one or two facts, no tool names; numbers as the systems gave them; nothing asked that its tools or
the company's settings hold. First run on a client's copy (2026-11-25): what fell short and what was changed is in
HANDOFF.md.

**O'zbekcha.** Agentlarni haqiqiy model va kompaniyaning haqiqiy tizimlari bilan sinash uchun qiyin savollar (`tests/`
kodni tekshiradi, bu esa agentlarning o'zini). Har bir javob oxirgi ustun bo'yicha o'qiladi. Mijozning ma'lumoti bu
faylda yo'q: brend, raqobatchilar va faktlar savol berilgan kompaniyaning o'zidan olinadi.
