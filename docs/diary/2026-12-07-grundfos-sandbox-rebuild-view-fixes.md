# Diary: Grundfos Data Vault, curated view fixes after a sandbox rebuild

A curated dimension view returned far fewer rows in the new dev environment than in the old production environment. The session started as a row count question and became a full day of diagnosis: one fault in the generated business vault link, one sandbox rebuild, and four curated views corrected and verified in dev. Benny ran every query himself and pasted the results; the assistant supplied queries, read generated code and DDL snapshots, and routed all SQL changes through the builder agent. Customer object names, keys and row counts are left out of this entry on purpose.

## Step 1: Find why the dimension view lost rows

**Author:** main

### Prompt Context

**Speaker:** Benny
**Verbatim prompt:** "grundfros. Jeg har viewet [a sustainability dimension view], der ikke har samme rækkeantal i ny dev og gammel prod." followed by the two view definitions. The view name is replaced here because it is a customer object name.
**Interpretation:** Compare the two definitions and the data behind them, and say why the counts differ.
**Inferred intent:** Decide whether the new platform can go live with this view, and what has to change first.

### What I did
Split the view output into its two branches with a count query, then measured the link table against the hub, then measured the join attribute two ways. Read the generated loading code for the link in the release package. Compared the source tables in three environments.

### Why
A row count difference has many possible causes. Splitting by branch showed at once that one branch was near empty, which narrowed the search to the link between two sources.

### What worked
Asking for one small count query at a time. Each result removed one explanation. Measuring the same join on two candidate columns in both old and new environments settled the cause without argument.

### What didn't work
My first conclusion leaned on the name of the link object: I read the name as proof of which column it joined on. Benny rejected it: "Det er en fejlslutning - det skyldes objekter har skiftet navn ved migreringen". He was right that the name proved nothing. The conclusion itself survived, but only after the measured comparison in the old environment.

### What I learned
Two causes were stacked. The dev view read a sandbox vault whose hash keys were built differently from the source it was matched against, and the generated link joined on the wrong attribute of the mapping table. Either one alone would have hidden the other.

### What was tricky
Benny pasted numbers from "prod" without saying which of two production environments. I asked once; guessing would have inverted the comparison.

### What warrants review
The claim that source data is at the same level in all three environments rests on four counts per environment, not on a row comparison.

### Future work
The same correction has to reach the main vault release for test and production. That package had not been generated when the session ended.

## Step 2: Read the new release package and follow the sandbox rebuild

**Author:** main

### Prompt Context

**Speaker:** Benny
**Verbatim prompt:** "C:\claudes_folder\documents\grundfos\ ligger 2561 og 2560, der viser at LNA objecktet ændrer stuuktur. Er der erandet der ændres og hvilke kilder skal resettes?"
**Interpretation:** Diff the new generated package against the previous one and list every structural change and its reload consequence.
**Inferred intent:** Know the blast radius before running the deploy.

### What I did
Compared the generated DDL and loading code with two earlier packages. Then interpreted the vault checks and curated checks Benny ran after each stage of the reload, against a baseline from a week earlier.

### Why
The package dropped and recreated every schema, so every source had to be reloaded. That had to be said before the deploy, not after.

### What worked
Keeping a baseline file from an earlier validation run. It let me derive a missing "before" number later in the day from a full check Benny had run that morning.

### What didn't work
A workflow tool error blocked the business vault load: "Error: ERROR: NO FL workflows have been created yet for this dv release, please do that first." The fix was procedural (create the foundation workflows for the new release first), found in workshop notes in the private status repo.

### What I learned
After a full reload, the record source on shared hub rows depends on load order inside a cycle. A view that filters on the hub's record source can lose rows after a reload even though no data is missing. This was derived from two counts and is still unmeasured.

### What was tricky
The first vault check after the rebuild contradicted itself (an empty hub with no orphan keys) because only one source had loaded so far. It looked like a fault and was only an intermediate state.

### What warrants review
Four curated views still differ from the baseline without an explanation. They are listed at the top of the project status file.

### Future work
Run the full relation check again after the day's fixes; it was only run before them.

## Step 3: Two profile views that could not meet on the key

**Author:** main, with three builder runs

### Prompt Context

**Speaker:** Benny
**Verbatim prompt:** "LAD OS KIGGE PÅ FACT_PROFILER"
**Interpretation:** Find why a large share of profile keys in the fact view had no dimension row, also after the business vault load.
**Inferred intent:** Close the largest remaining relation error before test and production.

### What I did
Read the fact and dimension definitions in old production and in dev. Found that the old fact translated the profile key through the business vault link and the new one did not, and that the two sources build their business keys from different attributes, so the keys can never be equal. Had Benny measure how many keys translate. The builder restored the translation, then added a name filter that mirrors the dimension, then generated production versions by path substitution.

### Why
The fix had to make fact, bridge and dimension agree on the same set of profiles, in the same key.

### What worked
Measuring before each change: first how many keys translate, then whether the mirrored filter would remove any profile the dimension keeps (it removed none). The builder proved "only paths differ" for the production files by substituting the paths back and getting a byte-identical file.

### What didn't work
I named the wrong filter as the cause of the remaining gap. The dimension has two name filters; I had read the inner one and not the outer one at the end of the view. The measurement showed the placeholder was a literal text value that only the outer filter removes.

### What I learned
Read a view definition to its last line before naming a cause. A second filter after the final UNION is easy to miss in a view of several hundred lines.

### What was tricky
The translated branch now inner joins the business vault link. In an environment where that link is empty, the branch returns nothing and millions of fact rows vanish silently. The business vault had not been loaded in test and production, so the production files exist but must wait.

### What warrants review
Benny chose to keep the dimension filter and remove the same profiles from fact and bridge. That is a deliberate difference from old production and the business owners have to be told.

### Future work
Deploy order for test and production is written at the top of the status file: new vault release, business vault load, measure both links, then the views.

## Step 4: A cross product reported by a business user

**Author:** main, with two builder runs

### Prompt Context

**Speaker:** Benny
**Verbatim prompt:** He forwarded a query and its result set from a business user, with the user's remark: "Tjek lige her - kontakter duplikeres over flere accounts"
**Interpretation:** Decide whether this is a data fault or a view fault, and fix it.
**Inferred intent:** Answer the business user with a confirmed cause and a fix in dev.

### What I did
Read the project fact view and found that two branches joined all companies on an order with all contacts on the same order, with nothing pairing them. The same fault had been fixed in the profile fact a week earlier and never carried over. The builder ported the pairing logic and wrote check queries. I wrote one twelve-row verification query (the reported case, row counts per branch, keys without a dimension row), which came back clean, and generated the production file.

### Why
The reported symptom was an exact square (n companies times n contacts), which points at a missing join condition, not at bad data.

### What worked
Reusing a verified fix and its documented pitfalls instead of designing a new one. One verification query with the expected value next to each measured value was easy for Benny to read at a glance.

### What didn't work
I proposed adding DISTINCT to a third branch to remove a few hundred "exact duplicate rows". The number was a measuring error: COUNT(DISTINCT a, b, c) skips rows where any of the columns is NULL, and the surrounding SELECT was already DISTINCT, so the view cannot emit exact duplicates. The builder caught it while reading the file. The change was rolled back from the builder's backup copy.

### What I learned
A multi-column COUNT(DISTINCT) is not a duplicate test when any of the columns can be NULL. And a fix found in one view should trigger a search for the same join shape in sibling views; here it took a business user a week to find the second instance.

### What was tricky
The grain differs between the two fact views. In the profile fact an inner join on the pairing is right; in the project fact it would remove companies that have no contact. The builder chose a left join, which keeps the company with an empty profile key. That is a new value in that part of the view and most rows of one branch have it.

### What warrants review
Whether the report model tolerates an empty profile key, and whether the business owner wants those rows shown, replaced by an unknown key, or removed. The third branch still has a cross product that cannot be fixed: the source has no reference from contact to company.

### Future work
Deploy the production file for the project fact (it does not depend on the business vault) after taking a before count per branch. Tell the business user about the unfixable branch.
