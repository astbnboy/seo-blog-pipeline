#!/usr/bin/env python3
"""generate_post.py — STUB: turn a chosen topic into post-body HTML.

This is the one step that needs an LLM (Claude, GPT, a local model, etc.). It is
shipped as a stub so the repository runs end-to-end out of the box: by default it
emits a clearly-marked answer-first HTML skeleton built from the prompt template
in config.json. Replace `call_llm()` with a real API call to produce finished
copy.

The skeleton follows the structure the pipeline expects:
  1. Direct answer paragraph (targets the featured snippet)
  2. Body sections (H2/H3)
  3. FAQ block
  4. Citations + disclaimer (only when the silo is flagged ymyl: true)

Usage:
    python scripts/generate_post.py --topic "..." --category "..." \
        --config config.json --output post_body.html
"""
import argparse
import json
import sys


def load_config(path: str) -> dict:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def is_ymyl(config: dict, category: str) -> bool:
    for cat in config.get("categories", []):
        if cat.get("name") == category:
            return bool(cat.get("ymyl", False))
    return False


def call_llm(prompt: str) -> str:
    """REPLACE ME. Wire this to your LLM of choice and return finished HTML.

    Example (pseudo):
        from anthropic import Anthropic
        client = Anthropic()
        msg = client.messages.create(model="claude-...", max_tokens=4000,
                                      messages=[{"role": "user", "content": prompt}])
        return msg.content[0].text
    """
    return ""  # stub: no LLM wired


def skeleton(topic: str, category: str, ymyl: bool, words: int) -> str:
    parts = [
        f"<!-- AUTO-GENERATED SKELETON. Wire call_llm() in generate_post.py to replace this. -->",
        f"<p><strong>{topic}</strong> &mdash; lead with the direct answer here "
        f"(2-3 sentences) so it can win the featured snippet.</p>",
        f"<h2>Background</h2>\n<p>Context for: {topic}. Target ~{words} words total.</p>",
        f"<h2>Key points</h2>\n<ul>\n  <li>Point one</li>\n  <li>Point two</li>\n  <li>Point three</li>\n</ul>",
        f"<h2>Frequently asked questions</h2>",
        f"<h3>Question 1?</h3>\n<p>Answer.</p>",
        f"<h3>Question 2?</h3>\n<p>Answer.</p>",
    ]
    if ymyl:
        parts.append("<h2>Sources</h2>\n<ol>\n  <li>Cite an authoritative source.</li>\n</ol>")
        parts.append("<p><em>Disclaimer: This article is for general information "
                     "only and is not professional advice.</em></p>")
    return "\n\n".join(parts) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description="Generate post-body HTML for a topic.")
    ap.add_argument("--topic", required=True)
    ap.add_argument("--category", required=True)
    ap.add_argument("--config", default="config.json")
    ap.add_argument("--output", required=True)
    args = ap.parse_args()

    config = load_config(args.config)
    ymyl = is_ymyl(config, args.category)
    words = int(config.get("target_word_count", 1500))

    template = config.get("prompt_template", "")
    prompt = template.format(topic=args.topic, category=args.category,
                             word_count=words, ymyl=ymyl) if template else ""

    html = call_llm(prompt).strip()
    if not html:
        # No LLM wired yet — emit the skeleton so the pipeline still runs.
        print("note: call_llm() is a stub; writing skeleton HTML.", file=sys.stderr)
        html = skeleton(args.topic, args.category, ymyl, words)

    with open(args.output, "w", encoding="utf-8") as fh:
        fh.write(html)
    print(args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
