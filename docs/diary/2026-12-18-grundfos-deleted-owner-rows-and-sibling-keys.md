# Diary: Grundfos Data Vault, deleted owner rows and sibling keys in curated views

A user reported that one company in a report showed owners that the source had deleted, and that the same company had no sustainability target. The session became a full day: find the cause, correct three curated views in dev and production, and find a second, unrelated cause for the missing target. Benny ran every query himself and pasted the results. The assistant wrote queries, read the results, and had builder agents write the view files and the check files. Company names, object names and counts are left out because they are customer data.

## Step 1: Find why deleted owners still showed

**Author:** main

### Prompt Context

**Speaker:** Benny
**Verbatim prompt:** "Jeg har et issue i [the sustainability dimension]. [A company] er listet med flere ejere, men i kildedata er det ggamle ejere slettet." followed by source rows and a join query with its result. The company and view names are replaced here because they are customer data.
**Interpretation:** Explain why owners that are deleted in the source still appear, and why the target is missing.
**Inferred intent:** Get the report right for the user who complained, without breaking anything else.

### What I did
Read the stored view definitions for all three environments and searched for every view that reads the ownership satellite. Asked for the satellite rows of the reported company. Asked for the distribution of the deleted flag over all open rows.

### Why
The symptom could sit in the load, in the vault or in the views. The satellite rows separated the three at once: the flag was loaded correctly, and no view filtered on it.

### What worked
Reading the definitions before asking for any query. It showed six views with the same gap, and that the old production environment had the same gap in five of them.

### What didn't work
My first answer said four views were affected. A search of the stored definitions found six. I corrected it in the next answer.

### What I learned
The reported symptom named the sustainability dimension, but the wrong owners came from the account fact view and the owner list in the account dimension. The dimension that was named in the report was right for that company.

### What was tricky
More than half of all open ownership rows carried the deleted flag. A filter on it was correct for the reported company and a large change for everything else.

### What warrants review
The claim that the old production environment had the same gap rests on reading its stored definitions, not on a measurement.

### Future work
Two of the six views still have the gap. Their dev files were written from an old snapshot and were never run.

## Step 2: Decide whether the deleted flag can be trusted

**Author:** main

### Prompt Context

**Speaker:** Benny
**Verbatim prompt:** "jeg deployede før jeg kørte kontrol. Vi har importeret prod data fra eksisterende prod i november og siden kørt incrementelle opdateringer . DELETED_AT_SPURCE er en proc, der kører efter hvert load, som identificerer sltettede rækker." followed by the procedure source.
**Interpretation:** The flag is set by a procedure that compares each company's owners with its latest source record. Judge whether that logic can mark real owners as deleted.
**Inferred intent:** Know whether the filter removes true information before it goes to production.

### What I did
Read the procedure and named two ways it could mark a real owner as deleted. Wrote one measurement for each. Then asked for the raw source records of four companies and compared them with the flag.

### Why
The filter removed targets from several hundred companies in dev. Some of them belonged to well known groups, which looked wrong.

### What worked
Going to the raw source record of single companies. Two ownership changes that looked like errors were real: the source itself showed the old owner in an early record and a new owner in a later one.

### What didn't work
Three of my hypotheses were refuted by measurement: a mass update on one date, owners without an id always being marked, and companies missing from the source table. I also stated from general knowledge that one named subsidiary still belonged to its old parent. The source record showed it had been spun off under a new parent. I withdrew the conclusion that the filter removes true subsidiaries.

### What I learned
The flag was right in every case that was checked. The lost targets had another cause: the source had moved subsidiaries to a different record for the same group, while the name match between the target source and the company source still pointed at the old record. A later listing of the new parent records showed that most losses were real ownership changes and only a short list were candidates for a new name match.

### What was tricky
Benny deployed the first dev view before running the check, so the check measured the filter against itself. The builder added blocks that compute the old and the new select independently of the deployed view. From then on every check file was built that way, and it paid off three more times the same day.

### What warrants review
Seven parent records have a target of their own while a child under them does not inherit it. That is not explained.

### Future work
The short list of new parent records needs a name match. Benny owns the matching. Breaks higher up in the source hierarchy and companies without an owner are not to be fixed.

## Step 3: A stale snapshot overwrote a newer view

**Author:** main

### Prompt Context

**Speaker:** Benny
**Verbatim prompt:** "okay, så lad os køre den fulde rettelse alligevel"
**Interpretation:** Correct every view that reads the ownership satellite, not only the one that fixes the report.
**Inferred intent:** One consistent rule for deleted owners across the model.

### What I did
Had a builder write a dev file and a check file per view, based on the definitions stored two and a half weeks earlier. Each check file starts with a baseline: the unchanged select against the deployed view.

### Why
The baseline proves that the file is built on what is deployed. Without it a deploy can silently undo someone else's change.

### What worked
The baseline did its job. For the fact view it showed that the stored definition returned more rows than the deployed view, and none the other way.

### What didn't work
Benny deployed the file before reading the baseline, so a newer change in dev was overwritten. The difference matched, to the row, the number of hub accounts from one record source: the stored definition excluded a record source value that does not exist, and someone had since corrected it. Snowflake keeps no old view definitions, so the lost definition was found in the query history, and its row count and hash matched the earlier measurement of the deployed view.

### What I learned
A stored definition is a snapshot, not a basis. For production the builder worked only from a definition fetched the same day, and diffed it against the dev basis before applying the change.

### What was tricky
The recovered definition read the production vault paths while dev reads a sandbox. Whether it was the right one could only be settled by the hash.

### What warrants review
The dimension views contain non-deterministic expressions, so their baseline shows row differences that are noise. The check files carry a second comparison on the stable columns only.

### Future work
None beyond the two views that were not run.

## Step 4: A check query that hid parent companies

**Author:** main

### Prompt Context

**Speaker:** Benny
**Verbatim prompt:** "men jeg forstå ikke hvorfor [company id] ikke har nogen targets?"
**Interpretation:** A parent company was missing from his own control query after the deploy.
**Inferred intent:** Make sure the fix did not remove a target that should be there.

### What I did
Pointed out that his query joined four views with inner joins, so the company could drop out in three places. Wrote the same query with outer joins.

### Why
I did not know which company the id was. Naming the three possible causes and one query to separate them was safer than guessing.

### What worked
He answered that the company was the top parent and had no owner. The outer join then showed the target in place.

### What didn't work
Nothing failed in this step.

### What I learned
After the fix a company without an active owner gets the unknown owner key in the fact view. Any query, or report relation, that joins inner on the owner hides every such company.

### What was tricky
The same effect may exist in the report model. That was not examined.

### What warrants review
Whether the report filters targets through the owner relation.

### Future work
Ask the report owner how the account dimension is related to the fact table.

## Step 5: Several hash keys per company

**Author:** main

### Prompt Context

**Speaker:** Benny
**Verbatim prompt:** "Jeg tror en af grundende til, at der er fejl i sust. target i power bi skyldes der er flere gyldige hash keys per company Id."
**Interpretation:** The account dimension holds more than one row for the same company id, and only one of them has a target.
**Inferred intent:** Find the real cause of the missing target in the report.

### What I did
Connected it to a finding from a month earlier in the project notes: the account hash key is built from name and address, not from the company id. Wrote one query for the scale and one for which key the fact rows use. Laid out two workarounds with their cost. Benny chose to copy the target to all keys with the same company id. A builder wrote the view and a check file for dev, then for production.

### Why
A renamed company gets a new key, and the old key's row stays open. Ownership rows point only at the newest key, so only that key inherits a target.

### What worked
The builder made copies only for keys that had no target of their own. That left the ranking clause untouched and reduced the change to one new common table expression and one changed line. The check showed no keys lost, no existing key with a changed target, and a low maximum of new keys per company, which rules out a placeholder id collecting unrelated companies.

### What didn't work
My brief asked for an extra sort term in the ranking clause to protect existing keys. The builder's design made it unnecessary, and I had already told Benny it was needed. I corrected that in the next answer. The builder's first generation run also made the new expression read from itself: a blanket line replacement hit the text it had just inserted. It showed in the diff and was fixed before handback.

### What I learned
His hypothesis was right as a phenomenon and only partly as a cause. The old keys carry almost no fact rows, so plant data in the report already had the target. The visible effect is in a company list, where the old name appears as a second company without a target.

### What was tricky
The copy is a patch on a view. The old keys still have no owner and no primary vertical, and the company still appears twice. The root is the business key in the vault, and that decision has been open for a month.

### What warrants review
A small number of new keys have no sibling in the old output. The builder's explanation is that two company ids can share one key. That is reasoned, not measured.

### Future work
The business key decision. Until then every new attribute that follows ownership will have the same gap on old keys.

## Step 6: Release

**Author:** main

### Prompt Context

**Speaker:** Benny
**Verbatim prompt:** "godt vi har releaset til prod og afventer test fra [a colleague]. gem status, skriv dagbog"
**Interpretation:** The views are in production, a colleague will test, and the session should be recorded.
**Inferred intent:** Close the day with the state written down.

### What I did
Updated the project status file in the private status repo, committed and pushed it. Wrote this entry.

### Why
The status file is what the next session reads first.

### What worked
The status file had been updated at each finding during the day, so the final edit was short.

### What didn't work
I have seen no check results from production. The status file says so. Whether the last production file, the one with the copied targets, was part of the release was not confirmed to me, and the status file says that as well.

### What I learned
Benny deployed before running the check three times in one day. Check files that do not depend on the deployed view made that harmless twice. The third time it overwrote a view, and only the query history saved it.

### What was tricky
Keeping measured and reasoned apart in a long session where numbers from two environments were pasted in turn.

### What warrants review
The production numbers: how many companies lost a target with the filter, how many went to the unknown owner in the fact view, and how many keys got a copied target. All three check files can be run after the deploy.

### Future work
The colleague's test result. The two views that still have the gap. A message to the product owner that the row count of the sustainability dimension has changed.
