# Diary: Grundfos curated-view quality checks across four environments

Go-live readiness for the new production Data Vault at Grundfos (Snowflake, VaultSpeed). Benny runs every query; the session writes the queries, reads the results and routes fixes through builder agents into a local fixes folder, never into the customer repo. Four environments are compared each time: dev (curated reads a sandbox vault), test, new prod and old prod.

## Step 1: Industry-and-vertical dimension after a new SIC mapping upload

**Author:** main

### Prompt Context

**Speaker:** Benny
**Verbatim prompt:** "Godt. Jeg har loadet nye SIC værdier til dev - lige nu er kilde og data vault ens, men dim mangler rækker. jeg har lagt ddl og kildedata fra vaulten i claudes_folder/file.txt"
**Interpretation:** Find out why the dimension view has fewer keys than the reference table it reads.
**Inferred intent:** Decide whether the gap is a view defect or a source defect before go-live.

### What I did
Compared the pasted reference rows with the view's filters. The missing product codes all had an empty SIC id, and the view's first part requires a SIC id. Gave Benny a query that isolates those rows so the business owner could see them. Later, on Benny's instruction, had a builder add a temporary hotfix: two generic product keys each had two source rows, and the view merged them with LISTAGG into one aggregated vertical. The hotfix keeps the one vertical the business owner chose for each. Also wrote a check script that tests for merged verticals against the single names in both mapping tables.

### Why
The business wants one vertical per key, not an aggregate, and the source owner will fix the file later. The hotfix is meant to be removed when that happens.

### What worked
Separating "source error" from "view error" with one isolating query. The business owner accepted it as a source issue, so the view stayed unchanged for that part.

### What didn't work
My first orphan query joined on the raw product id and flagged the generic keys as missing. The view rewrites those keys before the final select, so the join was wrong. A query on the rewritten key returned 0. My first merged-vertical check used `LIKE '%,%'`, and Benny pointed out: "Husk at der også er navne på verticals, der ernt faktisk er komma i". It was replaced with a check against single names.

### What I learned
Check the final key the view produces, not the raw source key, when the view rewrites keys. A delimiter test is useless when the values can contain the delimiter.

### What was tricky
The same aggregation pattern hides more cases than the two the business reported. A sweep found further SIC codes with conflicting verticals or descriptions, which went to the source owner's list rather than into the hotfix.

### What warrants review
The hotfix predicate is NULL-safe and scoped to two SIC codes on one generic key. Check it is removed when the corrected file is loaded.

### Future work
Remove the hotfix after the source fix. Resolve the remaining conflicting codes with the source owner.

## Step 2: Profile fact rows pointing at unknown accounts and ghost projects

**Author:** main

### Prompt Context

**Speaker:** Benny
**Verbatim prompt:** "[sat row: 1900-01-01 / 2999-12-31 / -1 / 0] og [GET_DDL VW_DIM_ACCOUNT, full] ja, fjern gjosts"
**Interpretation:** The account behind the failed prod check only has a ghost-like satellite row; remove such keys from the fact view the same way the dimension does.
**Inferred intent:** Make the fact-to-dimension relation clean in prod without losing real rows.

### What I did
Traced a prod check failure (a few fact rows with an account key missing from the account dimension) to a real hub key whose only satellite row carried the placeholder name the dimension filters out. A builder extended the fact view's ghost set with keys whose open project-source satellite row has a placeholder name, mirroring the dimension. For a ghost project key, the builder rewrote it to the existing "no project" fallback key instead of dropping the row. Added a check script for orphans, ghost projects, rows per source and over-removal. Benny ran it in dev and prod and the over-removal check came back empty; the fix was sent to deploy.

### Why
Dropping rows blindly would have removed many legitimate rows that use the fallback key for "no project". Remapping keeps them.

### What worked
Asking for a distribution of rows per source and key type before choosing between drop and remap. It showed which rows the fallback legitimately carries.

### What didn't work
The account part could not be tested in dev because the affected key does not exist in the sandbox vault. Only prod could confirm it.

### What I learned
In this vault a real hub key can have only a ghost-like satellite row, so "ghost" cannot be detected from the hub's load cycle alone. The dimension's own filter is the reference for what the fact must exclude.

### What was tricky
The prod fix file had drifted from the dev file. It was regenerated from dev, so only the schema lines differ.

### What warrants review
The over-removal check after deploy, and that row counts change only for the project-source rows.

### Future work
Run the check script and the full relation sweep in all four environments after deploy. A decision for the report owner: show (Blank) for "no project" or add a "No project" dimension row.

## Step 3: Marketo profiles missing from the profile dimension

**Author:** main

### Prompt Context

**Speaker:** Benny
**Verbatim prompt:** "husk at vi har dev, test, ny-prod, gammel-prod"
**Interpretation:** Compare every finding across all four environments, not only the one under test.
**Inferred intent:** Use old prod as the reference for what correct looks like.

### What I did
The relation sweep showed that, in dev, test and new prod, every fact row from the Marketo source has a profile key with no dimension row; old prod has only a handful. Extracted the old and new dimension DDL from a metadata dump and compared them. Both get Marketo data through a business-vault same-as link and filter out profiles without a release date. Wrote queries for Benny to measure where the fact's profile keys land: hub, Marketo satellite, and each side of the link.

### Why
If the dimension drops these profiles, the Power BI report shows them as (Blank) for a large share of the profile facts.

### What worked
Using the fact view's raw binary key column instead of re-deriving the integer hash. It removed one source of mismatch from the test.

### What didn't work
My first query looked up the hub in the production vault schema, but dev's curated layer reads the sandbox. The result was hub matches = 0, and every count that depended on it was 0 by construction. The second run used the link from the production business vault, while query 1 had shown that dev's dimension reads the sandbox business vault. That count was meaningless too. Lesson: read the dimension's actual source path (via `GET_DDL`) before writing the comparison query, per environment.

### What I learned
Measured in dev: all orphan keys exist in the sandbox hub, and none has an open Marketo satellite row. The link has two profile columns, and the dimension joins on the Marketo-lead side only.

### What was tricky
Two hypotheses remain open and are not verified. Either the fact and the dimension use opposite sides of the link, or the sandbox Marketo satellite is empty. The next query separates them.

### What warrants review
That each environment's run uses the schema paths that its own dimension DDL reads.

### Future work
Run the separating query in dev, then in test, new prod and old prod. The answer decides whether this is a load issue or a view fix.
