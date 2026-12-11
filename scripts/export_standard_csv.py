"""Export the scraper's native snapshot to JERCO schedule CSV v1."""
import argparse
import csv
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile

SOURCE = "livesportsontv"
COLUMNS = (
    "schema_version source source_event_id title sport competition home away venue "
    "start_utc end_utc date_wita time_wita end_date_wita end_time_wita channels "
    "is_live live_status_raw event_url source_status verification_status verified_at_utc"
).split()
WITA = timezone(timedelta(hours=8))


def instant(value):
    if not value:
        return None
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.utcoffset() is None:
        raise ValueError(f"timestamp requires UTC offset: {value!r}")
    return parsed.astimezone(timezone.utc)


def iso(value):
    return value.isoformat().replace("+00:00", "Z") if value else ""


def records(source_file):
    with source_file.open(encoding="utf-8-sig") as stream:
        fixtures = json.load(stream)["fixtures"]
    if not isinstance(fixtures, list):
        raise ValueError("fixtures must be a list")
    return fixtures


def normalize(r):
    channels = []
    for channel in r.get("channels") or []:
        if isinstance(channel, str):
            label = channel
        else:
            label = channel.get("displayName") or channel.get("name") or ""
            if label and channel.get("countryCode") and not label.startswith("["):
                label = f"[{channel['countryCode']}] {label}"
        if label:
            channels.append(label)
    return dict(title=r["title"], sport=r.get("sport"), competition=r.get("league"),
                home=r.get("homeTeam"), away=r.get("awayTeam"), venue=r.get("venue"),
                source_event_id=r.get("sourceKey"), start_utc=r["startAtUtc"], end_utc=r.get("endAtUtc"),
                channels=" | ".join(channels), live_status=r.get("status"), event_url=r.get("sourceUrl"),
                verified_at_utc=r.get("scrapedAt"))


def export(source_file, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with NamedTemporaryFile("w", encoding="utf-8", newline="", delete=False,
                                dir=destination.parent) as output:
            temp = Path(output.name)
            writer = csv.DictWriter(output, fieldnames=COLUMNS)
            writer.writeheader()
            count = 0
            for count, native in enumerate(records(source_file), 1):
                try:
                    row = normalize(native)
                    start = instant(row["start_utc"])
                    end = instant(row.get("end_utc"))
                    if not str(row.get("title") or "").strip() or start is None:
                        raise ValueError("missing title or start")
                    if end and end <= start:
                        raise ValueError("end must follow start")
                    local = start.astimezone(WITA)
                    local_end = end.astimezone(WITA) if end else None
                    status = str(row.pop("live_status", "") or "").strip()
                    flag = {"true": "true", "live": "true", "false": "false"}.get(status.lower(), "")
                    row.update(is_live=flag, live_status_raw=status)
                    row.update(schema_version="1", source=SOURCE, start_utc=iso(start),
                               end_utc=iso(end), date_wita=local.date().isoformat(),
                               time_wita=local.strftime("%H:%M"),
                               end_date_wita=local_end.date().isoformat() if local_end else "",
                               end_time_wita=local_end.strftime("%H:%M") if local_end else "",
                               verified_at_utc=iso(instant(row.get("verified_at_utc"))))
                    writer.writerow(row)
                except (ValueError, TypeError, KeyError) as error:
                    raise ValueError(f"{source_file}, record {count}: {error}") from error
            if count == 0:
                raise ValueError("empty input snapshot")
        os.replace(temp, destination)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
    return count


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--output", type=Path, default=Path("standard/results.csv"))
    args = parser.parse_args()
    print(f"{SOURCE}: {export(args.input, args.output)} records -> {args.output}")
