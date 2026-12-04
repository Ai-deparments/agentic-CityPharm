# 014 — Agents answer from their sources, checked in code

Status: accepted (2026-10-07).

## Context

The owner's rule: an agent answers from the data it was given, not from what a model happens to know. A lawyer that
cites an article it never read, or a finance agent that writes a revenue figure no system returned, can lead the company
to a wrong decision. Some agents should look further: marketing needs global trends from the internet. So the rule is
per agent, and it has to be engineered, not hoped for.

Until now this was mostly a prompt rule ("numbers only from tools; never invent data", PLATFORM_RULES). Code already
decided which tools an agent has (a lawyer has no web search), but nothing checked the answer itself, against our own
rule that limits are enforced in code. The old projects had pieces of this: `yuridik-yordamchi` checked every cited
article number against the articles it had retrieved, `retail-taminot` rejected invented numbers, `news-agent`
flagged them deterministically.

## Decision

1. **`answers_from`, per agent: `company`, `law` or `web`.**
   - `company`: the company's own systems (connector tools), its documents, its conversation history and memory, and
     colleagues it delegates to. No internet, no general knowledge.
   - `law`: the same, plus the country's official law (the `legal` capability).
   - `web`: the same, plus the internet (web search and fetch); every fact from the web ends with its source.

   By default it follows the agent's tools (web tools → `web`, law tools → `law`, else `company`), so installing it
   changes nothing. A company sets it per department or agent in company.yaml; the plan then removes the tools the
   setting does not allow (a warning says so), and `web` or `law` set explicitly gives the agent those tools. The
   agent's instructions say which it is.
2. **The answer is checked before it goes out**, for `company` and `law` agents, in the engine
   (`runtime/grounding.py`), on the final answer to a person or a schedule (delegated answers feed it):
   - every number in it must come from what the tools returned while answering (any agent in the delegation tree), the
     company's documents given to it, the question and conversation, or its own instructions — directly, rounded as
     shown ("12.5 mln" for 12 480 000), or as a sum, difference, share or change of such numbers, or a total, average or
     count of a returned list. Dates, times, list numbers, small counts and this year are not checked;
   - every law article it cites ("161-modda", "статья 161", "Article 161") must be one a law tool returned in this
     answer, or one quoted in the company's documents it was given.
3. **What happens when it fails.** The agent gets one correction round: it is told exactly which numbers or articles
   have no source, and may call tools again, show the calculation, or take them out. If the second answer still fails,
   it goes out with a short note naming what could not be checked, and the run gets an `answer_unverified` audit row,
   which the monitor's **Needs a look** lists. A corrected answer gets `answer_corrected`. Nothing is blocked: a person
   always gets an answer, and a doubtful one says so.

## Alternatives considered

- **Prompt rules only.** What we had: cheap, and usually followed, but not enforced and not visible when broken.
- **A second model as judge** ("is this answer grounded?"). It catches more paraphrase, but costs a model call on every
  answer, is itself not deterministic, and can hallucinate approval. A deterministic check is cheap, explainable, and
  can be tested; a judge can be added later for `web` agents.
- **Numbers only from code** (`finance-agent`: the model only classifies; `retail-shop`: the model only explains cards).
  Strongest, but it suits fixed reports, not open questions across many systems. The check gets most of the safety
  while keeping agents useful.
- **Blocking unverified answers.** Safer on paper, but a person who asked gets nothing and asks someone else without
  any check at all. Marking and flagging keeps the person informed and the owner aware.

## Consequences

- A failing answer costs one more model call; a passing one costs nothing extra (the check is local and fast).
- The check is conservative about what it accepts as derived (pairs of numbers, list totals); a correct but unusual
  calculation can be flagged. The correction round usually resolves it (the agent shows the calculation); tests hold
  real answers in Uzbek, Russian and English.
- `web` agents are not checked number by number (the engine does not see every page the model read); they keep the
  rule that every web fact carries its source.
- Law comes from official sources only (the user's choice, 2026-10-07): lex.uz has no API, so `lexuz` reads the codes a
  person saved from lex.uz and uploaded (Knowledge → Laws, `knowledge/law/`), and law changes from lex.uz's official
  RSS feed; its pages are never read. A legal agent is as current as the codes the company keeps saved.

## Revisit when

False flags show up in the monitor often for one kind of answer (widen the derivations or the exemptions); a client
wants `web` agents checked too (a judge model); answers need dates or names checked, not only numbers and articles.
