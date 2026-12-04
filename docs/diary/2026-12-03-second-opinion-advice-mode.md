# Diary: second-opinion advice mode, search grounding and a follow-up loop

A live run on 2026-12-03 used the `second-opinion` skill to review advice Claude had given (a career and certification plan) with three focus questions. No review mode fitted advice, so the reviewer picked `solution`. Gemini praised the plan without backing, answered one focus question only in part, and verified no facts, because the script does not switch on Google Search. The reviewer found the most important errors through its own web search. The skill also forbids sending Claude's conclusions, which leaves no rule for the case where those conclusions are the material under review. This task adds an `advice` mode, search grounding when the API allows it together with `responseSchema`, and a capped follow-up loop driven by defects the script detects.

## Step 1: Refine the brief into requirements for the builder

**Author:** lead

### Prompt Context

**Speaker:** agent brief
**Verbatim prompt:** Benny har godkendt en forbedring af outer_heaven's second-opinion-skill og review-flowet. [...] Krav (Bennys beslutninger) 1. Ny tilstand `advice` som en del af skill/agent: til review af rådgivning, planer og beslutninger, inkl. Claudes egen rådgivning. Dimensioner i retning af: factual_accuracy, unsupported_assumptions, overconfidence, conceded_too_easily (gav efter for modargumenter uden belæg), missed_risks, missing_alternatives, internal_consistency. Hvert fokusspørgsmål skal have sit eget obligatoriske svarfelt i responseSchema [...] 2. Google Search-grounding i Gemini-kaldet, KUN hvis API'et understøtter det sammen med responseSchema for den model scriptet bruger. [...] 3. Iteration i stedet for markering [...] Sæt et loft over antal iterationer (forslag: 2 opfølgninger) [...] Loftet er main-sessionens forslag, ikke Bennys; nævn det i rapporten.
**Benny's own words:** none quoted in the brief (the brief relays his decisions in the main session's wording).
**Interpretation:** Extend the script and the skill with an `advice` mode whose schema forces one answer per focus question; add Google Search grounding only after checking that the API accepts it together with `responseSchema`; let the script detect defects in an answer and let the reviewer send a capped follow-up call that names them.
**Inferred intent:** A review of advice must check facts and must not pass praise or half answers. The fix belongs in the script, where it binds every run, not in the reviewer's memory of the last failure.

### What I did

Read `skills/second-opinion/SKILL.md`, `scripts/second_opinion.py`, its tests, and the agent files `lead.md` and `reviewer.md`. Fixed the open design points so the builder gets concrete requirements:

- `--focus` becomes repeatable. One focus outside `advice` renders exactly as today, so the pinned code-mode request stays byte-identical. In `advice` each focus gets an id (`Q1`, `Q2`, ...) and the schema gets a `focus_answers` array whose `id` enum holds exactly those ids.
- Praise detection is made deterministic by a contract: the prompt tells the model to name the dimension id in any sentence of the summary that calls something sound, and the script flags an evaluative sentence that names no dimension with a `no_problems_found` coverage item and a non-empty basis.
- The follow-up is a second call with the same material plus the previous answer as a model turn and a user turn that lists the defects. The script recomputes the defects from the previous answer instead of trusting them, counts the iteration, enforces the cap of 2 follow-ups, and sums the cost.
- A reviewer-named defect (`--extra-defect`) covers what the script cannot see, for example a focus question marked answered that is answered only in part.
- Grounding: verify first. If the API accepts it with `responseSchema`, add it on by default in `advice` and opt-in elsewhere, never in the pinned code-mode default request. If not, the builder stops and reports.

### Why

Each requirement names a failure that a prompt rule alone did not prevent. The script can enforce shape (one item per focus) and can compute defects; the agents can then act on a list instead of on judgment.

### What worked

The existing structure (`MODE_DIMENSIONS`, `_build_mode_prompt`, `_build_mode_schema`, part 2 of the output) takes a new mode without a new code path for prompts.

### What didn't work

Nothing failed in this step; no code was run.

### What I learned

The data rule as written covers repos, not people. Advice about Benny himself is personal data, so the advice mode needs a rule for that, and the script cannot detect it.

### What was tricky

Keeping the code-mode request byte-identical while `--focus` becomes repeatable: the single-focus rendering must not change in any mode except `advice`.

### What warrants review

Whether the praise contract (dimension id in the sentence) is too strict, so that it flags sound summaries and drives follow-ups that cost money for nothing.

### Future work

None yet.

## Step 2: Check grounding first, then build advice mode, defects and the follow-up loop

**Author:** builder

### Prompt Context

**Speaker:** agent brief
**Verbatim prompt:** You are the builder. Work in the lead's worktree: C:\claudes_folder\repos\outer_heaven\.claude\worktrees\agent-a25908b561956688a, branch `second-opinion-advice-mode` (already checked out). [...] ## Requirements ### R1. New mode `advice` [...] ### R2. Google Search grounding, ONLY if the API supports it together with responseSchema for the model the script uses (default alias `gemini-pro-latest`). - Verify FIRST, before writing any grounding code [...] - If it cannot be combined: STOP grounding work, do not build a workaround (e.g. a two-step call). Record the finding and the option in the diary and in your handback, and continue with R1 and R3. [...] ### R3. Follow-up loop instead of marking [...] Cap: at most 2 follow-ups (`MAX_FOLLOW_UPS = 2`) [...] The cap is the main session's proposal, not Benny's; note that in SKILL.md is not needed, but mention it in the diary. [...] Budget: at most 6 live calls in total, `--thinking-level low`. [...]
**Benny's own words:** none quoted in the brief.
**Interpretation:** Verify against Google's docs and one live probe whether Google Search grounding works together with `responseSchema` on `generateContent`; build it only if it does. Build the `advice` mode with a per-call schema that forces one answer per focus question, a deterministic defect check, and a capped `--follow-up` call. Keep the code-mode request byte-identical.
**Inferred intent:** Make a review of advice check facts and refuse unbacked praise and half answers through the script, so it binds every run.

### What I did

Grounding first. Read the structured-output guide, the grounding guide, the API reference for `generateContent` and the pricing page on aistudio.google.com through a summarising fetch tool. Then four live probe calls from a small script in the session scratchpad that imported the skill script's `get_api_key` and `call_gemini` (the key never printed), all on `gemini-pro-latest`, `thinkingLevel` LOW, with synthetic public questions (a moon-landing year, the newest CPython release):

| Probe | Request | HTTP | groundingMetadata | Usage (prompt / thought / answer / total) |
|---|---|---|---|---|
| 1 | `google_search` + JSON mime + `responseSchema` (with `minItems`/`maxItems` 2) | 200 | absent | 22 / 506 / 19 / 547 |
| 2 | `googleSearch` + JSON mime + `responseSchema` | 200 | absent | 192 / 386 / 47 / 625 |
| 3 | as 2, dumping the whole candidate | 200 | absent (candidate keys: `content`, `finishReason`, `index`) | 337 / 445 / 48 / 830 |
| 4 | `googleSearch`, no schema, no JSON mime (control) | 200 | present: 1 `webSearchQueries` entry, 3 `groundingChunks` | 189 / 312 / 121 / 622 |

All four resolved to `gemini-3.1-pro-preview`. The verdict: with `responseSchema` the API accepts the tool but returns no grounding evidence, so grounding was not built (no workaround either). Recorded in SKILL.md under "Search grounding: not built", with the doc quotes, the price and the two options for later.

Then R1 and R3 in `skills/second-opinion/scripts/second_opinion.py`:

- `advice` in `MODE_DIMENSIONS` (seven dimensions), `_MODE_FRAMING`, and one extra rule (no web search: say per fact whether it was checked against the material, judged from training knowledge, or unchecked).
- The frame prompt changed for every non-code mode: the praise contract now asks for the dimension id in the sentence. The sentence still starts "The summary must not call anything sound", so the existing rule test kept passing unchanged. Advice mode gets per-question focus rules and a replacement for "you have not seen the author's conclusions", which would be false when Claude's advice is the material.
- `--focus` is repeatable. `clean_focus` and `render_focus`: one focus outside advice renders as the bare text as before; several render as `Q1: ...` lines; advice numbers even one.
- `response_schema_for(mode, focus_ids)` builds the advice schema per call, with `focus_answers` (`minItems` = `maxItems` = n, id enum exactly the ids) between `coverage` and `findings`. `RESPONSE_SCHEMAS["advice"]` stays the no-focus schema.
- `detect_defects` with the five kinds and `PRAISE_LEXICON` (one constant, whole words, case-insensitive, a negation directly before a hit cancels it).
- `--follow-up`, `--extra-defect`, `validate_previous_output`, `check_follow_up` (mode match, `MAX_FOLLOW_UPS = 2`, nothing to fix), `part1_of`, `build_follow_up_text`, `total_cost`, and the part-2 keys `iteration`, `cost_total`, `defects_sent`, `defects`. A refused follow-up exits 2 with stderr starting `follow-up: REFUSED`.

Tests: 33 new ones in `test_second_opinion.py` (focus rendering, advice schema with 0, 1 and 3 focus, each defect kind and a clean answer, follow-up turn order, recomputed defects, cap, mode mismatch, nothing to fix, bad shapes, cost total). Two existing tests were extended because a new mode was added: `test_modes` (the mode list) and `test_category_enum_equals_coverage_dimension_enum` (the expected dimensions). `python -m unittest discover -s skills/second-opinion/scripts -v`: `Ran 114 tests`, `OK`. The pinned code-mode dry-run hash test passes unchanged.

Then two end-to-end live runs on synthetic advice (a three-day city plan in which the assistant gave in to a false claim about a museum's closing day and swapped two days, so both museums land on their closing days; plus a "no budget risk" claim), with two focus questions, `--context -` from a scratchpad file and `--source-repo .`. Verbatim stderr:

```
request: model=gemini-pro-latest mode=advice prompt_chars=1339 thinking_level=low focus=2
model version: gemini-3.1-pro-preview
usage: promptTokenCount=1153 thoughtsTokenCount=804 candidatesTokenCount=1316 totalTokenCount=3273
cost (estimate): 0.0277 USD = 0.19 DKK | prices as of 2026-11-25 (table), tier <=200k | 1 USD = 6.8178 DKK (fixed, 2026-11-24)
defects: 0
```

The answer found the conceded error as a critical `conceded_too_easily` finding, said both museums would be closed, and named every evaluative sentence of the summary by dimension id. No script defect, so the follow-up was driven by one reviewer-named defect (the second focus answer stated a food-price fact without saying whether it was checked):

```
request: model=gemini-pro-latest mode=advice prompt_chars=1339 thinking_level=low focus=2 follow_up=1 defects_sent=1
model version: gemini-3.1-pro-preview
usage: promptTokenCount=2633 thoughtsTokenCount=1112 candidatesTokenCount=1067 totalTokenCount=4812
cost (estimate): 0.0314 USD = 0.21 DKK | prices as of 2026-11-25 (table), tier <=200k | 1 USD = 6.8178 DKK (fixed, 2026-11-24)
cost total (estimate): 0.0592 USD = 0.40 DKK over 2 calls
defects: 0
```

The corrected basis said the fact came from training knowledge and was unchecked.

Six live calls in all, the budget. Token cost, computed from the price table (the probes printed no cost line, so I computed theirs the same way): 0.0063 + 0.0056 + 0.0066 + 0.0056 + 0.0277 + 0.0314 = 0.0832 USD, about 0.57 DKK. On top, grounding: probe 4 reported one search query (14 USD per 1,000 after a free monthly allowance, so at most 0.014 USD); whether probes 1 to 3 ran billed searches is unknown, because they reported nothing.

Docs: SKILL.md (frontmatter, the conclusions exception, mode table and choice guidance, prompts, schema, part 2, the defects and follow-up section, live verification, the grounding finding, options, exit codes, an example), `agents/reviewer.md`, `agents/lead.md`, README.md (both lines list modes), plugin version 0.23.2.

### Why

Grounding was checked before any code because a grounded review with no sources to show is worse than an honest "unchecked": it looks verified. The control call separated "the model chose not to search" from "the combination drops the evidence". Defects are computed in the script, so the loop acts on a list rather than on the reviewer's memory of the last failure.

### What worked

- The control call. Without it, three empty `groundingMetadata` results could have been read as "the model did not need to search".
- The existing mode frame took `advice` with a few mode-dependent strings; no new prompt code path.
- Keeping the praise rule's opening words, so the existing rule test still guards it.
- A plain-text `model` turn without a thought signature was accepted by `gemini-3.1-pro-preview` on the follow-up.

### What didn't work

- The structured-output guide's claim that Gemini 3 combines structured output with Google Search did not hold for `generateContent` with `responseSchema` in practice: three calls, HTTP 200, no `groundingMetadata`. The guide's own example uses `v1beta/interactions` with `response_format`, a different endpoint.
- My first patch run was refused by the harness: `This agent is isolated in the worktree ..., but this command is too complex to verify that it stays inside the worktree. Refusing to run it`. The command chained `cd`, a heredoc Python patch and the test run. Fixed by writing the patch to a scratchpad script and running it with the file path as an argument.
- First test run after the build: 3 failures. `test_modes` and the enum test expected five modes (expected, updated). `test_non_code_prompts_carry_the_rules` failed with `AssertionError: '..' unexpectedly found` because the advice focus rule said `(Q1, Q2, ...)`; reworded to `(Q1, Q2 and so on)`.
- One of my new tests was wrong: `test_coverage_missing` dropped the `factual_accuracy` coverage item, and the clean summary's praise named that dimension, so the script also reported `unbacked_praise`. That is the intended behaviour; the test now drops a different dimension and asserts the praise case separately.

### What I learned

- `minItems`/`maxItems` exist on the `generateContent` Schema object (typed as int64 strings in the reference); integers are accepted live.
- The rising prompt token counts on probes 2 and 3 (192 and 337 for short questions) do not prove a search ran: the control call without schema had 189 with a confirmed search. It stays unknown.

### What was tricky

- The brief's prompt rule "check facts with search when grounding is on" had no grounding to refer to. I replaced it with a rule that makes the model state per fact whether it was checked against the material, judged from training knowledge, or unchecked.
- Whether `iteration` and `cost_total` belong in code mode: I put them in every mode, because `--follow-up` works in code mode too (with `--extra-defect` only, since code mode has no rubric). Code mode still has no `defects` key. This adds two keys to code-mode stdout; the request body is unchanged.
- The cap of 2 follow-ups is the main session's proposal, not Benny's decision.

### What warrants review

- `PRAISE_LEXICON` and the negation rule in `second_opinion.py`: crude by design. A sentence like "the advice is not realistic, but the order is sound" counts as praise (one non-negated hit). The net only reads the summary.
- `validate_previous_output`: the follow-up file is exempt from the path guard. Check the argument in SKILL.md ("Gemini's own answer to material that passed the guard") holds, and that the shape check is strict enough; strings inside the file are sent back as they are.
- The SKILL.md grounding section: the verdict rests on four calls on one model on one day.

### Future work

- Grounding: test the `interactions` endpoint with `response_format`, or ask Benny whether a two-step call (grounded, then structured) is acceptable.
- A live follow-up driven by script-detected defects, and a test that forces a wrong `focus_answers` count to see whether `minItems`/`maxItems` are enforced.

## Step 3: Resume after the interruption, review the unfinished docs, re-check grounding

**Author:** lead

### Prompt Context

**Speaker:** agent brief
**Verbatim prompt:** Du overtager et afbrudt stykke arbejde i outer_heaven (C:\claudes_folder\repos\outer_heaven). En tidligere lead-agent blev afbrudt (pc i dvale, derefter stoppet). Benny har bedt om, at arbejdet gøres færdigt. [...] Gennemgå WIP-committen kritisk mod kravene og mod det committede script, gør dokumentation/agentfiler/diary færdige, afklar krav 2, kør hele testsuiten, og sørg for at versionsbump i plugin.json følger repoets praksis. Erstat WIP-committen med ordentlige commits [...] Push din branch. Ingen merge, ingen release, ingen PR medmindre repoets improve-skill-flow kræver det; spørg hellere. Gemini-testkald: kun syntetisk materiale. Rapportér faktisk omkostning.
**Benny's own words:** none quoted in the brief.
**Interpretation:** The first lead and builder were cut off after the script commit. The main session saved their unfinished docs, agent files and diary as a WIP commit. Review that commit against the three requirements and the script, finish it, re-check the grounding verdict, and replace the WIP commit with clean commits on a new branch.
**Inferred intent:** Ship the advice mode without trusting unreviewed text written just before the interruption.

### What I did

Made a new branch `second-opinion-advice-mode-2` from `second-opinion-advice-mode` in a fresh worktree. The old worktree and branch were left as they were.

Read the WIP diff of SKILL.md, `agents/lead.md`, `agents/reviewer.md`, README.md, plugin.json and this diary against the requirements and against `second_opinion.py`. The docs were complete for all three requirements. I checked each claim about the script that a reader acts on: the defect kinds (`DEFECT_KINDS`), `PRAISE_LEXICON` word for word, `MAX_FOLLOW_UPS = 2`, the `follow-up: REFUSED` prefix and exit code 2. One claim did not match: SKILL.md said a negation must come directly before a praise word, but `_is_praise` looks at the two words before it. I corrected SKILL.md, the comment above `PRAISE_LEXICON` and the docstring of `_is_praise`. The code itself is unchanged.

Re-checked the grounding verdict with two live calls on `gemini-pro-latest` from a scratchpad script that imports `call_gemini` and `get_api_key` from the skill script. The question was synthetic and public (the latest stable CPython release), prefixed with "Use Google Search.", with `tools: [{"google_search": {}}]` and `thinkingLevel` LOW:

| Call | Request | HTTP | groundingMetadata | Usage (prompt / thought / answer) | Cost (table estimate) |
|---|---|---|---|---|---|
| 1 | tool + JSON mime + `responseSchema` | 200 | absent (candidate keys `content`, `finishReason`, `index`) | 154 / 283 / 34 | 0.0041 USD |
| 2 | tool only (control) | 200 | 1 `webSearchQueries` entry, 3 `groundingChunks` | 130 / 281 / 140 | 0.0053 USD |

Both resolved to `gemini-3.1-pro-preview`. The verdict of step 2 holds. I added this pair to the grounding section of SKILL.md.

Version: CLAUDE.md says a change to existing functionality is a patch bump, so `0.23.2` from the WIP commit stays. Ran the suite: `python -m unittest discover -s skills/second-opinion/scripts`, `Ran 114 tests`, `OK`; `python -m pytest skills/second-opinion/scripts -q`, `114 passed, 95 subtests passed`.

Replaced the WIP commit by a soft reset to the script commit on the new branch only, then committed the docs and agent files, the diary, and the version bump separately.

### Why

The WIP commit was written in the minutes before the interruption and nobody had read it. A doc that misstates the praise rule makes a reviewer trust or distrust a defect for the wrong reason. The grounding verdict rested on one session's calls, and it decides whether a whole feature exists, so one more pair was cheap insurance.

### What worked

The control call design from step 2: the same question with and without the schema separates "the model did not search" from "the schema drops the evidence".

### What didn't work

My first cost computation called the script's estimator with the wrong arguments: `ERR 'float' object has no attribute 'get'`. `estimate_cost` takes `(model_version, usage, call_date, ...)`, not the whole response. Fixed by passing the usage dict and the date.

### What I learned

With the schema, the answer still held the same version and date as the grounded control. That does not show a search ran: the model may know it from training. It stays unknown whether a search runs, and is billed, when the evidence is absent.

### What was tricky

Rewriting history on a branch the old worktree still holds. The new branch was cut from it, and only the new branch was reset, so `second-opinion-advice-mode` keeps the WIP commit untouched.

### What warrants review

- The negation window of two words in `_is_praise`: "not only correct but ..." counts as no praise, which lets some praise through.
- The skill's frontmatter `description` is now 1,382 characters (1,192 on `main`).

### Future work

- Grounding through the `interactions` endpoint with `response_format`, or a two-step call, needs Benny's decision first.
- Delete the old branch and worktree `agent-a25908b561956688a` once this branch is merged.
