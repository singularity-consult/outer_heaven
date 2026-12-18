# Snowflake SQL

- **Identifiers (the #1 gotcha):** unquoted identifiers fold to UPPERCASE; `"col"` is case-sensitive and stored exactly as written. `SELECT MyCol` resolves to `MYCOL`, but `"MyCol"` is a different column. Keep identifiers lowercase and unquoted, or be consistent with quotes everywhere.
- **Row limit:** `LIMIT n` (also `FETCH`).
- **Window-function filter:** `QUALIFY` is supported, e.g. `QUALIFY ROW_NUMBER() OVER (PARTITION BY id ORDER BY ts DESC) = 1`.
- **String aggregation:** `LISTAGG(col, ',') WITHIN GROUP (ORDER BY ...)`.
- **Null:** `COALESCE`, `NVL`, `IFNULL`, `NVL2`, `ZEROIFNULL`.
- **Dates:** `CURRENT_DATE`, `DATEADD(day, n, col)`, `DATEDIFF(day, start, end)` is **unit first, start before end**, `DATE_TRUNC('day', col)`.
- **Semi-structured:** `VARIANT` / `OBJECT` / `ARRAY`; access with `col:path.field`, cast with `col:path::string`; expand with `LATERAL FLATTEN(input => col)`.
- **Upsert:** `MERGE` is supported. Time Travel: `AT (OFFSET => -60)` or `BEFORE (STATEMENT => '<id>')`.
- **Trap:** `DATEDIFF(unit, start, end)` is the opposite argument order from Databricks `datediff(end, start)`.
- **Live definition:** `SELECT GET_DDL('VIEW', 'db.schema.view')`. Pass `TRUE` as third argument to get the fully qualified name of the object itself. Names referenced inside the view stay as written.
- **Old view definitions are not kept.** Time Travel covers table data, not view text. Recover an overwritten view from the `CREATE` statement in `SNOWFLAKE.ACCOUNT_USAGE.QUERY_HISTORY` (filter on `QUERY_TEXT ILIKE`; needs access to that database, and new queries show up with a delay). The history covers the whole account, so confirm that the statement is the right one by comparing its output with an earlier measurement.
- **Replacing a view drops its grants.** Use `CREATE OR REPLACE VIEW ... COPY GRANTS AS ...` so that report users keep access. `GET_DDL` leaves `COPY GRANTS` out of its output even when the view was created with it, so add it yourself.
- **Compare two results:** `COUNT(*)` together with `HASH_AGG(*)` gives one fingerprint per result. Row order does not matter, column order does. Use `EXCEPT` in both directions to find the rows that differ.
