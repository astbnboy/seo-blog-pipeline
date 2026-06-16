#!/usr/bin/env python3
"""extract_slugs.py — pull internal WordPress slugs out of a draft HTML file.

Given a post body (HTML), this finds every <a href="..."> that points at the
configured site and prints the unique slugs as a comma-separated list, suitable
for piping into `wp_publish.py check-slugs`.

Usage:
    python scripts/extract_slugs.py post_body.html [--site-url https://yoursite.com]

If --site-url is omitted, the WP_URL environment variable is used. Only internal
links (same host) are returned; external links are ignored.
"""
import argparse
import os
import re
import sys
from urllib.parse import urlparse

HREF_RE = re.compile(r'href=["\']([^"\']+)["\']', re.IGNORECASE)


def host_of(url: str) -> str:
    return (urlparse(url).netloc or "").lower().lstrip("www.")


def slug_from_path(path: str) -> str:
    # /category/my-post-slug/  ->  my-post-slug
    parts = [p for p in path.split("/") if p]
    return parts[-1] if parts else ""


def extract(html: str, site_url: str) -> list[str]:
    site_host = host_of(site_url)
    slugs: list[str] = []
    for href in HREF_RE.findall(html):
        parsed = urlparse(href)
        # relative link (no host) => internal by definition
        is_internal = (not parsed.netloc) or (host_of(href) == site_host)
        if not is_internal:
            continue
        slug = slug_from_path(parsed.path)
        if slug and slug not in slugs:
            slugs.append(slug)
    return slugs


def main() -> int:
    ap = argparse.ArgumentParser(description="Extract internal slugs from post HTML.")
    ap.add_argument("html_file", help="Path to the post body HTML file.")
    ap.add_argument("--site-url", default=os.environ.get("WP_URL", ""),
                    help="Site base URL (defaults to $WP_URL).")
    args = ap.parse_args()

    if not args.site_url:
        print("error: provide --site-url or set WP_URL", file=sys.stderr)
        return 2

    try:
        html = open(args.html_file, encoding="utf-8").read()
    except OSError as e:
        print(f"error: cannot read {args.html_file}: {e}", file=sys.stderr)
        return 2

    slugs = extract(html, args.site_url)
    print(",".join(slugs))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
