#!/usr/bin/env python3
"""image_stub.py — STUB: source a featured image for a topic.

Returns a local file path to an image for the given topic. As shipped it does
nothing but print the path you pass via --fallback (or fail loudly), so the
pipeline is explicit about the fact that you must wire a real provider.

Wire one of these in `fetch_image()`:
  - OpenAI Images (DALL-E):     POST https://api.openai.com/v1/images/generations
  - Stability AI:               https://platform.stability.ai
  - Pexels stock photos:        https://www.pexels.com/api/  (free, attribution-friendly)
Read the provider key from an environment variable; never hard-code it.

Usage:
    python scripts/image_stub.py --topic "..." --out featured.jpg [--fallback path.jpg]
"""
import argparse
import os
import shutil
import sys


def fetch_image(topic: str, out_path: str) -> str | None:
    """REPLACE ME. Generate or download an image for `topic`, save to `out_path`,
    return out_path on success or None to signal 'not wired / failed'."""
    return None  # stub: no provider wired


def main() -> int:
    ap = argparse.ArgumentParser(description="Source a featured image for a topic.")
    ap.add_argument("--topic", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--fallback", help="Path to a placeholder image to copy if no "
                                       "provider is wired.")
    args = ap.parse_args()

    result = fetch_image(args.topic, args.out)
    if result:
        print(result)
        return 0

    if args.fallback and os.path.exists(args.fallback):
        shutil.copyfile(args.fallback, args.out)
        print("note: fetch_image() is a stub; used fallback image.", file=sys.stderr)
        print(args.out)
        return 0

    print("error: fetch_image() is not wired and no --fallback given.",
          file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
