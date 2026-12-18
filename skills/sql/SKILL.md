---
name: sql
description: SQL conventions and dialect guidance for Benny's three dialects: Databricks SQL (Spark), Snowflake SQL, and T-SQL (SQL Server). Use this whenever you read or write SQL. Also covers replacing a deployed view or procedure safely, and writing check queries that compare two versions. Shared style lives here; dialect-specific syntax and gotchas live in references/{databricks,snowflake,tsql}.md, loaded on demand. Writing one dialect's syntax in another is the main failure this prevents.
---

# sql

Benny works across three SQL dialects. Their syntax diverges in ways that cause silent or hard errors if you write one dialect's syntax in another. This skill holds the shared style; the dialect-specific syntax and traps live in the reference files, which you read once you know which dialect you are in.

## Which dialect, and where its detail lives

- **Databricks SQL (Spark SQL)**: Lakehouse, notebook, and Unity Catalog work. See `references/databricks.md`.
- **Snowflake SQL**: Snowflake warehouse work. See `references/snowflake.md`.
- **T-SQL (SQL Server)**: ADF, stored procedures, meta-databases. See `references/tsql.md`.

Read the relevant reference file before writing more than trivial SQL in that dialect. Do not assume a function exists in one dialect because it exists in another. `QUALIFY`, `TOP`, `LISTAGG`, and `STRING_AGG` all differ.

## Shared style (all dialects)

- **Keywords in UPPERCASE**: `SELECT`, `FROM`, `WHERE`, `JOIN`, `GROUP BY`.
- **CTEs over nested subqueries.** A `WITH` chain reads top to bottom; nested subqueries read inside out. Prefer the former.
- **Explicit column lists. No `SELECT *`** in anything that ships. Name the columns so the shape is stable and reviewable.
- One clause per line for non-trivial queries; indent each clause body. Readability over compactness.

## Replacing a deployed view or procedure

`CREATE OR REPLACE` silently undoes any change made since the copy you built on. A stored DDL export is a snapshot, not a basis.

1. **Build on the live definition**, fetched from the target environment the same day. Dev and prod each get their own fetch. Diff the new version against it: only the intended lines may differ.
2. **Run a baseline before the deploy.** Compare the unchanged `SELECT` with the deployed object, in both directions (`EXCEPT` each way, plus row counts, because `EXCEPT` ignores duplicates). Any difference that is not explained means the basis is wrong: stop and fetch the definition again.
3. **Make the check independent of the deploy.** Embed both the old and the new `SELECT` in the check query and compare those. A check that only reads the deployed object measures the change against itself when it runs after the deploy.
4. **After the deploy**, compare the deployed object with the new `SELECT`. Expect no difference.

Write the stop rule and the expected numbers next to each check query, and say which numbers were measured and in which environment.

## Check queries that mislead

- **An `INNER JOIN` hides the rows you are looking for.** When the question is "why is X missing?", start from X and use `LEFT JOIN`. An inner join to an optional parent drops every row without a parent, and that looks like missing data.
- **Ties in a window function look like changes.** `ROW_NUMBER()` with an `ORDER BY` that does not decide a single row can pick a different row on each run, so two runs of the same query differ. In new code, add a unique column as the last sort key. When comparing existing code, compare keys and stable columns separately from the columns that depend on the tie.

## Cross-dialect traps (the short list)

| Need | Databricks | Snowflake | T-SQL |
| --- | --- | --- | --- |
| Limit rows | `LIMIT n` | `LIMIT n` | `TOP (n)` or `OFFSET..FETCH` |
| Filter window func | `QUALIFY` | `QUALIFY` | no `QUALIFY`: CTE + `WHERE` on `ROW_NUMBER()` |
| String aggregate | `concat_ws` + `collect_list` | `LISTAGG` | `STRING_AGG` |
| Null fallback | `coalesce` / `nvl` | `COALESCE` / `NVL` / `IFNULL` | `COALESCE` / `ISNULL` |
| Identifier quote | `` `col` `` | `"col"` | `[col]` |

Full detail for each dialect, including the date-function argument-order traps, is in its reference file.
