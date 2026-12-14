# Diary: Flux Kofax documents to raw (O90-70550)

Customer project: the Data Estate platform. The Kofax documents from the Flux source already land in the data lake as packed JSON lines files, built in an earlier track that has no diary entry. This entry covers the next layer: getting the packs into one raw table through the platform's generic, metadata-driven raw notebook, without writing a new notebook. The work was built on 2026-12-11 and taken up again on 2026-12-14, when the open decisions were closed, an outside review was run and the branch was pushed. Nothing has run on a cluster or against a database yet.

## Step 1: Build the raw wiring as metadata plus a job (2026-12-11)

**Author:** main, reconstructed on 2026-12-14 from the project status file. The builder's own report from 2026-12-11 existed only in that session and was not written to a diary.

### Prompt Context

**Speaker:** unknown. The session of 2026-12-11 is not available to the session that wrote this entry.
**Verbatim prompt:** not available.
**Benny's own words:** none available. The status file records two decisions of his from that day in the main agent's wording: the unfolded tables get their own enriched schema, and raw uses the type 1 streaming write pattern.
**Interpretation:** load the landed packs to raw with the existing generic notebook, driven by metadata, the same way an earlier API source was added.
**Inferred intent:** get the documents into raw with the least new code, and without disturbing the nightly chain that already runs for the same source system.

### What I did

A builder agent wrote three new files in a worktree stacked on the landing branch, and changed no existing file:

- a hand-run seed script for the metadata database that registers a new connection, one source object, its ingest setup and its key column;
- a job definition that calls the generic raw notebook for that one object, with no schedule and no trigger;
- a static test module (23 tests) that reads the seed and the workflow files and guards the wiring.

The seed is idempotent, runs in one transaction, and aborts without changes when it finds a row with other values than it sets. It also checks, inside the transaction, what the raw notebook will read from the ingest view.

### Why

The existing rows for the source system are selected by connection name in five places in the nightly chain: raw load, delete detection, generic enriched, data quality and extract statistics. An object added to that connection would have entered all five. A separate connection keeps the documents out without an edit to any of those jobs.

### What worked

Modelling the new entity as metadata plus a job, with no notebook. The static tests gave a fast check of the isolation claim: every other workflow selects its connection by equality, and none names the new one.

### What didn't work

Nothing failed, because nothing was executed. That is the weak point of the step, not a result: the seed had not been parsed by a SQL Server and the job had not run.

### What I learned

The raw schema name follows the connection name in the generic notebook. A separate connection therefore gives a separate raw schema, which was not what was ordered. The deviation was put to Benny, who accepted the schema as built.

The root folder on the connection is what points the new connection at the folder landing already writes. With an empty root folder the path would have been built from the connection name, where nothing lands.

### What was tricky

The type 1 streaming write pattern has no known user on the platform. The claim that a pack read twice gives one row per source file rests on reading the merge code, not on a run.

### What warrants review

The seed's guards, the custom options passed to Auto Loader, and whether the job's service principal may create the new schema.

### Future work

Unfolding the documents to columns in enriched (a separate notebook, not built), data quality rules as warnings, and a daily run per environment.

## Step 2: Decide the deployment flag (2026-12-14)

**Author:** main

### Prompt Context

**Speaker:** Benny
**Verbatim prompt:** "dlbrdataestate2025 kofax status", and after the status and the open question: "kør på 0, ellers glemmer jeg det. konsekvenser ved at den kærer er minimal"
**Interpretation:** seed the source object so the metadata release copies it to test and prod, against the main agent's recommendation to keep it in dev until a daily run is decided.
**Inferred intent:** avoid a flag that must be remembered later. The same flag was overlooked for the first part of this source two weeks earlier and cost a round in a release.

### What I did

Before acting on the decision, the main agent checked the claim that the consequence is small: the job has no schedule or trigger on any target, and every other workflow filters on its own connection name by equality. Then a builder agent changed the flag in the seed (the inserted value and the guard), rewrote the header that explained the old choice, the comment in the job file and the test that asserted the old value. The main agent reran the tests afterwards: 203 passed in the folder.

### Why

The recommendation to keep the object in dev protected against a load nobody asked for. Reading showed that the job definition already gives that protection, so the flag added a manual step and little safety.

### What worked

Checking the consequence before agreeing or disagreeing. The check turned a difference of opinion into a list of what was read.

### What didn't work

The first search for the flag in the three files returned nothing, because the brace glob passed to the search tool did not match. The files were then read directly. No wrong conclusion came of it, but an empty search result on a string that had to be there was the signal to stop and read.

### What I learned

The builder found one path the main agent's check missed: an extract pipeline for another source type reads every object when it is started without its filter parameter. Its trigger passes the filter, so it takes a person starting it by hand without the parameter. Two existing sources are already in that set. The statement "nothing picks it up" was corrected to "nothing picks it up without a person".

### What was tricky

The seed's guard now rejects a row that was seeded with the old value, and the seed never updates. If the old version had been run, the new one would abort. The status file says it was never run; the database was not checked.

### What warrants review

That the inserted value and the guard agree. The test reads only the guard.

### Future work

None from this step.

## Step 3: Outside review of the three files (2026-12-14)

**Author:** main, from the reviewer agent's report

### Prompt Context

**Speaker:** Benny
**Verbatim prompt:** "ja", in answer to: "Må Gemini-revieweren få de 3 raw-filer (kode og metadata, ingen data) til review?"
**Interpretation:** one review run, these three files only.
**Inferred intent:** an independent read of code that nothing has executed yet.

### What I did

A reviewer agent sent the three files and the requirements to an outside model in code mode, with an adversarial focus on the T-SQL, the job file and false confidence in the tests. It then checked each finding against the repo itself. The call cost about 0.34 USD by the script's price table.

### Why

The seed had never been parsed, and the builder and the main agent share blind spots.

### What worked

Verifying every finding locally instead of passing the verdict on. Of four findings, one was refuted by the notebook code (the concern assumed a trigger mode the notebook does not use), one cannot be settled by reading (the right to create the schema), and two were true but harmless.

### What didn't work

The outside model did not answer the focus. It gave no finding on rollback and throw order, collation comparisons or idempotency, and returned praise for the seed with nothing behind it. Two of its four findings restated items from the list of unverified points it had been given. The review is therefore not a validation of the seed.

### What I learned

Handing a reviewer the list of what is unverified invites it to hand the list back. The two findings with real content came from the reviewer agent's own reading while verifying: a task that calls a generic notebook without the filter parameter falls back to a filter that matches everything, and the isolation tests only inspect filters that exist; and the flag test matches the guard, not the inserted value.

### What was tricky

The file headers carry the builder's reasoning at length, so the outside model read the author's argument along with the code. The rule of sending requirements and raw material but no conclusions is hard to keep when the conclusions are in the comments.

### What warrants review

Whether the first test gap should be closed for the platform as a whole. It is not live today: every task on the generic notebooks passes a filter.

### Future work

A platform-wide test that every task on a generic notebook passes a filter pinned to one connection.

## Step 4: Commit, push and hand over the seed (2026-12-14)

**Author:** main

### Prompt Context

**Speaker:** Benny
**Verbatim prompt:** "ja", in answer to a question to commit the three files and push the branch without a pull request. Later: "jeg bliver nød til at rykke over på min seges pc for at køre seed. kan du sende scriptet som en vedhæftet fil fra min [private mail] mail til [customer mail]?" (the two addresses are left out here), and "gem status, så seeder jeg det i morgen"
**Interpretation:** publish the branch, get the seed onto the customer machine, record where the work stands.
**Inferred intent:** run the seed himself from the machine that has access, the next day.

### What I did

Committed the three files as one commit (`c8efa0df`) with the customer identity and pushed the branch. No pull request: the branch is stacked on the landing pull request, which is open and waiting for review. Declined the mail: the script was already on the remote after the push, and the session has no mail tool. Gave the two git commands to fetch the branch and the three things to check in the seed's output. Updated the status file with decisions, findings and the next step, and pushed it.

### Why

A branch on the remote is the same file with history. A mail attachment would have been a second, unversioned copy of customer code sent through a private mailbox.

### What worked

Pushing before the question of transport came up made the question disappear.

### What didn't work

Nothing failed in this step.

### What I learned

The status file had been left uncommitted for three days. The customer machine only sees what is pushed, so an uncommitted status file is no status there.

### What was tricky

The seed is about 540 lines. The standing rule is to put run steps in the answer in full and not refer to a file. For a script of that size the rule was set aside, and the file path, the branch and the expected output were given instead.

### What warrants review

The first run of the seed is also its syntax test. If it aborts, the error number says which guard fired.

### Future work

Run the seed in dev, deploy the job to dev, run it, count rows against the lines in landing, and run it a second time to see that nothing new is written. Open the pull request when the landing pull request is merged, or with the landing branch as base.
