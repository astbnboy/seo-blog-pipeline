#!/usr/bin/env python3
"""
wp_publish.py — WordPress REST API publisher for the seo-blog-pipeline.

Subcommands
-----------
publish      Upload a featured image (with alt text) and create a post.
check-slugs  Verify that a list of internal slugs resolve to live posts.
             Exits with code 1 if any slug is dead or the API returns an error.

Authentication
--------------
All credentials are read from environment variables:

  WP_URL           Base URL of your WordPress site (no trailing slash)
                   Example: https://yoursite.example.com
  WP_USER          WordPress username
  WP_APP_PASSWORD  WordPress application password (spaces are fine)

Create an application password under:
  WordPress admin > Users > Profile > Application Passwords

Usage examples
--------------
  python wp_publish.py publish \\
      --title "Why an Emergency Fund Matters More Than Investing" \\
      --content post_body.html \\
      --category "personal-finance" \\
      --image featured.jpg \\
      --image-alt "Glass jar labeled emergency fund on a wooden desk"

  python wp_publish.py check-slugs \\
      --slugs "best-savings-accounts,emergency-fund-guide,debt-snowball-method"
"""

import argparse
import json
import os
import sys
from pathlib import Path

try:
    import requests
    from requests.auth import HTTPBasicAuth
except ImportError:
    sys.exit("ERROR: 'requests' is not installed. Run: pip install requests")


# ---------------------------------------------------------------------------
# Auth helpers
# ---------------------------------------------------------------------------

def get_auth() -> HTTPBasicAuth:
    """Read WordPress credentials from environment variables."""
    url  = os.environ.get("WP_URL", "").rstrip("/")
    user = os.environ.get("WP_USER", "")
    pwd  = os.environ.get("WP_APP_PASSWORD", "")

    missing = [v for v, val in [("WP_URL", url), ("WP_USER", user), ("WP_APP_PASSWORD", pwd)] if not val]
    if missing:
        sys.exit(f"ERROR: Missing environment variable(s): {', '.join(missing)}")

    return HTTPBasicAuth(user, pwd), url


# ---------------------------------------------------------------------------
# Image upload
# ---------------------------------------------------------------------------

def upload_image(image_path: str, alt_text: str, auth: HTTPBasicAuth, base_url: str) -> int:
    """
    Upload a local image file to the WordPress media library.

    Parameters
    ----------
    image_path : str   Path to the local image file.
    alt_text   : str   Alt text to set on the uploaded image.
    auth       : HTTPBasicAuth
    base_url   : str   WordPress site base URL.

    Returns
    -------
    int  The media attachment ID of the uploaded image.
    """
    path = Path(image_path)
    if not path.is_file():
        sys.exit(f"ERROR: Image file not found: {image_path}")

    # Infer MIME type from extension (basic; extend if needed)
    mime_map = {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".gif": "image/gif",
        ".webp": "image/webp",
    }
    mime_type = mime_map.get(path.suffix.lower(), "application/octet-stream")

    media_url = f"{base_url}/wp-json/wp/v2/media"

    print(f"Uploading image: {path.name} ({mime_type})")

    with open(path, "rb") as fh:
        response = requests.post(
            media_url,
            auth=auth,
            headers={
                "Content-Disposition": f'attachment; filename="{path.name}"',
                "Content-Type": mime_type,
            },
            data=fh,
            timeout=60,
        )

    if not response.ok:
        sys.exit(
            f"ERROR: Image upload failed [{response.status_code}]: {response.text[:400]}"
        )

    media_id = response.json().get("id")
    if not media_id:
        sys.exit("ERROR: Image upload succeeded but response contained no media ID.")

    print(f"Image uploaded. Media ID: {media_id}")

    # Update the alt text on the uploaded media object
    _set_media_alt_text(media_id, alt_text, auth, base_url)

    return media_id


def _set_media_alt_text(media_id: int, alt_text: str, auth: HTTPBasicAuth, base_url: str) -> None:
    """Patch the alt_text field on an existing media attachment."""
    url = f"{base_url}/wp-json/wp/v2/media/{media_id}"
    response = requests.post(
        url,
        auth=auth,
        json={"alt_text": alt_text},
        timeout=30,
    )
    if not response.ok:
        print(
            f"WARNING: Could not set alt text on media {media_id} "
            f"[{response.status_code}]: {response.text[:200]}"
        )
    else:
        print(f"Alt text set on media {media_id}.")


# ---------------------------------------------------------------------------
# Post creation
# ---------------------------------------------------------------------------

def resolve_category_id(category_slug: str, auth: HTTPBasicAuth, base_url: str) -> int | None:
    """
    Look up the WordPress category ID for a given slug.
    Returns None if not found; the caller may then skip setting a category.
    """
    url = f"{base_url}/wp-json/wp/v2/categories"
    response = requests.get(
        url,
        auth=auth,
        params={"slug": category_slug, "per_page": 1},
        timeout=15,
    )
    if not response.ok:
        print(f"WARNING: Category lookup failed [{response.status_code}]. Skipping category assignment.")
        return None

    results = response.json()
    if not results:
        print(f"WARNING: No WordPress category found with slug '{category_slug}'. Skipping category assignment.")
        return None

    return results[0]["id"]


def create_post(
    title: str,
    content: str,
    status: str,
    featured_media_id: int | None,
    category_slug: str | None,
    auth: HTTPBasicAuth,
    base_url: str,
    extra_fields: dict | None = None,
) -> dict:
    """
    Create a WordPress post via the REST API.

    Parameters
    ----------
    title              : str   Post title.
    content            : str   Post body HTML.
    status             : str   'draft', 'publish', or 'private'.
    featured_media_id  : int   Media attachment ID for the featured image, or None.
    category_slug      : str   Category slug to assign, or None.
    auth               : HTTPBasicAuth
    base_url           : str   WordPress site base URL.
    extra_fields       : dict  Any additional REST API post fields (e.g. author, tags).

    Returns
    -------
    dict  The full API response for the created post.
    """
    url = f"{base_url}/wp-json/wp/v2/posts"

    payload: dict = {
        "title":   title,
        "content": content,
        "status":  status,
    }

    if featured_media_id:
        payload["featured_media"] = featured_media_id

    if category_slug:
        cat_id = resolve_category_id(category_slug, auth, base_url)
        if cat_id:
            payload["categories"] = [cat_id]

    if extra_fields:
        payload.update(extra_fields)

    print(f"Creating post (status={status}): {title[:80]}")

    response = requests.post(
        url,
        auth=auth,
        json=payload,
        timeout=30,
    )

    if not response.ok:
        sys.exit(
            f"ERROR: Post creation failed [{response.status_code}]: {response.text[:400]}"
        )

    post_data = response.json()
    print(f"Post created. ID: {post_data['id']}  Link: {post_data.get('link', 'N/A')}")
    return post_data


# ---------------------------------------------------------------------------
# Slug checker
# ---------------------------------------------------------------------------

def check_slugs(slugs: list[str], auth: HTTPBasicAuth, base_url: str) -> bool:
    """
    Verify that each slug resolves to at least one published post.

    Parameters
    ----------
    slugs    : list[str]  Slugs to check (no leading slash, no domain).
    auth     : HTTPBasicAuth
    base_url : str        WordPress site base URL.

    Returns
    -------
    bool  True if all slugs are valid; False if any are dead.
    """
    dead: list[str] = []
    url = f"{base_url}/wp-json/wp/v2/posts"

    for slug in slugs:
        slug = slug.strip()
        if not slug:
            continue

        response = requests.get(
            url,
            auth=auth,
            params={"slug": slug, "status": "publish"},
            timeout=15,
        )

        if not response.ok:
            print(f"  [ERROR]  {slug}  — API returned {response.status_code}")
            dead.append(slug)
            continue

        results = response.json()
        if not results:
            print(f"  [DEAD]   {slug}  — no published post found")
            dead.append(slug)
        else:
            print(f"  [OK]     {slug}  — post ID {results[0]['id']}")

    if dead:
        print(f"\nFailed: {len(dead)} dead slug(s): {', '.join(dead)}")
        return False

    print(f"\nAll {len(slugs)} slug(s) resolved successfully.")
    return True


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def cmd_publish(args: argparse.Namespace) -> None:
    auth, base_url = get_auth()

    # Read content from file or string
    if args.content.endswith(".html") or args.content.endswith(".htm"):
        content_path = Path(args.content)
        if content_path.is_file():
            content = content_path.read_text(encoding="utf-8")
        else:
            # Treat as raw HTML string if not a file path
            content = args.content
    else:
        content = args.content

    # Upload featured image if provided
    media_id = None
    if args.image:
        media_id = upload_image(
            image_path=args.image,
            alt_text=args.image_alt or args.title,
            auth=auth,
            base_url=base_url,
        )

    # Load extra fields from JSON string if provided
    extra_fields = {}
    if args.extra_fields:
        try:
            extra_fields = json.loads(args.extra_fields)
        except json.JSONDecodeError as exc:
            sys.exit(f"ERROR: --extra-fields is not valid JSON: {exc}")

    post_data = create_post(
        title=args.title,
        content=content,
        status=args.status,
        featured_media_id=media_id,
        category_slug=args.category,
        auth=auth,
        base_url=base_url,
        extra_fields=extra_fields,
    )

    # Print a summary line suitable for capture by shell wrappers
    print(f"\nSUMMARY post_id={post_data['id']} slug={post_data.get('slug', '')} link={post_data.get('link', '')}")


def cmd_check_slugs(args: argparse.Namespace) -> None:
    auth, base_url = get_auth()
    slug_list = [s.strip() for s in args.slugs.split(",") if s.strip()]

    if not slug_list:
        sys.exit("ERROR: No slugs provided. Use --slugs slug1,slug2,...")

    print(f"Checking {len(slug_list)} slug(s) against {base_url} ...\n")
    all_ok = check_slugs(slug_list, auth, base_url)

    if not all_ok:
        sys.exit(1)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="wp_publish.py",
        description="WordPress REST API publisher — part of seo-blog-pipeline.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # --- publish ---
    pub = sub.add_parser("publish", help="Upload image and create a post.")
    pub.add_argument("--title",       required=True, help="Post title.")
    pub.add_argument("--content",     required=True, help="Path to HTML file OR raw HTML string.")
    pub.add_argument("--category",    default=None,  help="Category slug (must exist in WordPress).")
    pub.add_argument("--image",       default=None,  help="Path to featured image file.")
    pub.add_argument("--image-alt",   default=None,  help="Alt text for the featured image.")
    pub.add_argument("--status",      default="draft",
                     choices=["draft", "publish", "private"],
                     help="Post status (default: draft).")
    pub.add_argument("--extra-fields", default=None,
                     help='JSON string of additional REST API post fields, e.g. \'{"author": 2}\'.')

    # --- check-slugs ---
    chk = sub.add_parser("check-slugs", help="Verify internal slugs resolve to live posts.")
    chk.add_argument("--slugs", required=True,
                     help="Comma-separated list of post slugs to verify.")

    return parser


def main() -> None:
    parser = build_parser()
    args   = parser.parse_args()

    if args.command == "publish":
        cmd_publish(args)
    elif args.command == "check-slugs":
        cmd_check_slugs(args)
    else:
        parser.print_help()
        sys.exit(1)


if __name__ == "__main__":
    main()
