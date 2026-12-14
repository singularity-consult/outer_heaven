# Diary: nightly O90 chain red in prod after a storage connection reset

The nightly O90 chain on the SEGES Data Estate platform failed in production. The session started as a question about the cause and ended with a repair run that made the chain green again.

## Step 1: Diagnose the failed run and repair it

**Author:** main

### Prompt Context

**Speaker:** Benny
**Verbatim prompt:** DLBRdataestate2026 jeg kan se prod jobbet for ø90 er fjelet - hvAD SKyldes det?
**Interpretation:** Find out which O90 job failed in production last night and what the root cause was.
**Inferred intent:** Know whether the failure is a code or data defect that needs a fix, or something that a rerun solves, and get the platform green again.

### What I did

I read the project status notes to get the names of the O90 chains, then listed the production job runs for the last three days through the Databricks CLI. The first call failed because the stored login for the production profile had expired; Benny logged in again and the listing worked.

The list showed one red chain: the daily O90 master job and the raw ingest job it starts. I fetched the task list for both runs, then the run output of the failed task. The output held a long stack trace. I searched it for the `Caused by` lines instead of reading it top to bottom. The storage path in the error only carried a table id, so I looked the id up in `system.information_schema.tables` on `storage_path` to get the table name.

Benny approved a repair run. I checked that neither job had an active run, started the repair with all failed tasks, and left a background poll running every five minutes until the run ended. Afterwards I wrote the incident into the private status notes.

### Why

The failed task only reported "Workload failed, see run output for details" at job level. The real cause was three levels down: master job, child job, task output. Without the table lookup the error named a file, not a table, and that is not enough to say what was affected.

### What worked

- Listing all runs in the workspace for a time window, instead of guessing the job, found the red chain in one call and showed at the same time which neighbouring chains were green.
- Searching the stack trace for `Caused by` gave the root cause in one step: a `FAILED_READ_FILE.NO_HINT` during a MERGE into a raw table, caused by `java.net.SocketException: Connection reset`.
- Looking up the table id in `system.information_schema.tables.storage_path` turned an anonymous storage path into a table name.
- The repair run reran the failed raw load and the three skipped downstream tasks. All of them ended in SUCCESS.

### What didn't work

The first attempt to list jobs failed on authentication:

```
Error: A new access token could not be retrieved because the refresh token is invalid. To reauthenticate, run the following command:
  $ databricks auth login --profile prod
```

The first attempt to start the repair through the generic API command failed:

```
databricks api post /api/2.2/jobs/runs/repair --profile prod --json '{"run_id": <run id>, "rerun_all_failed_tasks": true}'
Error: Not Found
```

The dedicated command worked: `databricks jobs repair-run <run id> --rerun-all-failed-tasks --no-wait --profile prod`. I did not find out why the 2.2 path returned Not Found.

### What I learned

- No task in the chain has a retry setting. One dropped connection to storage after two and a half hours of loading fails the whole night.
- A repair run of a master job that starts child jobs reruns the child job as a new run. The downstream tasks wait as BLOCKED until it ends.
- The statistics task at the end of the chain runs even when the raw load fails, and it reports SUCCESS. A repair run does not rerun it, because it did not fail.

### What was tricky

The last task of the repair ran longer than the night before, 59 minutes against 44 at the time of the check. The task itself showed only RUNNING. Listing active runs with their tasks showed that it had finished its own loads and was waiting on a nested chain two levels down that ended in a Power BI refresh. Without that listing it looked like a hanging task.

### What warrants review

- The statistics task wrote its rows for the night right after the failed load. What it wrote was not checked. Compare the row for that night with a normal night.
- The cause is stated as a network fault because the innermost exception is a connection reset and the seven nights before were green. The file itself was not test-read afterwards; the successful rerun of the same MERGE is the only evidence that it is readable.

### Future work

- Decide whether the raw load task gets `max_retries`. It would have covered this fault. The price is up to two and a half hours for each new attempt.
- Decide whether the statistics task should skip or flag a night where the raw load failed.

## Step 2: Check the Power BI reports downstream

**Author:** main

### Prompt Context

**Speaker:** Benny
**Verbatim prompt:** hvad med de påvirkede powerbi-rapporter downstream?
**Interpretation:** Find out which Power BI reports depend on the failed chain and whether they are up to date after the repair.
**Inferred intent:** Know whether report users still see old numbers, and whether anything more has to be run.

### What I did

I listed the production runs for the last two days with their tasks and kept the ones that touch a model refresh. That gave the dependency chain: the daily master job starts a global model job, which starts a customer model job, which refreshes two Power BI models. Both refreshes ran with SUCCESS at the end of the repair run.

I then compared the list of semantic models in the repo with the refresh jobs that ran. One model has its own chain and was green during the night. Four import models had no refresh from Databricks in the period at all.

To confirm from the Power BI side I read refresh history and schedules through the Power BI REST API with Benny's own login.

### Why

A green Databricks task says that the refresh notebook ended without an exception. It does not say which dataset was refreshed, so the report side needed its own check.

### What worked

Listing runs with `expand_tasks=true` showed the nested job chain in one call, including the refresh tasks three levels below the job that failed.

### What didn't work

The Power BI check could not confirm the two refreshes. The refresh notebook reads the workspace id from a secret, and the workspaces the login can see do not hold one of the two models at all. The other model exists there, but its history shows no refresh on the day. The job refreshes datasets in a workspace I could not see.

A first attempt to scan the semantic models for storage mode with `grep "mode: *[a-zA-Z]+"` found nothing, because the model files are JSON and write `"mode": "import"`.

### What I learned

Two reports showed numbers that were one day old from the normal refresh time in the night until the repair run ended before noon. The other reports were not touched by the incident.

### What was tricky

The production workspace that is visible holds copies of several models with refresh histories that stopped months ago or fail on every run. It is not known whether users read those copies, so they could not be used as evidence in either direction.

### What warrants review

The statement that the two models are up to date rests on the Databricks task status alone. Verify it in the refresh history of the workspace that the production secret points at.

### Future work

- Find out which workspace the production secret points at, and record it in the status notes.
- Decide what to do with the model copies that no longer refresh.
