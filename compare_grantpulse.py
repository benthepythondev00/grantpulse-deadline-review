"""Compare two saved GrantPulse CSV exports and flag deadline changes for review.

Local and offline: reads the two CSV files, never calls a website or changes the inputs.
"""

import argparse
import csv
from datetime import date
from pathlib import Path
import re
from urllib.parse import urlsplit

REQUIRED_FIELDS = ("opportunity_id", "title", "close_date", "official_url")
OUTPUT_FIELDS = (
    "Key",
    "Title",
    "Source",
    "Review",
    "Change",
    "Previous close date",
    "Current close date",
    "Next step",
    "Owner",
    "Verified on",
    "Verification note",
)
DATE_PATTERN = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
ID_PATTERN = re.compile(r"[0-9]+")
GRANTS_HOSTS = {"www.grants.gov", "grants.gov"}
EXAMPLE_PATTERN = re.compile(r"/demo/([0-9]+)")


def validate_date(value, field, path, grant_id):
    if value == "":
        return ""
    if not DATE_PATTERN.fullmatch(value):
        raise ValueError(f"{path.name}: {field} for {grant_id} must use YYYY-MM-DD or be empty")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"{path.name}: {field} for {grant_id} is not a real calendar date") from exc
    if parsed.isoformat() != value:
        raise ValueError(f"{path.name}: {field} for {grant_id} must use exact YYYY-MM-DD")
    return value


def validate_url(value, grant_id, path, allow_example_links):
    if not isinstance(value, str) or not value or any(ord(c) < 33 or c.isspace() for c in value):
        raise ValueError(f"{path.name}: official_url for {grant_id} must be a complete public URL")
    url = urlsplit(value)
    if (
        url.scheme != "https"
        or not url.hostname
        or url.username
        or url.password
        or url.port
        or url.query
        or url.fragment
    ):
        raise ValueError(
            f"{path.name}: official_url for {grant_id} must be https without credentials, "
            "query parameters, fragments or a custom port"
        )
    if url.hostname in GRANTS_HOSTS and url.path == f"/search-results-detail/{grant_id}":
        return value
    if allow_example_links and url.hostname == "example.org":
        match = EXAMPLE_PATTERN.fullmatch(url.path)
        if match and match.group(1) == grant_id:
            return value
    raise ValueError(
        f"{path.name}: official_url for {grant_id} must be "
        f"https://www.grants.gov/search-results-detail/{grant_id} "
        "(or https://example.org/demo/<id> with --allow-example-links)"
    )


def read_snapshot(path, allow_example_links=False):
    rows = {}
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        headers = reader.fieldnames
        if not headers:
            raise ValueError(f"{path.name}: missing CSV header row")
        if any(not header or not header.strip() for header in headers):
            raise ValueError(f"{path.name}: blank column name in CSV header")
        if len(set(headers)) != len(headers):
            raise ValueError(f"{path.name}: duplicate column name in CSV header")
        missing = [field for field in REQUIRED_FIELDS if field not in headers]
        if missing:
            raise ValueError(f"{path.name}: missing required column(s): {', '.join(missing)}")
        for line, raw in enumerate(reader, start=2):
            if None in raw or any(value is None for value in raw.values()):
                raise ValueError(f"{path.name}: line {line} has the wrong number of columns")
            row = {key: value.strip() for key, value in raw.items()}
            grant_id = row["opportunity_id"]
            if not grant_id or not ID_PATTERN.fullmatch(grant_id):
                raise ValueError(f"{path.name}: line {line} needs a numeric opportunity_id")
            if grant_id in rows:
                raise ValueError(f"{path.name}: duplicate opportunity_id {grant_id}")
            if not row["title"]:
                raise ValueError(f"{path.name}: title for {grant_id} is empty")
            row["official_url"] = validate_url(
                row["official_url"], grant_id, path, allow_example_links
            )
            row["close_date"] = validate_date(row["close_date"], "close_date", path, grant_id)
            if "open_date" in row:
                validate_date(row["open_date"], "open_date", path, grant_id)
            rows[grant_id] = row
    if not rows:
        raise ValueError(f"{path.name}: an empty snapshot cannot establish a change")
    return rows


def next_step_for_date():
    return (
        "Verify the exact close date, time and time zone on the official notice and any "
        "amendment before updating a calendar or plan."
    )


def grant_delta(previous, current):
    old_date = previous["close_date"]
    new_date = current["close_date"]
    changes = []
    needs_check = False
    date_review = False
    if not old_date or not new_date:
        changes.append("Date unavailable")
        needs_check = True
        date_review = True
    elif old_date != new_date:
        changes.append("Earlier date" if new_date < old_date else "Later date")
        needs_check = True
        date_review = True
    else:
        changes.append("Same date")
    if previous["title"] != current["title"]:
        changes.append("Title changed")
        needs_check = True
    if previous["official_url"] != current["official_url"]:
        changes.append("Link changed")
        needs_check = True
    if not needs_check:
        return "No change", " / ".join(changes), old_date, new_date, (
            "No tracked change. Keep routine review."
        )
    if date_review:
        step = next_step_for_date()
    else:
        step = (
            "Open the official notice and confirm the title and link change before "
            "updating records."
        )
    return "Check", " / ".join(changes), old_date, new_date, step


def compare_snapshots(old, new, previous_limited=False, current_limited=False):
    previous_coverage = previous_limited or len(old) == 25
    current_coverage = current_limited or len(new) == 25
    rows = []
    for grant_id in sorted(set(old) | set(new), key=int):
        a = old.get(grant_id)
        b = new.get(grant_id)
        if a and not b:
            step = (
                "Check the export scope and row limit, then the official notice. "
                "Absence from an export is not a cancellation."
            )
            if current_coverage:
                step += (
                    " The current export has 25 rows (the free sample cap) or was marked "
                    "limited; re-export the same filter or full set before concluding."
                )
            review, change, old_date, new_date = (
                "Check",
                "Absent from current export",
                a["close_date"],
                "",
            )
            title, link = a["title"], a["official_url"]
        elif b and not a:
            step = (
                "Confirm the previous export used the same filter and scope, then verify "
                "the notice and set a baseline."
            )
            if previous_coverage:
                step += (
                    " The previous export has 25 rows (the free sample cap) or was marked "
                    "limited; confirm it covered this row before treating the notice as new."
                )
            review, change, old_date, new_date = (
                "Check",
                "Only in current export",
                "",
                b["close_date"],
            )
            title, link = b["title"], b["official_url"]
        else:
            review, change, old_date, new_date, step = grant_delta(a, b)
            title, link = b["title"], b["official_url"]
        rows.append(
            dict(
                zip(
                    OUTPUT_FIELDS,
                    (
                        grant_id,
                        title,
                        link,
                        review,
                        change,
                        old_date,
                        new_date,
                        step,
                        "",
                        "",
                        "",
                    ),
                )
            )
        )
    return rows


def compare(
    previous_path,
    current_path,
    allow_example_links=False,
    previous_limited=False,
    current_limited=False,
):
    old = read_snapshot(Path(previous_path), allow_example_links)
    new = read_snapshot(Path(current_path), allow_example_links)
    return compare_snapshots(old, new, previous_limited, current_limited)


def safe_cell(value):
    # Spreadsheet programs execute cells that start with a formula trigger.
    text = " ".join(str(value).split())
    if text.startswith(("=", "+", "-", "@")):
        return "'" + text
    return text


def write_rows(rows, output_path):
    output_path = Path(output_path)
    with output_path.open("x", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=OUTPUT_FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows({key: safe_cell(value) for key, value in row.items()} for row in rows)


def run(
    previous_path,
    current_path,
    output_path,
    allow_example_links=False,
    previous_limited=False,
    current_limited=False,
):
    rows = compare(
        previous_path,
        current_path,
        allow_example_links=allow_example_links,
        previous_limited=previous_limited,
        current_limited=current_limited,
    )
    write_rows(rows, output_path)
    return rows


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--previous", required=True, type=Path, help="Earlier GrantPulse CSV export")
    parser.add_argument("--current", required=True, type=Path, help="Newer GrantPulse CSV export")
    parser.add_argument("--output", required=True, type=Path, help="New review CSV path (must not exist)")
    parser.add_argument(
        "--allow-example-links",
        action="store_true",
        help="Accept https://example.org/demo/<id> links used only in the fictional example",
    )
    parser.add_argument(
        "--previous-limited",
        action="store_true",
        help="Mark the previous export as possibly incomplete (filter or row limit)",
    )
    parser.add_argument(
        "--current-limited",
        action="store_true",
        help="Mark the current export as possibly incomplete (filter or row limit)",
    )
    args = parser.parse_args(argv)
    try:
        old = read_snapshot(args.previous, args.allow_example_links)
        new = read_snapshot(args.current, args.allow_example_links)
        if len(old) == 25 and not args.previous_limited:
            print(
                f"Note: {args.previous.name} has 25 rows, the GrantPulse free export cap. "
                "Use --previous-limited if the export may be incomplete."
            )
        if len(new) == 25 and not args.current_limited:
            print(
                f"Note: {args.current.name} has 25 rows, the GrantPulse free export cap. "
                "Use --current-limited if the export may be incomplete."
            )
        rows = compare_snapshots(
            old,
            new,
            previous_limited=args.previous_limited,
            current_limited=args.current_limited,
        )
        write_rows(rows, args.output)
        checks = sum(row["Review"] == "Check" for row in rows)
        print(
            f"Wrote {len(rows)} review rows to {args.output} "
            f"(Check: {checks}, No change: {len(rows) - checks}). "
            "Source snapshots unchanged."
        )
    except (OSError, ValueError, csv.Error) as exc:
        parser.exit(2, f"error: {exc}\n")


if __name__ == "__main__":
    main()
