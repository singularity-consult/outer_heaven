# Diary: NHR integration reaches main after a squash broke a PR stack

The NHR integration (the Danish e-invoicing register, loaded into the SEGES data platform) sat in three stacked pull requests: landing, raw plus enriched, and a daily lookup per customer key. The session started as a status question, turned into a red CI check, and ended with a recovery after two of the three pull requests were squash-merged into their parent branches instead of main. The release to test and prod was investigated and postponed.

## Step 1: Fix the failing CI check on the bottom pull request

**Author:** main (fix carried out by the `builder` sub-agent on a brief from main)

### Prompt Context

**Speaker:** Benny
**Verbatim prompt:** `<link to the failing CI job, redacted: it contains the customer repo name and run ids> fejler. ret fejlen`
**Interpretation:** Read the failing job log, find the cause, and fix it on the pull request branch.
**Inferred intent:** Get the bottom pull request of the stack green so the stack can be merged.

### What I did

Read the failed log with `gh run view <run> --job <job> --log-failed`. The bundle validation job runs a small Python guard that requires every job in the Databricks bundle to carry a `project` tag from a closed list. The new ingest job was tagged `nhr`, and `nhr` was not in the list. The list lives in one file only, `deployment/databricks/check_workflow_tags.py`.

I looked for precedent with `git show` on the commit that introduced the previous new source: it added its own tag to the list in the same pull request as its jobs. I briefed the builder to add one line, run the guard locally, commit, push, and merge the fix forward through the two branches stacked on top (plain merge, no rebase, no force push). Fix commit on the bottom branch: `8f45eea6`.

### Why

The guard exists for cost reporting: the tag decides which project a job's cost lands on. Tagging the job with an existing consumer project would have hidden the source in the cost report. Every other source has its own tag, so a new source gets a new tag.

### What worked

Checking how the previous source was added settled the design question in one command. The builder ran the two guards locally in each branch before pushing and confirmed the stack order with `git merge-base --is-ancestor` rather than trusting my description.

### What didn't work

I told Benny that the two upper pull requests failed on the same check. They did not: the validation workflow triggers only on pull requests that target main, and the two upper ones targeted their parent branch. `gh pr checks` on them returned `no checks reported`. No validation had ever run on their content. The builder found this; I had stated it as fact without looking at the trigger.

### What I learned

In a stack, only the bottom pull request gets CI when the workflow is filtered on the base branch. "Same file, same failure" does not follow.

### What was tricky

The check script did not exist in the branch checked out in the main clone, so a plain `grep` in the working tree found nothing. `git show origin/main:<path>` was the way to read it. In Git Bash that argument was mangled by path conversion (`origin\main;.github\...`) until I set `MSYS_NO_PATHCONV=1`.

### What warrants review

The one-line change to the closed tag list, and whether `nhr` is the tag the cost report should group on.

### Future work

The upper pull requests of a stack never see the bundle validation until they are retargeted. That is a process gap, picked up in step 2.

## Step 2: Recover after two pull requests were squashed into their parents

**Author:** main (merge and new pull request carried out by the `builder` sub-agent on a brief from main)

### Prompt Context

**Speaker:** Benny
**Verbatim prompt:** `de skulle værert squash og merget - er alt godt?`
**Interpretation:** Verify that all three pull requests are on main after his squash merges.
**Inferred intent:** Confirmation that the whole integration is on main, or a clear statement of what is missing.

### What I did

His first message said the three were merged; at that moment GitHub still showed all three open, and I said so and warned that the two upper ones pointed at their parent branches. A few minutes later all three were merged, within thirty seconds of each other. I checked what main contained: only the landing part (squash commit `4102db21`). The other two squashes had landed in the feature branches below them. Nothing was lost: the middle branch held the full stack, and its tree was byte-identical to the old top of the stack (`git diff --stat` between the two was empty).

A trial merge with `git merge-tree --write-tree --name-only origin/main <branch>` showed one add/add conflict, on the job's workflow file, because the squash had cut the history and both sides had "added" the file. Benny approved the plan with `ja`. The builder merged main into the branch, took the branch version of the conflicted file, verified, pushed, and opened one new pull request against main (merge commit `9b95bfd5`). All checks went green, including the bundle validation, which ran on the raw, enriched and lookup code for the first time. Benny squash-merged it (`b240e702`), and I confirmed that the tree on main equalled the pull request head.

### Why

One new pull request from the branch that already held everything was the shortest safe route. Re-creating two pull requests would have needed an extra branch and bought nothing, since the content had already been reviewed.

### What worked

Verifying by tree comparison, not by branch name or merge state. After a squash no branch is an ancestor of main, so `git diff --quiet <a> <b>` between trees is the only check that means anything. The builder stopped before committing when a guard failed, with the merge staged and a clear description of how to resume or abort. Resuming it with a message kept its context.

### What didn't work

My brief contained a guard that could not hold: "`git diff <pre-merge head> -- .` must be EMPTY for the whole tree". I had assumed the branch was based on the current main. I had read main's head from a CI log line (`Merge <head> into <main head>`) and taken it for the branch base. The real merge base was three commits older, and main had since taken an unrelated pull request from a colleague. The guard returned 103 changed files, all from that unrelated pull request, and the builder stopped as instructed. The content was right; the guard was wrong. That cost one round trip.

I also wrote "14 missing files plus the workflow file". The builder counted 13 plus the workflow file.

My brief said a seed script for the metadata database "must be run per environment". The builder read the script header: it is run once in dev, and a metadata copy pipeline carries the rows to test and prod. The pull request text followed the file, not my brief.

### What I learned

Two guards hold for a merge of main into a feature branch: the conflicted file equals the chosen side (`git diff --cached <pre-merge head> -- <file>` is empty), and the staged diff against main lists only the branch's own files. "Tree equals the pre-merge head" holds only when main has not moved, which `git merge-base` answers in one command.

`git merge-tree` reporting a single conflict says nothing about how far main has moved.

### What was tricky

The order of events on GitHub: the middle pull request was squashed into the bottom branch after the bottom one had already been squashed to main, so the bottom branch then held landing plus raw and enriched, and the middle branch held all three. Working out which branch was the complete one took a tree comparison per branch.

### What warrants review

The new pull request's diff against main: 14 paths, all belonging to the integration. One of them is a shared notebook for delete detection that every source uses; it now reads the snapshot with the object's own source format, with parquet as default. That default is what protects the existing sources.

### Future work

Stacked pull requests must be retargeted to main before they are squashed: merge the bottom one, retarget the next, merge, and so on. That order also makes CI run on each layer.

## Step 3: Clean up, then investigate and postpone the release

**Author:** main

### Prompt Context

**Speaker:** Benny
**Verbatim prompt:** `ja ryd op. Og så skal vi have released til test prod, men undgå at Release Databricks kørerpå dev, da anden udvikler er i gang`
**Interpretation:** Remove the merged branches and worktrees. Then prepare a release to test and prod that does not deploy to dev, because a colleague has a feature branch deployed there.
**Inferred intent:** Ship the integration without disturbing a colleague's work in the shared dev environment.

### What I did

Cleanup: before deleting, I checked each branch head against the merged pull request heads and compared trees against main, then unlocked and removed two agent worktrees with `git worktree remove` (no force), deleted three local branches with `git branch -D`, and deleted the three remote branches.

Release: I read the release workflow. It has no inputs. The dev job always runs; the test and prod jobs run only when the branch name contains `release`. The dev environment has no approval gate, so a dev deployment cannot be rejected mid-run; test and prod have required reviewers. The latest dev deployment came from a colleague's feature branch earlier the same day, so a release run would have overwritten it.

I listed what the release would carry besides this integration, with `git log <last release commit>..origin/main --first-parent`: a colleague's large pull request for another project, with two new jobs, and the change to the shared delete detection notebook. I also noted that the new job's prod schedule is unpaused while dev and test are paused, so the metadata rows must be in prod before the first scheduled run.

I gave Benny two ways to skip dev: a pull request that adds a skip input to the release workflow, or a one-off commit on the release branch that disables the dev job. He chose to wait until the next day. I wrote the state and the open choices to the project status file and committed it.

### Why

Release is Benny's to run. My part was to find out what a release would do before he pressed the button: what else rides along, and what breaks if the order is wrong.

### What worked

Reading the workflow file and the environment protection rules (`gh api repos/<owner>/<repo>/environments/<env>`) answered "can dev be skipped" with facts instead of a guess. Comparing against the commit of the last release branch showed the unrelated content that would go to prod with it.

### What didn't work

Nothing failed in this step. The first attempt to read the workflow guessed a file name that did not exist; listing `.github/workflows/` gave the right one.

### What I learned

A release workflow where dev is unconditional and ungated makes every release a dev deployment. In a shared dev environment that overwrites whoever deployed last. The same thing had happened to another colleague's branch four days earlier.

### What was tricky

`git stash list` printed the same stashes inside both worktrees and looked like leftover work. Stashes are shared across worktrees of one repository; they belonged to old, unrelated branches.

### What warrants review

Whether the colleague's pull request is ready for prod, since it rides along with the next release whatever is decided about dev.

### Future work

Decide how to skip dev (workflow input or one-off commit), then: release branch from main, bundle release, metadata release, and a lookup that confirms the metadata rows in test and prod before the first scheduled prod run. A run on a second day, to see that unchanged rows get no new versions, is still untested.
