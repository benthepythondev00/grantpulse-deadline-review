# GrantPulse deadline change review

Offline CLI for grant coordinators. It compares two saved [GrantPulse](https://grants.listingrail.com) CSV exports by `opportunity_id` and produces a review table of closing-date changes, notice changes, new or absent rows, and missing dates. The source exports are never modified, and no network request is made.

Use this to answer one question before a weekly meeting: **which notices need someone to check the official source today?**

## Quick start

Run the fictional example with Python 3.10 or later, standard library only:

```sh
python3 compare_grantpulse.py \
  --previous examples/grants-before.csv \
  --current examples/grants-after.csv \
  --output examples/deadline-review-quickstart.csv \
  --allow-example-links
```

This writes the review to a new file, `examples/deadline-review-quickstart.csv`, which matches the bundled expected output `examples/deadline-review.csv`. The script never overwrites an existing file, so rerunning this exact command exits with `File exists`. Pass a new `--output` filename for each run, or remove your generated copy first.

Or run the offline tests:

```sh
python3 -m unittest -q test_compare_grantpulse
```

The bundled example is entirely fictional. The `example.org` links are placeholders, which is why the demo needs `--allow-example-links`. Real comparisons omit that flag and require an official `https://www.grants.gov/search-results-detail/<opportunity_id>` link whose final segment matches the ID.

## Getting the two exports

1. Open [GrantPulse](https://grants.listingrail.com) and save a CSV export for a filter you will compare again later. The public CSV sample is available at `https://grants.listingrail.com/api/grants/export.csv` and returns up to 25 rows without a key.
2. Record the filter, export time, row count, and whether the export was limited by the 25-row sample or by a `limit` value. Save the file without editing it.
3. Wait for the next refresh, then save the same filter again with a new filename.
4. Compare the two files with a fresh output filename:

```sh
python3 compare_grantpulse.py \
  --previous 2026-12-18-sbir.csv \
  --current 2026-12-25-sbir.csv \
  --output 2026-12-25-sbir-review.csv
```

If either export may be incomplete, add `--previous-limited` or `--current-limited`. A 25-row export is also treated as possibly limited automatically. Absence from a limited export never means a notice was cancelled.

## What the output means

The result is a UTF-8 CSV with these columns, ready to import into Airtable:

| Column | Purpose |
| --- | --- |
| `Key` | `opportunity_id`, kept as text so it remains the join key |
| `Title` | Current title, or the last known title for an absent row |
| `Source` | Official notice URL from the export |
| `Review` | `Check` or `No change` |
| `Change` | `Earlier date`, `Later date`, `Same date`, `Title changed`, `Link changed`, `Absent from current export`, `Only in current export`, or `Date unavailable`. Multiple values are joined with ` / `. |
| `Previous close date` | Exact `YYYY-MM-DD` from the previous export, or blank when unknown |
| `Current close date` | Exact `YYYY-MM-DD` from the current export, or blank when unknown |
| `Next step` | Plain instruction for the coordinator |
| `Owner` | Blank on every run; assign a person in Airtable |
| `Verified on` | Blank on every run; fill after checking the official notice |
| `Verification note` | Blank on every run; record the amendment, time zone, or reason |

The script rejects malformed input instead of guessing: duplicate `opportunity_id` values, empty snapshots, missing required columns, wrong column counts, non-numeric IDs, invalid dates, and links that do not match the ID. Cells that begin with `=`, `+`, `-`, or `@` are prefixed with a single quote so spreadsheet software does not execute them. Line breaks and repeated whitespace are collapsed.

Three important limits are intentional:

- **Absent is not cancelled.** A row missing from the current export may be outside the filter, beyond a row limit, or removed from the feed. The tool reports `Absent from current export` and never claims a cancellation. Check export scope first, then the official notice.
- **Unknown dates stay unknown.** An empty date is reported as `Date unavailable`, not as a deadline change or removal.
- **A category tag is not eligibility.** The export's `eligibility_tags` field is not proof that a specific program accepts your applicant. Verify the official notice.

## Airtable import and review workflow

Airtable can import the review CSV directly. This is a local, copyable workflow; no Airtable base is required by the script.

1. In Airtable, create a new private base and table named `Deadline review`.
2. Use **Import data** in the table's add-field menu and choose the generated review CSV. Keep the first row as headers.
3. Set field types:
   - `Key`: Single line text
   - `Title`: Single line text
   - `Source`: URL
   - `Review`: Single select with `Check` and `No change`
   - `Change`: Single line text (supports combined values)
   - `Previous close date` and `Current close date`: Date, ISO format
   - `Next step`: Long text
   - `Owner`: Single line text for a portable base, or a User field if your team shares the base
   - `Verified on`: Date
   - `Verification note`: Long text
4. Create views:
   - `Needs verification`: `Review` is `Check` and `Verified on` is empty
   - `Earlier dates`: `Change` contains `Earlier date`
   - `Coverage exceptions`: `Change` contains `Absent from current export`, `Only in current export`, or `Date unavailable`
   - `My queue`: `Owner` is your name and `Verified on` is empty
5. For each row in `Needs verification`, assign an `Owner`. Open `Source` and check the official notice, amendments, exact closing time, and time zone. Do not use a demo link or a category tag as a deadline. Enter `Verified on` and a short `Verification note`; then update the internal calendar or plan if needed.
6. For `Absent from current export` and `Only in current export`, confirm the previous and current exports used the same filter and row limit before treating the difference as real. For `Absent from current export`, visit the official notice before removing anything from a plan.

Each run writes a new file with blank `Owner`, `Verified on`, and `Verification note` columns. It does not carry assignments forward or sync with Airtable. If you run this weekly, keep a separate Airtable table keyed by `Key` for assignments and recurring verification notes, or update the same review table after importing.

### Worked fictional example

For the bundled example, after importing `examples/deadline-review.csv`:

| Key | Change | Owner | Verification note example | Next step |
| --- | --- | --- | --- | --- |
| 900101 | Earlier date | Dana | Checked example.org notice; amendment moved close to 2027-04-10 5:00 p.m. ET | Update internal calendar |
| 900104 | Same date / Title changed | Dana | Notice title changed; deadline unchanged | Update tracker title after checking notice |
| 900105 | Absent from current export | Sam | Current export hit the 25-row sample limit; re-exported complete set, notice still open | Keep in plan; no cancellation |
| 900106 | Date unavailable | Sam | Official notice lists a deadline in a PDF amendment; entered verified date in internal tracker | Follow up with program office |
| 900107 | Only in current export | Sam | Previous export was filtered differently; confirmed notice and added baseline | Add to tracker |

The notes above are illustrative. The sample CSV intentionally leaves `Owner`, `Verified on`, and `Verification note` blank.

## Input rules

Required columns: `opportunity_id`, `title`, `close_date`, `official_url`. Full GrantPulse exports contain additional columns and work as-is. `open_date` is also validated when present.

- `opportunity_id`: digits only, unique in each file.
- `title`: non-empty; used to detect feed title changes.
- `close_date`: empty or exact `YYYY-MM-DD`.
- `official_url`: `https://www.grants.gov/search-results-detail/<opportunity_id>` or `https://grants.gov/search-results-detail/<opportunity_id>`, without credentials, query parameters, fragments, or custom ports. For the bundled fictional example only, `--allow-example-links` accepts `https://example.org/demo/<opportunity_id>`.
- Output files must not already exist, so a previous review is never overwritten.

## Limits

This is a local comparison and review helper, not an alerts service, calendar, Airtable sync, or eligibility decision tool. It does not fetch Grants.gov, check amendments automatically, or prove that a grant is open, cancelled, or eligible. No Airtable Universe base is published; the CSV is a clean import for your own private base.
