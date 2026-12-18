# outer_heaven

How Benny and singularity-drone build.

A Claude Code plugin that bundles the skills, hooks, and agents for a consistent way of working: a portable, versioned configuration that travels across machines.

## Install

```shell
/plugin marketplace add singularity-consult/outer_heaven
/plugin install outer_heaven@singularity-consult
```

## Structure

- `skills/`: all skills
- `agents/`: sub-agents
- `hooks/`: session-start context injection, and a prompt hook that offers a diary entry when the prompt contains "gem status"
- `docs/diary/`: implementation diaries
- `docs/insights/`: work-style insights

## Available skills

- **ai-engineering**: Applied judgment for building applications on foundation models (LLMs): when to reach for prompting vs RAG vs finetuning (start cheap, climb only on evidence), how to evaluate AI systems, defensive prompting, dataset and synthetic-data practice, inference cost/latency tradeoffs, and production architecture with user-feedback loops.
- **caf-analytics**: A design-and-review lens for Azure analytics/data solutions, anchored in the Cloud Adoption Framework and Azure landing zones. Covers the Databricks + ADLS + Unity Catalog track and the Fabric / OneLake track.
- **confluence-docs**: Reference for SEGES developer documentation in Confluence: index page plus purpose-grouped subpages, guide and decision-note templates (markdown and storage format), mandatory change log with a required "why", dev-only full-resolution screenshots, and the verified browser-session technique for pages and attachments.
- **curate**: Read a configured set of markdown knowledge roots and report overlap, contradictions, stale statements, promotion candidates, over-long index lines and pointers without a target in a dated report in the target. User-invoked; changes nothing until Benny approves the individual finding.
- **diary**: Implementation diary in the outer_heaven repo, capturing what changed, why, what worked, what failed, and what was tricky. Activates during non-trivial work and at session-end moments.
- **distill-book**: Distill a long book into a concise, structured set of learnings by fanning it out chapter by chapter to parallel subagents, then synthesizing the short overviews. Format-agnostic (PDF, EPUB, Markdown, HTML, plain text).
- **git**: Git conventions for Benny's repos: commit author identity per repo (never Co-Authored-By or Claude), context-dependent branch naming, English commit messages.
- **house-style**: Fixed rules for text that leaves the session (commits, PR text, docs, diaries, mails, customer proposals), whoever writes it: language per text type, no long dash or double hyphen, no emojis or AI phrasing, never "probable", no attribution lines, no customer or personal data in public repos.
- **improve-skill**: Review the current conversation for outer_heaven skills that underperformed (corrections, missed triggers, friction) and ship fixes back via a lightweight branch-and-push flow. User-invoked, or suggested at session end only when there is concrete signal.
- **merge-conflict-safety**: Resolve merge conflicts safely: `git log main..branch --stat` first, keep only the branch's real changes, take `main` for everything else.
- **pdf**: Extract text (and tables) from digital, text-based PDFs using pure-Python libraries (`pypdf`/`pdfplumber`), no OCR. Detects a scanned or image-only PDF up front and says so rather than returning empty output.
- **powershell-safety**: Hard rule: never modify an existing `.ps1` file without Benny's explicit approval first; also covers authoring paste-safe PowerShell snippets for Benny. Reading and running PowerShell is fine.
- **python**: Python conventions for Benny's work (Databricks/PySpark, pandas, pipeline libraries, FastAPI): PEP 8 style and idiom, type hints, structure, and the traps that bite most (mutable defaults, chained assignment, Spark laziness).
- **second-opinion**: Get an independent second opinion from Google Gemini in one of six review modes (code, architecture, solution, product, visual design with images, advice with one required answer per focus question): send requirements plus raw material (never Claude's conclusions), verify each finding, report disagreements with both sides. Stdlib-only script with a default-deny guard for customer repos, a separate yes for every image, deterministic defect detection with a capped follow-up call, and an estimated cost per call in USD and DKK.
- **simple-english**: Write or check technical text against ASD-STE100 Simplified Technical English: 20/25-word sentence limits, one word one meaning, simple tenses, active voice, condition before command. Third-party skill, MIT, from [AminBlg/SimpleEnglish](https://github.com/AminBlg/SimpleEnglish); vendored verbatim.
- **sql**: SQL conventions and dialect guidance for Databricks SQL, Snowflake SQL, and T-SQL (UPPERCASE keywords, CTEs, explicit columns), plus how to replace a deployed view safely. Dialect-specific syntax and gotchas in `references/`.
- **terraform**: Terraform/IaC conventions and safety for Benny's Azure repos: plan before apply, prod needs approval, never commit secrets or state, pin versions, `fmt`/`validate`.
- **work-style-insight**: Read the diary corpus in `docs/diary/` and distil patterns in how Benny works and decides, plus derived suggestions, into a dated file in `docs/insights/`. User-invoked; never edits skills itself.
- **writing-clearly-and-concisely**: Apply Strunk's *Elements of Style* to prose a human reads (docs, commit messages, errors, UI copy): omit needless words, active voice, concrete language.

## Available sub-agents

- **builder**: Takes requirements and ships the work in the lead's worktree, validating it before handing back. Validation-centered for Benny's stack (Databricks/PySpark, Python, SQL, Terraform/IaC, ADF, Power BI).
- **lead**: Refines an idea into concrete requirements, challenges assumptions, manages scope, and runs the builder team in an isolated worktree. Does not implement.
- **reviewer**: Gets a second opinion from Gemini via the `second-opinion` skill, in the review mode that fits the material (code, architecture, solution, product, design, advice), after builder self-review, on contested decisions, or as a pure review of existing material, and returns verified findings to the lead. Invoked by the lead only; does not edit code.
