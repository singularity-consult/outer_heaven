# Diary: Flux Kofax documents, daily job and unpacking to enriched (O90-70389, O90-70390)

Customer project: the Data Estate platform. The Kofax documents from the Flux source were already loaded to one raw table (see the diary entry of 2026-12-11). This entry covers the work of 2026-12-15 to 2026-12-18: the first real loads in dev, a daily job with data quality warnings, and the unpacking of the JSON into enriched tables. Both pieces were built by a builder agent, run in dev and put up as pull requests. The daily job is merged; the unpacking waits for review. Nothing has reached test or prod.

## Step 1: First loads, daily job and warnings (2026-12-15 to 2026-12-16)

**Author:** main

### Prompt Context

**Speaker:** Benny
**Verbatim prompt:** "lad os prøve kørsel med nye pakker, sætte end skedulering og bygge advarslerne"
**Interpretation:** run raw again on packs that arrived after the first load, give the chain a schedule, and add data quality rules that warn about the documents.
**Inferred intent:** make the source run by itself every day, and be told when the documents change shape, without the job turning red on content.

### What I did

After Benny ran the metadata seed by hand in dev, the generic raw job ran twice: a first load of the whole history and a second run that loaded nothing, which showed it is idempotent. A third run picked up the new packs, and every file booked as moved in the landing ledger had exactly one row in raw.

A builder agent then added a master job that chains landing, raw and data quality with `run_job_task`, so the landing and raw jobs keep one definition. It has a cron per environment, one hour apart, set active. The data quality runs from a spec file with five rules, all set to warn: unknown fields or wrong types in the JSON, invalid dates, files landing skipped, rescued data in raw, and ledger against raw. Two new rule types were needed and were unit tested.

The branch was deployed to dev through the GitHub release workflow and the combined job was run once. It succeeded, and all five rules passed.

### Why

The data quality task depends on the others with `ALL_SUCCESS`, not `ALL_DONE`. With `ALL_DONE`, a failed landing or raw would end the job as "succeeded with failures", which sends no failure mail. The content rules look several days back, so a failed day is covered by the next one.

### What worked

Pinning the comparison to the landing ledger, not to file listings, gave an exact reconciliation in every run.

### What didn't work

The metadata database in dev could not be reached from this machine: its firewall allows only the customer network. Benny ran the seed from a customer machine and pasted the output.

A user login could not see the deployed bundle folder in dev, so trial runs used uploaded copies of the notebooks, run as the job's service principal.

`gh pr edit` failed for want of the `read:project` scope. The PR text was updated with `gh api -X PATCH repos/<owner>/<repo>/pulls/<n> -F body=@file` instead.

### What I learned

The file name of a Kofax document is the voucher's `id` in Flux, not the column called `voucherid`. The second column has a similar name and matches nothing. This was found by profiling, not from documentation.

### What was tricky

Git Bash rewrites `/Workspace/...` paths into Windows paths. `MSYS_NO_PATHCONV=1` is needed for every Databricks CLI call that takes a workspace path.

### What warrants review

That the cron times are right per environment, and that the rules are warnings, not errors, by design.

### Future work

The automatic start has not been seen to run. See step 3.

## Step 2: Unpack the JSON to enriched (2026-12-16 to 2026-12-17)

**Author:** main

### Prompt Context

**Speaker:** Benny
**Verbatim prompt:** "ja ryd op. Gå derefter igang med enriched og udpakningen af json"
**Benny's own words in later turns:** "byg dens egen tabel allerede nu" (about the document text); "for nu ja, så er det den governance der er" (about who may read it); "prøv de ting du mangler at prøve på et clustr før vi laver pr".
**Interpretation:** turn the JSON in raw into typed tables in enriched, keyed so they join to the Flux vouchers.
**Inferred intent:** make the document content usable for analysis next to the accounting data.

### What I did

A builder agent wrote a pure Python module that builds the SQL, a thin notebook that runs it, and unit tests. It makes three tables: one row per document with the header fields, one row per invoice line, and one row per document with its whole OCR text. Every field is read as text first and then converted, so one value of an unexpected type cannot blank its neighbours. A value that does not convert becomes NULL; raw keeps the original.

The document text first stayed out. When asked what it would cost to include it, I measured it: it was the larger part of the raw volume and it is free text full of personal data. Benny chose to give it its own table.

The run writes the line and text tables first and the document table last. A row in the document table therefore means the document is finished. Each run removes detail rows without a document and loads documents not yet in the document table. One raw version is pinned for the whole run. A `full_rebuild` parameter reloads everything.

Two new warnings reconcile the tables with raw without parsing the JSON again: every raw document has a document row, and each document has as many line rows as it had lines in raw, and one text row.

Before running anything, I checked who could read the new tables. A group of analysts had SELECT on the whole enriched catalog. That grant covers future tables, so a separate table does not restrict access by itself. The builder looked into column masks: on the job's dedicated cluster runtime, `DELETE`, `tableExists` and `ALTER TABLE` are not supported on masked tables, and the mirroring to the reporting platform does not support them either. Benny accepted the current access.

Then, in order: a first load of the whole history as a one-off run; the branch deployed to dev; the full daily job with new files; a recovery test where part of the document table was deleted to mimic a run that died before its last write; and a full rebuild. After the recovery and the rebuild, a hash per table over all business columns matched the hash taken before. The PR was then opened.

### Why

Writing the document table last turns a two-step write into something a rerun can repair, without a transaction across tables. Counting the lines when the document is loaded, and storing the count, keeps the daily reconciliation cheap.

### What worked

Running the generated SELECTs read-only over all of dev before any write found the edge cases early: invalid dates, lines with no field read, documents newer than the last Flux load.

Comparing hashes before and after the recovery and rebuild tests gave a yes or no answer, not a judgement from row counts.

### What didn't work

The first status check found the daily job gone from dev. A release branch deployed by a colleague did not contain it, and a bundle deploy removes jobs that are not in the bundle. The automatic start at 04:00 has therefore never run. It happened twice, on two following nights.

One cluster took about 20 minutes to start, against 4 to 6 minutes for the others. The cluster events do not show why.

### What I learned

A grant on a catalog covers all its future tables, so a new table is never private by default. The check has to be made before the first run, not before the merge.

Release branches in this repo are not always cut from the newest main, so a merged PR is not the same as a PR that will be released.

### What was tricky

Deciding where the text goes. The obvious choice, leaving it in raw, kept it away from the analysts only because the raw catalog has no grant for them. That is a side effect of the grants, not a decision anyone made.

### What warrants review

- The order of writes in the notebook, and the cleanup statement that relies on it.
- The two reconciliation rules, which read keys only.
- The access to the three tables, before they reach test and prod.

### Future work

- Review and merge of the unpacking PR.
- A release from main, so raw, the daily job and the unpacking reach test and prod. The metadata release must come first in each environment.
- See the automatic 04:00 run once in dev, and a failure mail once.

## Step 3: Status after the PR (2026-12-18)

**Author:** main

### Prompt Context

**Speaker:** Benny
**Verbatim prompt:** "nej, jeg laver alligevel en ny release fra main snar ti et andet claude vindue"
**Interpretation:** the release-branch problem is handled elsewhere; do not investigate how the branches are built.
**Inferred intent:** keep this session on the Kofax work.

### What I did

Recorded the state in the project status file and pushed it. Told Benny that a release from main without the unpacking PR will remove the unpacking task from the job in dev, and that in test and prod nothing happens with the Kofax data until its metadata is released there.

### Why

The release is made in another session, which does not know the Kofax details.

### What worked

Nothing more to report: this step only recorded the state.

### What didn't work

Nothing failed in this step.

### What I learned

Nothing new beyond step 2.

### What was tricky

Nothing.

### What warrants review

That the next release contains the unpacking PR if it is merged first, or that the unpacking task is expected to vanish from dev until it is.

### Future work

See step 2.
