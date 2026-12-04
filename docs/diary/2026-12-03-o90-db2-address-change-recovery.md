# Diary: O90 source database moved address, extraction recovered in three environments

The O90 source database (DB2) of the SEGES Data Estate platform got a new network address. The self-hosted integration runtime could not reach it, so the nightly extraction failed in every environment for several nights. This entry covers the recovery over two days: confirming that the firewall was open, running the extraction one environment at a time, and then clearing a safety guard that rejected the backlog of deletions. A side question about moving the platform to serverless compute is recorded as its own step.

## Step 1: Confirm the firewall opening and run the extraction per environment

**Author:** main

### Prompt Context

**Speaker:** Benny
**Verbatim prompt:** dlbrdataestate2026 - ø90 firewall ussie
**Interpretation:** Resume the open issue from the day before: the new database address was blocked from the integration runtime and the service desk had been asked to open the port.
**Inferred intent:** Find out whether the port is open now and get the O90 extraction running again in dev, test and prod.

Later prompts in the same step, verbatim:

- "start kørsel i dev, jeg opdaterer KV i test-prod"
- "nej. når dev adf er færdig, lav samme trigger i test adf - databricks kan køre uafhængigt, men kun et miljø bør belaste ø90 ad gangen, da vi er midt på dagen"
- "når test er færdig, start prod - explicit godkendelse"

### What I did

I read the project status in command-deck and found the note from the day before. I then started the small connection test pipeline in dev (one row from the source) instead of asking for a port test on the runtime machine. It succeeded. I checked the version timestamps of the connection secret in the dev key vault without reading its value, to confirm the run had used the new address.

A read of the pipeline runs in test and prod showed that every O90 extraction had failed for two evenings in a row. Both environments share one integration runtime with dev, so the firewall opening covered them as well; only their secrets were still old.

Benny updated the secrets in test and prod himself. I started the daily extraction in dev with the same parameters as the scheduled trigger, waited for it to finish, started test, waited, and started prod after an explicit approval. Each start was preceded by a check that no pipeline was in progress in any of the three environments.

### Why

The source system is in use during the day. Benny wanted only one environment reading from it at a time, so the three runs had to be strictly sequential. Reusing the trigger's own parameters meant the manual runs produced the same files and log paths as a normal night.

### What worked

The one-row connection test is a cheap, safe way to prove a path end to end: network, secret, driver and sink. Reading only the timestamps of the secret versions confirmed which secret was in play without exposing it. A background poll per run, reporting only on completion or first failure, kept the conversation quiet for the hour or more each run took.

### What didn't work

My first read of the pipeline runs failed with `AuthorizationFailed` because the CLI defaulted to the wrong subscription. Passing the subscription name explicitly fixed it. The next day the same call failed for dev only, because the time-limited role for that environment had expired.

A combined command with a long wait exceeded the two-minute foreground limit and was moved to the background, which delayed the first progress report.

### What I learned

A shared integration runtime means a network fix is proven for all environments by one test, but each environment still has its own secret. The two have to be checked separately.

### What was tricky

"Start kørsel i dev" did not name a pipeline. I chose the daily extraction and said that I had not started the separate key extraction, so the choice was visible and could be corrected.

### What warrants review

The two vaults in test and prod reject reads from my address, so the secret change there was only confirmed indirectly, by the extractions succeeding.

### Future work

Dev ran two more child pipelines than test and prod. Nobody has looked at which two tables that is.

## Step 2: Side question on moving everything to serverless compute

**Author:** main

### Prompt Context

**Speaker:** Benny
**Verbatim prompt:** et lille sidespørgsmål. hvad forhindrer i dataestate2026 at vi skifter ver til udelukkende at bruge serverless?
**Interpretation:** List the real obstacles in the code base, not general ones.
**Inferred intent:** Decide whether a move to serverless is a small or a large piece of work.

Follow-up, verbatim: "1 så man an ikke standardisere installation men den skal kaldes i hver notebook? 2 kan vi undgå at bruge cache? 3: jeg tænker ikke at store datamængder nødvendigvis er et problem for serverless - hvordan håndteres dette ift regulær compute? 4: Igen hvordan håndterer man normalt denne udfordring?"

### What I did

I searched the main branch for cluster definitions and for code patterns that behave differently on serverless: the shared library that the cluster policy installs, DataFrame caching, Spark settings set from notebooks, JDBC connections and streaming triggers. I then had the vendor documentation fetched and read for the points I was about to state: caching support, job environments, settable Spark properties, memory options and network access.

### Why

The working rule is to separate measured from unverified. The training note for this model also says to trust preconceptions less in this area, so the documentation was read before answering the follow-up.

### What worked

Reading the documentation corrected two things I would have stated wrongly: caching is available on serverless in a preview from a newer environment version, and a job-level environment applies to notebook tasks, which the repo already uses in two jobs.

### What didn't work

My first answer implied that the shared library was notebook-level work. Benny questioned it, and the repo showed it is a job-level declaration that can sit in one shared variable. I said so in the next answer.

Two read-only shell commands were refused once each by a transient permission check and had to be replaced with file searches.

### What I learned

The local checkout of the customer repo was on an old, deleted branch. Searching it would have described the code as it was six weeks ago. Fetching and searching the remote main branch avoided that.

### What was tricky

Separating hard blockers from work items. Nothing is a hard blocker; two points (driver memory for one heavy transformation, network access to a SQL database) can only be settled by trying.

### What warrants review

The claims about broadcast-join settings and join hints on serverless are from documentation and reasoning, not from a run.

### Future work

Check whether the streaming code only uses triggers that serverless allows, and what the change does to cost.

## Step 3: The delete-detection guard rejected the backlog

**Author:** main

### Prompt Context

**Speaker:** Benny
**Verbatim prompt:** tjek status på ø90 i de tre miljøer efter nattens kørsler
**Interpretation:** Check both the extraction pipelines and the downstream jobs after the first night on the new address.
**Inferred intent:** Confirm the incident is closed.

Later prompts in the same step, verbatim:

- "hvor mange rækker er daposttext på? Det lyder fint nok når vi tænker det er et 4 dages hul vi fylder op"
- "prøv"
- "ja og gør det i test og prod også"
- "ja start prod"

### What I did

The extractions were green, but the main downstream job had failed twice in each environment. The raw load succeeded; the delete-detection task stopped on a guard that refuses to mark rows deleted when coverage drops below 95 percent. One large table tracked through the source's change log was over the limit in all three environments, with nearly the same number of rows each time.

Benny's reading was that this was simply four days of deletions arriving at once. I measured it instead of agreeing: the table's size, the normal number of deletions per night in the past month, and then a join of the current rows against the source's own delete records, grouped by the date the source deleted them. The join returned exactly the number the guard had rejected, all dated within the outage, and no row had been loaded after its deletion. The same join in test and prod matched their guard numbers exactly too.

The project's runbook allows the guard to be overridden for a named table once the deletions are shown to be real, and requires the run to cover that table only. I ran the override in dev first, confirmed the table history showed the expected number of updated rows, and then ran test and prod. Finally I started the main downstream job in prod on request; all five tasks finished green, the first green run there in more than four days.

### Why

The guard cannot tell a broken key set from a real purge. The runbook says a rejection is a task, not an obstacle, and records an earlier case on the same table where an override was refused because the evidence did not hold. The join against the source's delete records was the evidence that was missing then.

### What worked

Matching a count three ways: the guard's number, the join's number and the number of rows the merge updated. All three agreed to the row in each environment. Running dev first proved the parameters before prod was touched.

### What didn't work

My first queries against the change-log table returned nothing. The entity and operation columns are fixed-width and blank-padded in the source, so an equality test on the trimmed name found no rows until I trimmed the column as well.

The CLI profiles for test and prod had expired refresh tokens:

```
Error: A new access token could not be retrieved because the refresh token is invalid.
```

Benny logged in again for both. The first login attempt for prod hung in the background and the second one succeeded.

### What I learned

An outage of a few nights turns ordinary deletions into a guard rejection on any large table with high churn, and it does not heal by itself: the backlog stays until someone clears it, so every following night fails the same way. The size check (normal nightly deletions times the number of missed nights) is a quick plausibility test, and the join by source delete date is the proof.

### What was tricky

The guard failure hides behind a green extraction. The first status check the evening before only covered dev, because the other two logins had expired, and I reported that gap instead of assuming the other environments looked the same.

### What warrants review

The override was run on my measurement in each environment. A reviewer can repeat the join and compare it with the table history for the merge on the day of the override.

### Future work

Check the following night in all three environments. Dev and test still have not had a green run of the main downstream job since before the outage. Consider whether the guard should scale its threshold with the number of nights since the last successful run, so a known outage does not need a manual override.
