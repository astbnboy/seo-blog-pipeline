#!/usr/bin/env bash
# run_pipeline.sh — end-to-end SEO blog pipeline (Linux / macOS).
# Requires: WP_URL, WP_USER, WP_APP_PASSWORD, APIFY_TOKEN in the environment.
set -euo pipefail

CONFIG="${CONFIG:-config.json}"
TMPDIR_RUN="$(mktemp -d)"
trap 'rm -rf "$TMPDIR_RUN"' EXIT

# 1. Pick the next silo, then research an uncovered topic for it.
CATEGORY="$(python scripts/topic_ledger.py --next-category --config "$CONFIG")"
TOPIC="$(python scripts/serp_research.py --category "$CATEGORY" --config "$CONFIG" | sed -n 's/^CHOSEN_TOPIC: //p')"
[ -n "$TOPIC" ] || { echo "no uncovered topic found for $CATEGORY"; exit 0; }
echo "Category: $CATEGORY"
echo "Topic:    $TOPIC"

# 2. Generate the draft (wire an LLM in scripts/generate_post.py).
python scripts/generate_post.py --topic "$TOPIC" --category "$CATEGORY" \
  --config "$CONFIG" --output "$TMPDIR_RUN/post_body.html"

# 3. Source a featured image (wire a provider in scripts/image_stub.py).
python scripts/image_stub.py --topic "$TOPIC" --out "$TMPDIR_RUN/featured.jpg" \
  --fallback assets/placeholder.jpg || true

# 4. Verify internal links resolve before publishing.
SLUGS="$(python scripts/extract_slugs.py "$TMPDIR_RUN/post_body.html" || true)"
if [ -n "$SLUGS" ]; then
  python scripts/wp_publish.py check-slugs --slugs "$SLUGS"
fi

# 5. Publish (draft by default — see publish_status in config.json).
IMG_ARGS=()
[ -f "$TMPDIR_RUN/featured.jpg" ] && IMG_ARGS=(--image "$TMPDIR_RUN/featured.jpg" --image-alt "Image for: $TOPIC")
python scripts/wp_publish.py publish \
  --title "$TOPIC" \
  --content "$TMPDIR_RUN/post_body.html" \
  --category "$CATEGORY" \
  "${IMG_ARGS[@]}"

# 6. Log the run and advance rotation.
python scripts/topic_ledger.py --log --category "$CATEGORY" --topic "$TOPIC" --config "$CONFIG"
echo "Done."
