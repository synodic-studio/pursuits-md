#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml==6.0.3"]
# ///
"""Read Pursuits work, conditional plans and annual birthdays without modifying notes."""

import argparse
import json
import re
import sys
import unicodedata
from datetime import date
from pathlib import Path

import yaml

STATUSES = {"draft", "open", "working", "blocked", "done"}
EXECUTORS = {"human", "host", "chat"}


class UniqueLoader(yaml.SafeLoader):
    """Duplicate routing/status keys must not silently override an earlier value."""


def unique_mapping(loader, node):
    result = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node)
        if not isinstance(key, str) or key in result:
            raise ValueError("duplicate or non-string frontmatter key")
        result[key] = loader.construct_object(value_node)
    return result


UniqueLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, unique_mapping
)
# Preserve the spelling so YAML cannot silently accept non-ISO date forms.
UniqueLoader.add_constructor(
    "tag:yaml.org,2002:timestamp", yaml.SafeLoader.construct_scalar
)


def iso_date(value):
    if not isinstance(value, str) or not re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value
    ):
        raise ValueError("expected an ISO date (YYYY-MM-DD)")
    return date.fromisoformat(value)


def normalized(title):
    return unicodedata.normalize("NFC", title).casefold()


def reference(value, tickets_dir):
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip() or "\n" in value:
        raise ValueError("ticket reference must be a nonempty title")
    value = value.removeprefix("[[").removesuffix("]]").split("|", 1)[0]
    value = value.removeprefix(f"{tickets_dir}/")
    value = value.removesuffix(".md")
    if not value or any(c in value for c in "/\\[]"):
        raise ValueError("invalid ticket title reference")
    return value


def source_path(vault, relative):
    path = vault / relative
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError("source path must be relative to the vault")
    if any(p.is_symlink() for p in (path, *path.parents) if p.is_relative_to(vault)):
        raise ValueError("unsafe source path traverses a symlink")
    return path


def collect(vault, tickets_dir=Path("tickets")):
    directory = source_path(vault, tickets_dir)
    if not directory.is_dir():
        raise ValueError("tickets directory is unavailable")
    tickets = {}
    problems = []
    seen = set()
    for path in sorted(directory.glob("*.md")):
        try:
            ticket = parse(vault, path, seen, tickets_dir)
        except (OSError, ValueError, yaml.YAMLError) as error:
            problems.append(
                str(error)
                if str(error).startswith(path.name)
                else f"{path.name}: {error}"
            )
            continue
        tickets[ticket["title"]] = ticket
    if not tickets and not problems:
        raise ValueError("no canonical tickets found")
    # Drop tickets whose parent or prerequisites are missing or were themselves
    # dropped, repeating until stable so ready() never meets a dangling title.
    changed = True
    while changed:
        changed = False
        for title, ticket in list(tickets.items()):
            if ticket["parent"] is not None and ticket["parent"] not in tickets:
                problems.append(f"{title}: parent does not resolve")
            elif any(item not in tickets for item in ticket["blocked_by"]):
                problems.append(f"{title}: dependency does not resolve")
            else:
                continue
            del tickets[title]
            changed = True
    return tickets, problems


def load(vault):
    tickets, problems = collect(vault)
    if problems:
        raise ValueError(problems[0])
    return tickets


def parse(vault, path, seen, tickets_dir):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 1024 * 1024:
        raise ValueError(f"{path.name}: unsafe or oversized ticket")
    title = path.stem
    key = normalized(title)
    if key in seen:
        raise ValueError(f"{path.name}: duplicate title")
    seen.add(key)
    text = path.read_text(encoding="utf-8")
    parts = text.split("---\n", 2)
    if len(parts) != 3 or parts[0]:
        raise ValueError(f"{path.name}: missing frontmatter")
    try:
        meta = yaml.load(parts[1], Loader=UniqueLoader)
    except (ValueError, yaml.YAMLError):
        raise ValueError(f"{path.name}: invalid frontmatter") from None
    if not isinstance(meta, dict):
        raise ValueError(f"{path.name}: invalid frontmatter")  # noqa: TRY004 - malformed file values use the skip policy
    if "id" in meta or "kind" in meta:
        raise ValueError(f"{path.name}: obsolete id or kind field")
    if (
        not isinstance(meta.get("status"), str)
        or meta["status"] not in STATUSES
        or not isinstance(meta.get("executor"), str)
        or meta["executor"] not in EXECUTORS
    ):
        raise ValueError(f"{path.name}: invalid status or executor")
    raw_parent = meta.get("parent")
    if raw_parent is not None and (
        not isinstance(raw_parent, str)
        or not raw_parent.startswith("[[")
        or not raw_parent.endswith("]]")
    ):
        raise ValueError(f"{path.name}: parent must be a wikilink")
    parent = reference(raw_parent, tickets_dir)
    dependencies = meta.get("blocked_by", [])
    if dependencies is None:
        dependencies = []
    if not isinstance(dependencies, (str, list)):
        raise ValueError(f"{path.name}: invalid prerequisites")  # noqa: TRY004 - malformed file values use the skip policy
    if not isinstance(dependencies, list):
        dependencies = [dependencies]
    if any(item is None for item in dependencies):
        raise ValueError("empty prerequisite")
    dependencies = [reference(item, tickets_dir) for item in dependencies]
    dates = {}
    for field in ("start", "due"):
        if field in meta:
            try:
                dates[field] = iso_date(meta[field]).isoformat()
            except ValueError:
                raise ValueError(
                    f"{path.name}: {field} must be a valid ISO date (YYYY-MM-DD)"
                ) from None
    trigger = {}
    if "when" in meta:
        if not isinstance(meta["when"], str) or not meta["when"].strip():
            raise ValueError(f"{path.name}: when must be a nonempty string")
        if meta["executor"] == "host":
            raise ValueError(
                f"{path.name}: when is for human/chat plans, not host work"
            )
        trigger["when"] = meta["when"].strip()
    if meta["status"] == "done":
        log = re.search(
            r"^## Change Log\s*\n(.*?)(?=^## |\Z)", parts[2], re.MULTILINE | re.DOTALL
        )
        result = re.search(
            r"^## Result\s*\n(.*?)(?=^## |\Z)", parts[2], re.MULTILINE | re.DOTALL
        )
        evidence = bool(log and log[1].strip()) or bool(
            result and re.search(r"\]\([^)]+\)|\[\[[^]]+\]\]", result[1])
        )
        if not evidence:
            raise ValueError(f"{path.name}: Done needs a Change Log or result link")
    return {
        "title": title,
        "path": path.relative_to(vault).as_posix(),
        "status": meta["status"],
        "executor": meta["executor"],
        "parent": parent,
        "blocked_by": dependencies,
        **dates,
        **trigger,
    }


def ready(ticket, tickets, today=None, *, for_trigger=False):
    if ticket["status"] != "open":
        return False
    if "when" in ticket and not for_trigger:
        return False
    today = today or date.today()
    if for_trigger and "due" in ticket and iso_date(ticket["due"]) < today:
        return False
    if "start" in ticket and iso_date(ticket["start"]) > today:
        return False
    if any(tickets[item]["status"] != "done" for item in ticket["blocked_by"]):
        return False
    # Parent is structure. Requiring an unfinished goal to finish first would
    # prevent its own tasks from ever becoming ready. Blocked ancestors hold work.
    parent = ticket["parent"]
    seen = {ticket["title"]}
    while parent:
        if parent in seen or tickets[parent]["status"] == "blocked":
            return False
        seen.add(parent)
        parent = tickets[parent]["parent"]
    return True


def urgency(ticket):
    """Order all deadlines by date, followed by undated work."""
    return ("due" not in ticket, ticket.get("due", ""))


def under(ticket, title, tickets):
    current = ticket["title"]
    seen = set()
    while current and current not in seen:
        if current == title:
            return True
        seen.add(current)
        current = tickets[current]["parent"]
    return False


def birthdays(vault, today, birthday_file):
    """Read annual birthdays for Pending without creating executable tickets."""
    path = source_path(vault, birthday_file)
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 1024 * 1024:
        raise ValueError("birthday source is unavailable, unsafe or oversized")
    text = path.read_text(encoding="utf-8")
    section = re.search(
        r"^## Birthdays\n(.*?)(?=^## |\Z)", text, re.MULTILINE | re.DOTALL
    )
    if not section:
        raise ValueError("birthday source needs a Birthdays section")
    rows, problems, seen = [], [], set()
    for line_number, line in enumerate(section[1].splitlines(), 1):
        if not line.strip():
            continue
        match = re.fullmatch(r"- \*\*([^*]+)\*\* - ([0-9]{2}-[0-9]{2})", line)
        if not match:
            problems.append(
                f"{birthday_file.as_posix()}: invalid birthday entry {line_number}"
            )
            continue
        name, month_day = match.groups()
        key = normalized(name.strip())
        try:
            # A leap year validates all possible annual month/day values.
            annual = iso_date(f"2000-{month_day}")
            if not key or key in seen:
                raise ValueError("empty or duplicate birthday name")
        except ValueError:
            problems.append(
                f"{birthday_file.as_posix()}: invalid birthday entry {line_number}"
            )
            continue
        seen.add(key)
        for year in range(today.year, min(today.year + 9, 10000)):
            try:
                occurrence = date(year, annual.month, annual.day)
            except ValueError:
                continue
            if occurrence >= today:
                if (occurrence - today).days <= 7:
                    rows.append(
                        {
                            "name": name.strip(),
                            "due": occurrence.isoformat(),
                            "path": birthday_file.as_posix(),
                        }
                    )
                break
    rows.sort(key=lambda row: (row["due"], normalized(row["name"])))
    return rows, problems


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command",
        choices=[
            "check",
            "next",
            "drafts",
            "triggers",
            "birthdays",
            "at-risk",
        ],
    )
    parser.add_argument("--executor", choices=sorted(EXECUTORS))
    parser.add_argument("--vault", type=Path, default=Path.cwd())
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--under", metavar="TITLE")
    parser.add_argument("--tickets-dir", type=Path, default=Path("tickets"))
    parser.add_argument("--birthday-file", type=Path, default=Path("birthdays.md"))
    parser.add_argument(
        "--today",
        type=iso_date,
        default=date.today(),
        metavar="YYYY-MM-DD",
        help="calendar date for readiness and urgency (default: local today)",
    )
    args = parser.parse_args()
    if args.command == "birthdays" and (args.executor or args.under):
        parser.error("birthdays does not accept ticket executor or subtree filters")
    try:
        if args.command == "birthdays":
            rows, problems = birthdays(
                args.vault.resolve(), args.today, args.birthday_file
            )
            for problem in problems:
                print(f"pursuits: skipped {problem}", file=sys.stderr)
            if args.json:
                print(json.dumps(rows, ensure_ascii=False))
            else:
                for row in rows:
                    print(f"{row['name']} Birthday | {row['due']} | {row['path']}")
            if problems:
                sys.exit(2)
            return
        tickets, problems = collect(args.vault.resolve(), args.tickets_dir)
        for problem in problems:
            print(f"pursuits: skipped {problem}", file=sys.stderr)
        if args.under and args.under not in tickets:
            raise ValueError("unknown subtree title")
        if args.command == "check":
            print(
                json.dumps(
                    {
                        "tickets": len(tickets) + len(problems),
                        "valid": not problems,
                        "problems": problems,
                    }
                )
                if args.json
                else f"{len(tickets) + len(problems)} tickets checked, {len(problems)} invalid."
            )
        else:
            rows = [
                ticket
                for ticket in tickets.values()
                if (not args.executor or ticket["executor"] == args.executor)
                and (not args.under or under(ticket, args.under, tickets))
                and (
                    ticket["status"] == "draft"
                    if args.command == "drafts"
                    else ticket["executor"] == "host"
                    and ticket["status"] != "done"
                    and "due" in ticket
                    and (iso_date(ticket["due"]) - args.today).days <= 2
                    if args.command == "at-risk"
                    else "when" in ticket
                    and ready(ticket, tickets, args.today, for_trigger=True)
                    if args.command == "triggers"
                    else ready(ticket, tickets, args.today)
                )
            ]
            if args.command in {"next", "triggers", "at-risk"}:
                rows.sort(key=urgency)
            if args.json:
                print(json.dumps(rows, ensure_ascii=False))
            else:
                if args.command == "triggers" and rows:
                    print("Check triggers:")
                if args.command == "at-risk" and rows:
                    print("Host deadlines at risk:")
                for ticket in rows:
                    condition = (
                        " | " + " ".join(ticket["when"].split())
                        if args.command == "triggers"
                        else f" | {ticket['due']} | {ticket['status']}"
                        if args.command == "at-risk"
                        else ""
                    )
                    print(f"{ticket['title']}{condition} | {ticket['path']}")
    except (OSError, ValueError, yaml.YAMLError) as error:
        parser.exit(1, f"pursuits: {error}\n")
    # Invalid tickets are skipped so one bad file cannot empty the queue, but
    # the exit status still fails so schedulers and agents notice.
    if problems:
        sys.exit(2)


if __name__ == "__main__":
    main()
