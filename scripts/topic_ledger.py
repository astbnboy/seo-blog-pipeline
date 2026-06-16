#!/usr/bin/env python3
"""
topic_ledger.py — Topic ledger and category rotation manager for seo-blog-pipeline.

Manages two CSV files and a rotation-state JSON:

  ledger/topic-ledger.csv
      One row per published or skipped topic.
      Columns: timestamp, category, topic, post_id, slug, status

  ledger/backlink-opportunities.csv
      External domains linked as citations in published posts.
      Columns: timestamp, domain, anchor_context, post_id, category

  ledger/rotation_state.json
      Tracks which category index is next in a sequential rotation.

Usage
-----
  # Show all logged topics
  python topic_ledger.py --list-topics --config config.json

  # Show the next category in rotation
  python topic_ledger.py --next-category --config config.json

  # Log a successfully published post
  python topic_ledger.py --log \\
      --category "personal-finance" \\
      --topic "How much should I keep in an emergency fund?" \\
      --post-id 42 \\
      --slug "how-much-emergency-fund" \\
      --config config.json

  # Log a skipped topic (duplicate / low quality)
  python topic_ledger.py --log \\
      --category "personal-finance" \\
      --topic "What is money?" \\
      --status skipped \\
      --config config.json

  # Append backlink opportunities from a comma-separated domain list
  python topic_ledger.py --log-backlinks \\
      --domains "investopedia.com,nerdwallet.com" \\
      --post-id 42 \\
      --category "personal-finance" \\
      --anchor-context "cited in emergency fund post" \\
      --config config.json
"""

import argparse
import csv
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path


# ---------------------------------------------------------------------------
# Config loader
# ---------------------------------------------------------------------------

def load_config(config_path: str) -> dict:
    path = Path(config_path)
    if not path.is_file():
        sys.exit(f"ERROR: Config file not found: {config_path}")
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def ledger_paths(config: dict) -> tuple[Path, Path, Path]:
    """Return (topics_csv, backlinks_csv, rotation_state_json) as Path objects."""
    ledger_cfg = config.get("ledger", {})
    topics_csv          = Path(ledger_cfg.get("topics_csv",           "ledger/topic-ledger.csv"))
    backlinks_csv       = Path(ledger_cfg.get("backlinks_csv",        "ledger/backlink-opportunities.csv"))
    rotation_state_json = Path(ledger_cfg.get("rotation_state_json",  "ledger/rotation_state.json"))
    return topics_csv, backlinks_csv, rotation_state_json


def ensure_dir(path: Path) -> None:
    """Create the parent directory if it does not exist."""
    path.parent.mkdir(parents=True, exist_ok=True)


# ---------------------------------------------------------------------------
# Topic ledger
# ---------------------------------------------------------------------------

TOPICS_FIELDNAMES = ["timestamp", "category", "topic", "post_id", "slug", "status"]


def _ensure_topics_csv(path: Path) -> None:
    """Create the CSV with headers if it does not exist."""
    ensure_dir(path)
    if not path.is_file():
        with open(path, "w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=TOPICS_FIELDNAMES)
            writer.writeheader()


def read_topics(topics_csv: Path) -> list[dict]:
    """Return all rows from the topic ledger as a list of dicts."""
    _ensure_topics_csv(topics_csv)
    with open(topics_csv, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def append_topic(
    topics_csv: Path,
    category: str,
    topic: str,
    post_id: str = "",
    slug: str = "",
    status: str = "published",
) -> None:
    """Append one row to the topic ledger."""
    _ensure_topics_csv(topics_csv)
    row = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "category":  category,
        "topic":     topic,
        "post_id":   post_id,
        "slug":      slug,
        "status":    status,
    }
    with open(topics_csv, "a", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=TOPICS_FIELDNAMES)
        writer.writerow(row)
    print(f"Ledger updated: [{status}] {topic}")


def is_topic_covered(topics_csv: Path, topic: str) -> bool:
    """Return True if the topic already appears in the ledger."""
    rows = read_topics(topics_csv)
    normalized = topic.strip().lower()
    return any(row.get("topic", "").strip().lower() == normalized for row in rows)


# ---------------------------------------------------------------------------
# Backlink opportunities ledger
# ---------------------------------------------------------------------------

BACKLINKS_FIELDNAMES = ["timestamp", "domain", "anchor_context", "post_id", "category"]


def _ensure_backlinks_csv(path: Path) -> None:
    ensure_dir(path)
    if not path.is_file():
        with open(path, "w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=BACKLINKS_FIELDNAMES)
            writer.writeheader()


def append_backlinks(
    backlinks_csv: Path,
    domains: list[str],
    post_id: str,
    category: str,
    anchor_context: str = "",
) -> None:
    """Append one row per domain to the backlink opportunities ledger."""
    _ensure_backlinks_csv(backlinks_csv)
    now = datetime.now(timezone.utc).isoformat()
    rows: list[dict] = []
    for domain in domains:
        domain = domain.strip()
        if not domain:
            continue
        rows.append({
            "timestamp":      now,
            "domain":         domain,
            "anchor_context": anchor_context,
            "post_id":        post_id,
            "category":       category,
        })

    if not rows:
        return

    with open(backlinks_csv, "a", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=BACKLINKS_FIELDNAMES)
        writer.writerows(rows)

    print(f"Backlink opportunities logged: {len(rows)} domain(s).")


# ---------------------------------------------------------------------------
# Category rotation
# ---------------------------------------------------------------------------

def get_next_category(config: dict, rotation_state_json: Path, advance: bool = True) -> str:
    """
    Return the next category name based on the configured rotation strategy.

    Parameters
    ----------
    config               : dict   Full config dict.
    rotation_state_json  : Path   Path to rotation state JSON file.
    advance              : bool   If True, increment the index after reading.
                                  Set False for a dry-run peek.
    """
    import random

    categories = config.get("categories", [])
    if not categories:
        sys.exit("ERROR: No categories defined in config.")

    strategy = config.get("rotation_strategy", "sequential").lower()

    if strategy == "random":
        chosen = random.choice(categories)
        return chosen.get("name", str(chosen))

    # Sequential: read current index from state file
    ensure_dir(rotation_state_json)
    state: dict = {}
    if rotation_state_json.is_file():
        with open(rotation_state_json, encoding="utf-8") as fh:
            try:
                state = json.load(fh)
            except json.JSONDecodeError:
                state = {}

    current_index = int(state.get("next_index", 0))
    if current_index >= len(categories):
        current_index = 0

    chosen_cat = categories[current_index]
    chosen_name = chosen_cat.get("name", str(chosen_cat))

    if advance:
        next_index = (current_index + 1) % len(categories)
        state["next_index"] = next_index
        state["last_run"]   = datetime.now(timezone.utc).isoformat()
        state["last_category"] = chosen_name
        with open(rotation_state_json, "w", encoding="utf-8") as fh:
            json.dump(state, fh, indent=2)

    return chosen_name


def category_is_ymyl(category_name: str, config: dict) -> bool:
    """Return True if the named category is flagged as YMYL in config."""
    for cat in config.get("categories", []):
        if cat.get("name") == category_name:
            return bool(cat.get("ymyl", False))
    return False


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="topic_ledger.py",
        description="Topic ledger and category rotation manager.",
    )
    parser.add_argument(
        "--config", default="config.json",
        help="Path to config.json (default: config.json).",
    )

    group = parser.add_mutually_exclusive_group(required=True)

    group.add_argument(
        "--list-topics", action="store_true",
        help="Print all topics in the ledger and exit.",
    )
    group.add_argument(
        "--next-category", action="store_true",
        help="Print the next category name (advances rotation state) and exit.",
    )
    group.add_argument(
        "--peek-category", action="store_true",
        help="Print the next category name WITHOUT advancing rotation state.",
    )
    group.add_argument(
        "--log", action="store_true",
        help="Append a topic row to the ledger. Requires --category and --topic.",
    )
    group.add_argument(
        "--log-backlinks", action="store_true",
        help="Append domain rows to backlink-opportunities.csv. Requires --domains and --post-id.",
    )
    group.add_argument(
        "--is-covered", metavar="TOPIC",
        help="Exit 0 if the topic is already in the ledger, exit 1 if not.",
    )

    # --log options
    parser.add_argument("--category",       default="", help="Category / silo name.")
    parser.add_argument("--topic",          default="", help="Topic / question string.")
    parser.add_argument("--post-id",        default="", help="WordPress post ID.")
    parser.add_argument("--slug",           default="", help="WordPress post slug.")
    parser.add_argument(
        "--status", default="published",
        choices=["published", "skipped", "pending_draft", "error"],
        help="Topic status (default: published).",
    )

    # --log-backlinks options
    parser.add_argument(
        "--domains", default="",
        help="Comma-separated list of external domains to log as backlink opportunities.",
    )
    parser.add_argument(
        "--anchor-context", default="",
        help="Human-readable context for the backlink opportunity.",
    )

    return parser


def main() -> None:
    args   = build_parser().parse_args()
    config = load_config(args.config)
    topics_csv, backlinks_csv, rotation_state_json = ledger_paths(config)

    if args.list_topics:
        rows = read_topics(topics_csv)
        if not rows:
            print("Topic ledger is empty.")
            return
        print(f"{'Timestamp':<30} {'Category':<20} {'Status':<15} {'Topic'}")
        print("-" * 100)
        for row in rows:
            print(
                f"{row.get('timestamp',''):<30} "
                f"{row.get('category',''):<20} "
                f"{row.get('status',''):<15} "
                f"{row.get('topic','')}"
            )
        print(f"\nTotal: {len(rows)} topic(s).")

    elif args.next_category:
        name = get_next_category(config, rotation_state_json, advance=True)
        # Machine-readable for shell capture
        print(name)

    elif args.peek_category:
        name = get_next_category(config, rotation_state_json, advance=False)
        print(name)

    elif args.log:
        if not args.category:
            sys.exit("ERROR: --log requires --category.")
        if not args.topic:
            sys.exit("ERROR: --log requires --topic.")
        append_topic(
            topics_csv=topics_csv,
            category=args.category,
            topic=args.topic,
            post_id=args.post_id,
            slug=args.slug,
            status=args.status,
        )

    elif args.log_backlinks:
        if not args.domains:
            sys.exit("ERROR: --log-backlinks requires --domains.")
        domain_list = [d.strip() for d in args.domains.split(",") if d.strip()]
        append_backlinks(
            backlinks_csv=backlinks_csv,
            domains=domain_list,
            post_id=args.post_id,
            category=args.category,
            anchor_context=args.anchor_context,
        )

    elif args.is_covered:
        covered = is_topic_covered(topics_csv, args.is_covered)
        if covered:
            print(f"COVERED: {args.is_covered}")
            sys.exit(0)
        else:
            print(f"NOT_COVERED: {args.is_covered}")
            sys.exit(1)


if __name__ == "__main__":
    main()
