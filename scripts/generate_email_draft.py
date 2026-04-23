#!/usr/bin/env python3

from __future__ import annotations

import argparse
import html
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path
from urllib.request import Request, urlopen
from uuid import uuid4


DATE_RE = re.compile(r"^\d{2} [A-Z][a-z]{2} \d{4}$")
LINK_RE = re.compile(r"^\[(?P<label>.+?)\]\((?P<url>.+?)\)$")
TAG_RE = re.compile(r"<[^>]+>")

APPLE_SECURITY_RELEASES_URL = "https://support.apple.com/en-us/100100"

DEFAULT_UPDATE_URLS = {
    "ios": "https://support.apple.com/en-us/118575",
    "ipados": "https://support.apple.com/en-us/118575",
    "macos": "https://support.apple.com/en-us/108382",
    "safari": "https://support.apple.com/en-us/108382",
    "watchos": "https://support.apple.com/en-us/108926",
    "tvos": "https://support.apple.com/en-us/108414",
    "visionos": "https://support.apple.com/en-us/118481",
}

TIMEZONE_OFFSETS = {
    "UTC": 0,
    "CET": 1,
    "CEST": 2,
}

DEFAULT_FETCH_HEADERS = {
    "User-Agent": "apple-security-announcements-generator/1.0",
}


def is_macos_entry(entry: dict) -> bool:
    product = entry.get("product", "").lower()
    return "macos" in product or "safari" in product


def entry_sort_key(entry: dict) -> tuple[int, int, str]:
    product = entry.get("product", "").lower()
    primary_group = 0 if is_macos_entry(entry) else 1
    if "macos" in product:
        secondary_group = 0
    elif "safari" in product:
        secondary_group = 1
    else:
        secondary_group = 2
    return (primary_group, secondary_group, entry.get("product", ""))


def sort_entries(entries: list[dict]) -> list[dict]:
    return sorted(entries, key=entry_sort_key)


def summarize_entry(entry: dict) -> str:
    product = entry.get("product", "Unknown product")
    affected = entry.get("affected_versions", "Review internal inventory to identify impacted versions.")
    fixed = entry.get("fixed_versions", "TBD")
    return f"- {product}: affected {affected}; update to {fixed}."


def procedure_entry(entry: dict) -> str:
    product = entry.get("product", "Unknown product")
    procedure = entry.get("update_procedure", "Follow the Apple update instructions for this product.")
    update_url = entry.get("update_url")
    if update_url:
        return f"- {product}: {procedure} More info: {update_url}"
    return f"- {product}: {procedure}"


def render_macos_versions(entry: dict) -> list[str]:
    affected = entry.get("affected_versions", "")
    fixed = entry.get("fixed_versions", "")

    version_pairs = [
        ("Tahoe", r"macOS Tahoe\s+([0-9][0-9.]+)"),
        ("Sequoia", r"macOS Sequoia\s+([0-9][0-9.]+)"),
        ("Sonoma", r"macOS Sonoma\s+([0-9][0-9.]+)"),
        ("Ventura", r"macOS Ventura\s+([0-9][0-9.]+)"),
        ("Monterey", r"macOS Monterey\s+([0-9][0-9.]+)"),
        ("Big Sur", r"macOS Big Sur\s+([0-9][0-9.]+)"),
    ]

    lines: list[str] = []
    for name, pattern in version_pairs:
        match = re.search(pattern, fixed)
        if not match:
            continue
        target_version = match.group(1)
        lines.append(f"- macOS {name}: update to {target_version}.")

    if lines:
        return lines

    fallback_affected = affected or "Review internal inventory to identify impacted versions."
    fallback_fixed = fixed or "TBD"
    return [f"- macOS: affected {fallback_affected}; update to {fallback_fixed}."]


def load_text(path: str | None) -> str:
    if path:
        return Path(path).read_text(encoding="utf-8")
    return sys.stdin.read()


def load_json(path: str) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_output(text: str, output: str | None) -> None:
    if output:
        Path(output).write_text(text, encoding="utf-8")
    else:
        print(text)


def escape_ics_text(value: str) -> str:
    return value.replace("\\", "\\\\").replace(";", r"\;").replace(",", r"\,").replace("\n", r"\n")


def parse_deadline(deadline: str) -> datetime | None:
    match = re.match(r"^(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2})(?: ([A-Z]+))?$", deadline.strip())
    if not match:
        return None

    date_part, time_part, zone_name = match.groups()
    naive = datetime.strptime(f"{date_part} {time_part}", "%Y-%m-%d %H:%M")
    if not zone_name:
        return naive

    offset_hours = TIMEZONE_OFFSETS.get(zone_name)
    if offset_hours is None:
        return naive

    return naive.replace(tzinfo=timezone(timedelta(hours=offset_hours)))


def format_ics_datetime(value: datetime) -> str:
    if value.tzinfo is None:
        return value.strftime("%Y%m%dT%H%M%S")
    return value.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def parse_human_date(value: str) -> datetime | None:
    for fmt in ("%Y-%m-%d", "%d %b %Y", "%B %d, %Y"):
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue
    return None


def to_iso_date(value: str | None) -> str | None:
    if not value:
        return None
    parsed = parse_human_date(value)
    if parsed is None:
        return value
    return parsed.strftime("%Y-%m-%d")


def render_ics(data: dict) -> str | None:
    deadline = data.get("deadline")
    if not deadline:
        return None

    deadline_dt = parse_deadline(deadline)
    if deadline_dt is None:
        return None

    start_dt = deadline_dt - timedelta(minutes=30)
    now_utc = datetime.now(timezone.utc)
    subject = f"Apple Security Update Deadline - {data.get('release_date', 'TBD')}"
    description_lines = [
        "Complete the required Apple security updates before this deadline.",
    ]

    source_url = data.get("source_url")
    if source_url:
        description_lines.append(f"Reference: {source_url}")

    support_contact = data.get("support_contact")
    if support_contact:
        description_lines.append(f"Support: {support_contact}")

    description = "\n".join(description_lines)
    uid = f"{uuid4()}@apple-security-announcements"

    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Apple Security Announcements//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "BEGIN:VEVENT",
        f"UID:{uid}",
        f"DTSTAMP:{format_ics_datetime(now_utc)}",
        f"DTSTART:{format_ics_datetime(start_dt)}",
        f"DTEND:{format_ics_datetime(deadline_dt)}",
        f"SUMMARY:{escape_ics_text(subject)}",
        f"DESCRIPTION:{escape_ics_text(description)}",
    ]

    if source_url:
        lines.append(f"URL:{source_url}")

    lines.extend([
        "END:VEVENT",
        "END:VCALENDAR",
    ])
    return "\r\n".join(lines) + "\r\n"


def fetch_url(url: str) -> str:
    request = Request(url, headers=DEFAULT_FETCH_HEADERS)
    with urlopen(request) as response:
        return response.read().decode("utf-8", "ignore")


def strip_html(fragment: str) -> str:
    text = html.unescape(fragment)
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"</p>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"</tr>", "\n", text, flags=re.IGNORECASE)
    text = TAG_RE.sub("", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def parse_html_table_entries(page_html: str) -> list[dict]:
    rows = re.findall(r"<tr[^>]*>(.*?)</tr>", page_html, flags=re.DOTALL | re.IGNORECASE)
    entries: list[dict] = []

    for row in rows:
        cells = re.findall(r"<td[^>]*>(.*?)</td>", row, flags=re.DOTALL | re.IGNORECASE)
        if len(cells) < 3:
            continue

        first_cell = cells[0]
        second_cell = cells[1]
        third_cell = cells[2]
        title_match = re.search(r'<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', first_cell, flags=re.DOTALL | re.IGNORECASE)

        if title_match:
            reference_url = absolutize_url(html.unescape(title_match.group(1).strip()))
            title = strip_html(title_match.group(2))
        else:
            reference_url = None
            title = strip_html(first_cell)

        available_for = strip_html(second_cell)
        release_date = strip_html(third_cell)
        first_cell_text = strip_html(first_cell)
        title = title.replace(" This update has no published CVE entries.", "").strip()

        if title in {"Name and information link", ""}:
            continue

        if not DATE_RE.match(release_date):
            continue

        entries.append(
            {
                "product": title,
                "fixed_versions": title,
                "available_for": available_for,
                "release_date": release_date,
                "reference_url": reference_url,
                "update_url": infer_update_url(title),
                "has_published_cves": "This update has no published CVE entries." not in first_cell_text,
            }
        )

    return entries


def extract_entries_from_html(page_html: str) -> dict:
    published_match = re.search(r"Published Date:\s*</[^>]+>\s*<[^>]+>(.*?)</", page_html, flags=re.DOTALL | re.IGNORECASE)
    if not published_match:
        published_match = re.search(r"Published Date:\s*([^<\n]+)", page_html, flags=re.IGNORECASE)

    published_date = strip_html(published_match.group(1)) if published_match else None

    return {
        "source_url": APPLE_SECURITY_RELEASES_URL,
        "release_date": published_date,
        "entries": parse_html_table_entries(page_html),
    }


def latest_entries_only(entries: list[dict]) -> list[dict]:
    dated_entries = []
    for entry in entries:
        parsed = parse_human_date(entry.get("release_date", ""))
        if parsed is not None:
            dated_entries.append((parsed, entry))

    if not dated_entries:
        return entries

    latest_date = max(parsed for parsed, _ in dated_entries)
    return [entry for parsed, entry in dated_entries if parsed == latest_date]


def derive_affected_versions(product: str, fixed_versions: str, available_for: str) -> str:
    lowered = product.lower()
    if "macos" in lowered:
        return f"Managed Macs running supported releases below {fixed_versions}"
    if "safari" in lowered:
        safari_version = fixed_versions.replace("Safari ", "").strip()
        return f"Managed Macs with Safari below {safari_version} on {available_for}"
    if "ios" in lowered or "ipados" in lowered:
        return f"Managed iPhones and iPads running versions below {fixed_versions}"
    if "watchos" in lowered:
        return f"Managed Apple Watches running versions below {fixed_versions}"
    if "tvos" in lowered:
        return f"Managed Apple TVs running versions below {fixed_versions}"
    if "visionos" in lowered:
        return f"Managed Vision Pro devices running versions below {fixed_versions}"
    return f"Managed devices on supported releases below {fixed_versions}"


def derive_update_procedure(product: str) -> str:
    lowered = product.lower()
    if "macos" in lowered:
        return "Open System Settings > General > Software Update, then install the offered update."
    if "safari" in lowered:
        return "Install the latest macOS software update to receive the Safari security fix."
    if "ios" in lowered or "ipados" in lowered:
        return "Open Settings > General > Software Update, then install the offered update."
    if "watchos" in lowered:
        return "Open the Watch app on your iPhone or use Settings on the watch, then install the offered update."
    if "tvos" in lowered:
        return "Open Settings > System > Software Updates on Apple TV, then install the offered update."
    if "visionos" in lowered:
        return "Open Settings > General > Software Update on Apple Vision Pro, then install the offered update."
    return "Install the latest software update offered for your Apple device."


def build_summary(entries: list[dict]) -> str:
    product_names = [entry.get("product", "Unknown product") for entry in entries]
    if not product_names:
        return "Apple released new security updates relevant to our environment."
    if any("macos" in name.lower() for name in product_names):
        return "Apple released security updates affecting managed Macs first, with additional updates for other Apple platforms."
    return f"Apple released security updates for {', '.join(product_names)}."


def is_weekend(date: datetime) -> bool:
    return date.weekday() >= 5  # Saturday=5, Sunday=6


def next_weekday(date: datetime) -> datetime:
    """Return the next weekday (Mon-Fri) after the given date.
    
    If the date is already a weekday, return it unchanged.
    If it's Saturday, return Monday.
    If it's Sunday, return Monday.
    """
    if date.weekday() == 5:  # Saturday
        return date + timedelta(days=2)
    if date.weekday() == 6:  # Sunday
        return date + timedelta(days=1)
    return date


def build_deadline(config: dict, release_date: str | None) -> str | None:
    """Build deadline string, ensuring it falls on a weekday."""
    explicit_deadline = config.get("deadline")
    if explicit_deadline:
        return explicit_deadline

    parsed_release_date = parse_human_date(release_date or "")
    if parsed_release_date is None:
        return None

    offset_days = int(config.get("deadline_offset_days", 4))
    # Ensure minimum 3 working days (skip weekend if needed)
    offset_days = max(3, offset_days)
    
    deadline_time = config.get("deadline_time", "18:00")
    deadline_timezone = config.get("deadline_timezone", "CET")
    deadline_date = parsed_release_date + timedelta(days=offset_days)
    
    # Ensure deadline falls on a weekday (Mon-Fri)
    deadline_date = next_weekday(deadline_date)
    
    return f"{deadline_date.strftime('%Y-%m-%d')} {deadline_time} {deadline_timezone}"


def prepare_latest_announcement(config: dict) -> dict:
    page_html = fetch_url(config.get("source_url", APPLE_SECURITY_RELEASES_URL))
    extracted = extract_entries_from_html(page_html)
    latest_entries = latest_entries_only(extracted.get("entries", []))
    latest_release_date = extracted.get("release_date") or (latest_entries[0].get("release_date") if latest_entries else None)
    normalized_release_date = to_iso_date(latest_release_date)

    prepared_entries = []
    for entry in latest_entries:
        prepared_entries.append(
            {
                "product": entry.get("product"),
                "affected_versions": derive_affected_versions(
                    entry.get("product", ""),
                    entry.get("fixed_versions", ""),
                    entry.get("available_for", ""),
                ),
                "fixed_versions": entry.get("fixed_versions"),
                "available_for": entry.get("available_for"),
                "update_procedure": derive_update_procedure(entry.get("product", "")),
                "reference_url": entry.get("reference_url"),
                "update_url": entry.get("update_url"),
                "release_date": entry.get("release_date"),
                "has_published_cves": entry.get("has_published_cves", True),
            }
        )

    return {
        "release_date": normalized_release_date,
        "deadline": build_deadline(config, latest_release_date),
        "audience": config.get("audience", "All colleagues using managed Apple devices"),
        "source_url": extracted.get("source_url", APPLE_SECURITY_RELEASES_URL),
        "support_contact": config.get("support_contact", "ITSS (support@qbic.zendesk.com)"),
        "sender_name": config.get("sender_name", "ITSS"),
        "from": config.get("from", "ITSS <support@qbic.zendesk.com>"),
        "to": config.get("to", []),
        "cc": config.get("cc", []),
        "summary": build_summary(prepared_entries),
        "notes": config.get(
            "notes",
            [
                "No VPN is required for the update, but a stable internet connection is recommended.",
                "Please leave your device connected to power during the update.",
            ],
        ),
        "entries": prepared_entries,
    }


def normalize_link(line: str) -> tuple[str, str | None]:
    match = LINK_RE.match(line)
    if match:
        return match.group("label"), absolutize_url(match.group("url"))
    return line, None


def absolutize_url(url: str) -> str:
    if url.startswith("http://") or url.startswith("https://"):
        return url
    if url.startswith("/"):
        return f"https://support.apple.com{url}"
    return url


def infer_update_url(product_name: str) -> str | None:
    lowered = product_name.lower()
    for key, url in DEFAULT_UPDATE_URLS.items():
        if key in lowered:
            return url
    return None


def extract_entries(raw_text: str) -> dict:
    lines = [line.strip() for line in raw_text.splitlines()]
    in_updates_section = False
    buffer: list[str] = []
    entries: list[dict] = []

    for line in lines:
        if line == "## Apple security updates":
            in_updates_section = True
            continue

        if not in_updates_section:
            continue

        if line.startswith("### "):
            break

        if not line or line in {
            "Name and information link",
            "Name and information link",
            "Available for",
            "Release date",
        }:
            continue

        buffer.append(line)
        if DATE_RE.match(line):
            entry = parse_entry(buffer)
            if entry:
                entries.append(entry)
            buffer = []

    published_date = None
    for line in lines:
        if line.startswith("Published Date:"):
            published_date = line.split(":", 1)[1].strip()
            break

    return {
        "source_url": "https://support.apple.com/en-us/100100",
        "release_date": published_date,
        "entries": entries,
    }


def parse_entry(lines: list[str]) -> dict | None:
    if len(lines) < 3:
        return None

    title, reference_url = normalize_link(lines[0])
    has_published_cves = True
    available_for_index = 1

    if len(lines) >= 4 and lines[1] == "This update has no published CVE entries.":
        has_published_cves = False
        available_for_index = 2

    if available_for_index >= len(lines) - 1:
        return None

    available_for = lines[available_for_index]
    release_date = lines[-1]

    return {
        "product": title,
        "fixed_versions": title,
        "available_for": available_for,
        "release_date": release_date,
        "reference_url": reference_url,
        "update_url": infer_update_url(title),
        "has_published_cves": has_published_cves,
    }


def render_email(data: dict) -> str:
    release_date = data.get("release_date", "TBD")
    subject = f"[Action Required] Apple Security Updates - {release_date}"
    entries = sort_entries(data.get("entries", []))
    macos_entries = [entry for entry in entries if is_macos_entry(entry)]
    other_entries = [entry for entry in entries if not is_macos_entry(entry)]

    lines = [
        f"Subject: {subject}",
        "",
        "Hello colleagues,",
        "",
        data.get("summary", "Apple has published security updates relevant to our environment."),
        "",
    ]

    audience = data.get("audience")
    if audience:
        lines.extend([f"Audience: {audience}", ""])

    if macos_entries:
        lines.append("🍎 macOS users: check this first")
        lines.append("")
        lines.append("⚠ Affected macOS versions:")
        for entry in macos_entries:
            if "macos" in entry.get("product", "").lower():
                lines.extend(render_macos_versions(entry))
            else:
                lines.append(summarize_entry(entry))

        lines.extend(["", "🔧 What macOS users need to do:"])
        lines.append("- Open System Settings > General > Software Update.")
        lines.append("- If your Mac is on an affected version, install the offered macOS update immediately.")
        lines.append("- If Safari is listed for your macOS release, install the macOS update that contains the Safari fix.")

        lines.extend(["", "📋 macOS update procedure:"])
        for entry in macos_entries:
            lines.append(procedure_entry(entry))

    if other_entries:
        lines.extend(["", "📋 Other Apple platforms:"])
        for entry in other_entries:
            lines.append(summarize_entry(entry))

        lines.extend(["", "🔧 What users of other Apple devices need to do:"])
        lines.append("- If you use an affected iPhone, iPad, Apple Watch, Apple TV, or other listed device, install the matching update.")

        lines.extend(["", "🧭 Other platform update procedures:"])
        for entry in other_entries:
            lines.append(procedure_entry(entry))

    lines.extend(["", "📅 Action deadline and support:"])

    deadline = data.get("deadline")
    if deadline:
        lines.append(f"- Deadline: {deadline}")

    support_contact = data.get("support_contact")
    if support_contact:
        lines.append(f"- Support: {support_contact}")

    notes = data.get("notes", [])
    if notes:
        lines.extend(["", "ℹ Notes:"])
        for note in notes:
            lines.append(f"- {note}")

    source_url = data.get("source_url")
    if source_url:
        lines.extend(["", f"🔗 Reference: {source_url}"])

    sender_name = data.get("sender_name", "IT Security")
    lines.extend(["", "Best regards,", sender_name])
    return "\n".join(lines)


def render_eml(data: dict) -> str:
    plain_text = render_email(data)
    first_line, _, body = plain_text.partition("\n")
    subject = first_line.removeprefix("Subject: ").strip()

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = data.get("from", "it-security@example.com")

    to_recipients = data.get("to", [])
    if isinstance(to_recipients, str):
        to_recipients = [to_recipients]
    if to_recipients:
        message["To"] = ", ".join(to_recipients)

    cc_recipients = data.get("cc", [])
    if isinstance(cc_recipients, str):
        cc_recipients = [cc_recipients]
    if cc_recipients:
        message["Cc"] = ", ".join(cc_recipients)

    message.set_content(body.lstrip("\n"), charset="utf-8")

    calendar_text = render_ics(data)
    if calendar_text:
        message.add_attachment(
            calendar_text.encode("utf-8"),
            maintype="text",
            subtype="calendar",
            filename="apple-security-deadline.ics",
            params={"method": "PUBLISH", "charset": "utf-8"},
        )

    return message.as_string()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Extract Apple release data or render an internal email draft."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    extract_parser = subparsers.add_parser("extract", help="Extract entries from Apple release text")
    extract_parser.add_argument("input", nargs="?", help="Path to Apple release text or markdown")
    extract_parser.add_argument("-o", "--output", help="Write JSON output to file")

    render_parser = subparsers.add_parser("render", help="Render email draft from JSON")
    render_parser.add_argument("input", help="Path to normalized JSON input")
    render_parser.add_argument("-o", "--output", help="Write rendered draft to file")

    eml_parser = subparsers.add_parser("render-eml", help="Render RFC 822 .eml draft from JSON")
    eml_parser.add_argument("input", help="Path to normalized JSON input")
    eml_parser.add_argument("-o", "--output", help="Write .eml output to file")

    ics_parser = subparsers.add_parser("render-ics", help="Render calendar deadline .ics from JSON")
    ics_parser.add_argument("input", help="Path to normalized JSON input")
    ics_parser.add_argument("-o", "--output", help="Write .ics output to file")

    prepare_parser = subparsers.add_parser("prepare-latest", help="Fetch Apple releases and build normalized JSON")
    prepare_parser.add_argument("config", help="Path to automation config JSON")
    prepare_parser.add_argument("-o", "--output", help="Write normalized JSON output to file")

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    if args.command == "extract":
        raw_text = load_text(args.input)
        extracted = extract_entries(raw_text)
        text = json.dumps(extracted, indent=2)
        write_output(text, args.output)
        return 0

    if args.command == "render":
        data = load_json(args.input)
        text = render_email(data)
        write_output(text, args.output)
        return 0

    if args.command == "render-eml":
        data = load_json(args.input)
        text = render_eml(data)
        write_output(text, args.output)
        return 0

    if args.command == "render-ics":
        data = load_json(args.input)
        text = render_ics(data)
        if text is None:
            parser.error("Could not render .ics file from the provided deadline")
        write_output(text, args.output)
        return 0

    if args.command == "prepare-latest":
        config = load_json(args.config)
        prepared = prepare_latest_announcement(config)
        text = json.dumps(prepared, indent=2)
        write_output(text, args.output)
        return 0

    parser.error("Unsupported command")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
