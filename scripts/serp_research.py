#!/usr/bin/env python3
"""
serp_research.py — SERP question research for the seo-blog-pipeline.

Queries a configurable SERP provider for People-Also-Ask questions in a given
content category, filters out topics already tracked in the topic ledger, scores
the remaining candidates by a low-competition proxy (shorter, more specific
questions tend to be easier to rank for), and prints the best uncovered topic.

SERP provider
-------------
The default provider is Apify.  To swap in a different source, edit the
`dispatch_serp_query()` function below.  It must return a list of question
strings.

Authentication
--------------
  APIFY_TOKEN  — your Apify API token (required when provider is 'apify')

Usage
-----
  python serp_research.py --category "personal-finance" --config config.json
  python serp_research.py --category "home-improvement" --config config.json --dry-run

  --dry-run  prints candidates without writing anything to the ledger.

Output
------
The script prints the chosen topic to stdout on its own line, prefixed with
"CHOSEN_TOPIC:" so it is easy to capture in a shell wrapper:

  CHOSEN_TOPIC: How much should I keep in an emergency fund?
"""

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Optional

try:
    import requests
except ImportError:
    sys.exit("ERROR: 'requests' is not installed. Run: pip install requests")

# ---------------------------------------------------------------------------
# Config loader
# ---------------------------------------------------------------------------

def load_config(config_path: str) -> dict:
    path = Path(config_path)
    if not path.is_file():
        sys.exit(f"ERROR: Config file not found: {config_path}")
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


# ---------------------------------------------------------------------------
# Ledger helpers (inline — thin wrappers; topic_ledger.py has the full API)
# ---------------------------------------------------------------------------

def load_covered_topics(topics_csv: str) -> set[str]:
    """Return a set of topic strings already in the ledger (lowercased)."""
    path = Path(topics_csv)
    if not path.is_file():
        return set()

    import csv
    covered = set()
    with open(path, newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            topic = row.get("topic", "").strip().lower()
            if topic:
                covered.add(topic)
    return covered


# ---------------------------------------------------------------------------
# SERP provider dispatch
# ---------------------------------------------------------------------------

def dispatch_serp_query(category: str, config: dict) -> list[str]:
    """
    Call the configured SERP provider and return a list of question strings.

    To add a new provider:
      1. Add a new branch checking config["serp"]["provider"].
      2. Implement a function that returns list[str].
      3. Add the provider name to config.example.json.
    """
    provider = config.get("serp", {}).get("provider", "apify").lower()

    if provider == "apify":
        return _query_apify(category, config)
    else:
        sys.exit(
            f"ERROR: Unknown SERP provider '{provider}'. "
            "Implement a branch in dispatch_serp_query() in serp_research.py."
        )


def _query_apify(category: str, config: dict) -> list[str]:
    """
    Run an Apify Google SERP actor and extract People-Also-Ask questions.

    The actor must return dataset items that include either:
      - a "peopleAlsoAsk" list of objects with a "question" field, OR
      - a "relatedQuestions" list of objects with a "question" field.

    If neither field is present, question-like results items ("what", "how",
    "why", "when", "where", "which", "can", "does", "is", "are") are returned
    as a fallback.

    Actor used: configured in config["serp"]["actor_id"].
    Recommended actor: apify/google-search-scraper (check Apify Store for current
    top-rated options).
    """
    token = os.environ.get("APIFY_TOKEN", "")
    if not token:
        sys.exit("ERROR: APIFY_TOKEN environment variable is not set.")

    serp_cfg    = config.get("serp", {})
    actor_id    = serp_cfg.get("actor_id", "apify/google-search-scraper")
    results_n   = serp_cfg.get("results_per_query", 10)
    country     = serp_cfg.get("country_code", "us")
    language    = serp_cfg.get("language_code", "en")

    # Build a seed query that tends to surface PAA questions for the category
    seed_query  = f"{category} questions"

    actor_input = {
        "queries":        seed_query,
        "maxPagesPerQuery": 1,
        "resultsPerPage": results_n,
        "countryCode":    country,
        "languageCode":   language,
        "mobileResults":  False,
    }

    run_url = f"https://api.apify.com/v2/acts/{actor_id}/runs"
    headers = {"Content-Type": "application/json"}
    params  = {"token": token}

    print(f"Starting Apify actor '{actor_id}' for category '{category}' ...")

    resp = requests.post(
        run_url,
        headers=headers,
        params=params,
        json={"input": actor_input},
        timeout=30,
    )
    if not resp.ok:
        sys.exit(f"ERROR: Failed to start Apify actor [{resp.status_code}]: {resp.text[:400]}")

    run_data   = resp.json().get("data", {})
    run_id     = run_data.get("id", "")
    dataset_id = run_data.get("defaultDatasetId", "")

    if not run_id:
        sys.exit("ERROR: Apify did not return a run ID.")

    # Poll until the run finishes (max 5 minutes)
    status_url = f"https://api.apify.com/v2/actor-runs/{run_id}"
    for attempt in range(60):
        time.sleep(5)
        status_resp = requests.get(status_url, params={"token": token}, timeout=15)
        if not status_resp.ok:
            continue
        status = status_resp.json().get("data", {}).get("status", "")
        print(f"  Run status: {status} (attempt {attempt + 1}/60)")
        if status == "SUCCEEDED":
            break
        if status in ("FAILED", "ABORTED", "TIMED-OUT"):
            sys.exit(f"ERROR: Apify run ended with status '{status}'.")
    else:
        sys.exit("ERROR: Apify run did not complete within 5 minutes.")

    # Fetch dataset items
    dataset_url = f"https://api.apify.com/v2/datasets/{dataset_id}/items"
    data_resp   = requests.get(
        dataset_url,
        params={"token": token, "format": "json", "clean": "true"},
        timeout=30,
    )
    if not data_resp.ok:
        sys.exit(f"ERROR: Could not fetch Apify dataset [{data_resp.status_code}].")

    items     = data_resp.json()
    questions = _extract_questions_from_items(items)

    print(f"Extracted {len(questions)} question(s) from SERP results.")
    return questions


def _extract_questions_from_items(items: list[dict]) -> list[str]:
    """
    Pull question strings out of Apify SERP actor dataset items.

    Tries several common field layouts used by popular Google SERP actors.
    """
    questions: list[str] = []

    for item in items:
        # Layout 1: peopleAlsoAsk list of {question: str, ...}
        for paa in item.get("peopleAlsoAsk", []):
            q = paa.get("question") or paa.get("text") or ""
            if q:
                questions.append(q.strip())

        # Layout 2: relatedQuestions list
        for rq in item.get("relatedQuestions", []):
            q = rq.get("question") or rq.get("text") or ""
            if q:
                questions.append(q.strip())

        # Layout 3: organicResults with a "question" field
        for organic in item.get("organicResults", []):
            q = organic.get("question", "")
            if q:
                questions.append(q.strip())

    # Fallback: scan top-level string values for question patterns
    if not questions:
        question_starters = ("what", "how", "why", "when", "where", "which", "can", "does", "is", "are")
        for item in items:
            for val in item.values():
                if isinstance(val, str) and val.lower().startswith(question_starters):
                    questions.append(val.strip())

    # Deduplicate while preserving order
    seen: set[str] = set()
    unique: list[str] = []
    for q in questions:
        if q.lower() not in seen:
            seen.add(q.lower())
            unique.append(q)

    return unique


# ---------------------------------------------------------------------------
# Scoring / selection
# ---------------------------------------------------------------------------

def score_candidates(questions: list[str]) -> list[tuple[float, str]]:
    """
    Score candidate questions by a low-competition proxy.

    Heuristic: shorter, more specific questions (longer word count up to a
    ceiling, no super-short queries) tend to have lower advertiser competition
    and clearer search intent.

    Returns a list of (score, question) tuples sorted best-first (lowest score
    = better; think of it like a golf score).
    """
    scored: list[tuple[float, str]] = []

    for q in questions:
        words = q.split()
        word_count = len(words)

        # Prefer questions in the 4-12 word range
        if word_count < 3:
            # Too short — likely too broad
            penalty = 20.0
        elif word_count <= 12:
            # Sweet spot: longer = more specific = better score
            penalty = max(0.0, 12 - word_count)
        else:
            # Very long questions may be edge cases
            penalty = float(word_count - 12) * 0.5

        scored.append((penalty, q))

    scored.sort(key=lambda x: x[0])
    return scored


# ---------------------------------------------------------------------------
# Main logic
# ---------------------------------------------------------------------------

def research(category: str, config: dict, dry_run: bool) -> Optional[str]:
    """
    Run the full research loop for a category.

    Returns the chosen topic string, or None if nothing uncovered was found.
    """
    topics_csv = config.get("ledger", {}).get("topics_csv", "ledger/topic-ledger.csv")

    # 1. Fetch candidates from SERP provider
    candidates = dispatch_serp_query(category, config)

    if not candidates:
        print("WARNING: No questions returned by SERP provider.")
        return None

    # 2. Load already-covered topics
    covered = load_covered_topics(topics_csv)
    print(f"Covered topics in ledger: {len(covered)}")

    # 3. Filter out covered topics
    uncovered = [q for q in candidates if q.lower() not in covered]
    print(f"Uncovered candidates: {len(uncovered)} of {len(candidates)}")

    if not uncovered:
        print("All returned questions are already covered. Try a broader seed query.")
        return None

    # 4. Score and pick the best candidate
    scored = score_candidates(uncovered)

    print("\nTop candidates (score, question):")
    for score, q in scored[:5]:
        print(f"  {score:.1f}  {q}")

    chosen = scored[0][1]
    print(f"\nChosen topic: {chosen}")

    if dry_run:
        print("(dry-run: not writing to ledger)")
    else:
        # Mark as "researched" in the ledger (status = pending_draft)
        # Full logging happens via topic_ledger.py --log after publish
        print("Ledger update deferred to topic_ledger.py --log (run after publish).")

    return chosen


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="serp_research.py",
        description="Research low-competition SERP questions for a content category.",
    )
    parser.add_argument(
        "--category", required=True,
        help="Content category / silo to research (e.g. 'personal-finance').",
    )
    parser.add_argument(
        "--config", default="config.json",
        help="Path to config.json (default: config.json).",
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Print candidates without writing to the ledger.",
    )
    return parser


def main() -> None:
    args   = build_parser().parse_args()
    config = load_config(args.config)

    chosen = research(
        category=args.category,
        config=config,
        dry_run=args.dry_run,
    )

    if chosen is None:
        sys.exit("No uncovered topic found.")

    # Machine-readable output for shell wrapper capture
    print(f"\nCHOSEN_TOPIC: {chosen}")


if __name__ == "__main__":
    main()
