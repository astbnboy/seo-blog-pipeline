---
name: seo-blog-pipeline
version: 1.0.0
description: |
  Automated WordPress SEO blog content pipeline that rotates through configurable
  content silos, researches low-competition questions from SERP data, deduplicates
  against a local topic ledger, optionally embeds YouTube videos, generates an
  answer-first draft post with FAQ and YMYL structure, publishes to WordPress via
  REST API, verifies internal links before insertion, and logs every run to CSV
  ledgers for topic tracking and backlink prospecting.

  Trigger phrases:
    - "run the SEO blog pipeline"
    - "publish a new SEO blog post"
    - "research and write a WordPress post"
    - "generate blog content for [category]"
    - "run the content pipeline"
    - "find a low-competition topic and write a post"
    - "automate blog publishing"
    - "add a post to the topic ledger"
    - "check which topics have been covered"
    - "rotate to the next content silo"
---

# SEO Blog Content Pipeline

## Overview

This skill automates the end-to-end workflow for publishing SEO-optimized blog
posts to a WordPress site. It is designed to run on a schedule, rotating through
a set of content silos you define, picking the best uncovered question to answer,
and publishing a complete post without manual intervention.

The pipeline is generic and credential-free by design. All secrets are supplied
via environment variables. All behavior is controlled by a single JSON config file
that you author once and adjust as your site grows.

---

## Prerequisites

Before running this pipeline you need:

1. A self-hosted or WordPress.com (Business plan) site with the REST API enabled.
   The REST API is on by default for self-hosted installs at `/wp-json/wp/v2/`.

2. A WordPress application password. Create one under your WordPress user profile
   (Users > Profile > Application Passwords). The username and application password
   replace your normal login when calling the REST API.

3. An Apify account and token (https://apify.com). The SERP research script uses
   the Apify platform by default to run a Google SERP actor and extract
   People-Also-Ask questions. You can swap in any provider that returns structured
   SERP data by editing the `dispatch_serp_query` function in
   `scripts/serp_research.py`.

4. Python 3.9 or later with the `requests` library:
   ```
   pip install requests
   ```

5. Write access to a local directory for the CSV ledger files.

---

## Configuration

Copy `config.example.json` to `config.json` (or any name you prefer) and edit
every field. The key decisions are:

**Content silos** — list the topic areas that define your site. Each silo can
carry an optional `ymyl` flag (Your Money or Your Life) that activates citation
and disclaimer scaffolding in the generated post. Example silos:

```json
"categories": [
  { "name": "personal-finance", "ymyl": true },
  { "name": "home-improvement",  "ymyl": false },
  { "name": "pet-care",          "ymyl": false }
]
```

**Rotation strategy** — `"sequential"` moves through silos in order; `"random"`
picks one at random each run. Sequential is recommended when you want even
coverage across categories.

**Word count** — `target_word_count` controls how long the generated draft should
be. 1200 to 2000 words covers most informational queries. Long-form guides
(3000+) suit competitive head terms.

**Publish status** — set to `"draft"` while you are reviewing output, then switch
to `"publish"` once you trust the pipeline. `"private"` is useful for staging
review without exposing posts publicly.

**SERP provider** — the default provider block references Apify. Supply the actor
ID for a Google SERP scraper that returns People-Also-Ask results in its dataset.
A well-maintained community actor is `"apify/google-search-scraper"` but check the
Apify Store for current options with the highest ratings.

---

## Step-by-Step Workflow

### Step 1 — Determine the current silo

`scripts/topic_ledger.py` reads the rotation state from `ledger/rotation_state.json`
(auto-created on first run) and returns the name of the next category based on the
configured strategy. Pass `--config config.json` to every script so they share the
same rotation and ledger settings.

```
python scripts/topic_ledger.py --next-category --config config.json
```

### Step 2 — Research uncovered questions

`scripts/serp_research.py` queries the SERP provider for the current silo,
retrieves People-Also-Ask questions, loads `ledger/topic-ledger.csv`, and filters
out any question already published or skipped. It scores candidates by a simple
proxy for competition (estimated results count if available, otherwise question
length as a heuristic) and prints the winning topic.

```
python scripts/serp_research.py --category "personal-finance" --config config.json
```

Use `--dry-run` to preview candidates without committing anything to the ledger.

### Step 3 — Find a YouTube video (optional)

If `embed_youtube` is enabled in config, the pipeline searches YouTube Data API v3
(or a configurable Apify YouTube actor) for a video matching the chosen topic and
returns the embed URL. The embed is injected into the post body after the intro
paragraph. Set `embed_youtube: false` to skip this step entirely.

### Step 4 — Generate the post

Pass the chosen topic and silo to Claude (or your preferred LLM) with the prompt
template defined in `config.json`. The template instructs the model to follow an
answer-first structure:

1. Direct answer in the opening paragraph (targets featured-snippet position zero).
2. Supporting body sections with H2/H3 headings that match related questions.
3. FAQ section (five questions minimum) using schema-friendly `<details>` or plain
   heading/paragraph pairs.
4. Citations section (required when `ymyl: true`).
5. Disclaimer paragraph (required when `ymyl: true`).

The prompt template is fully configurable in `config.json` under `"prompt_template"`.

### Step 5 — Generate or source images

`scripts/image_stub.py` (stub — wire to your image provider) accepts a topic
string and returns a local file path to a generated or downloaded image. Replace
the stub body with calls to DALL-E, Stable Diffusion, Pexels API, or any source
you prefer.

### Step 6 — Verify internal links

Before the post is submitted, `scripts/wp_publish.py check-slugs` pings every
internal slug you intend to link against the WordPress REST API:

```
python scripts/wp_publish.py check-slugs --slugs "best-savings-accounts,emergency-fund-guide"
```

The script calls `GET /wp/v2/posts?slug=<slug>` for each slug. If any slug returns
an empty array (post not found) or a non-200 response, the script exits with code 1
and prints the offending slugs. The pipeline should abort at this point to avoid
publishing posts with broken internal links.

### Step 7 — Publish to WordPress

`scripts/wp_publish.py publish` uploads the featured image with its alt text, then
creates the post as a draft (or live, depending on `publish_status`):

```
python scripts/wp_publish.py publish \
  --title "Why an Emergency Fund Matters More Than Investing" \
  --content post_body.html \
  --category "personal-finance" \
  --image path/to/featured.jpg \
  --image-alt "Jar of coins labeled emergency fund on a desk"
```

Auth is read from environment variables — never passed on the command line.

### Step 8 — Log the run

After successful publication, `scripts/topic_ledger.py --log` appends a row to
`ledger/topic-ledger.csv` with the ISO-8601 timestamp, category, topic question,
WordPress post ID, and slug. It also advances the rotation state.

Any external domains linked as citations are appended to
`ledger/backlink-opportunities.csv` with the domain, post ID, and date — giving
you a prospecting list for future link-building outreach.

---

## Running the Full Pipeline

A minimal shell wrapper (Linux/macOS):

```bash
#!/usr/bin/env bash
set -euo pipefail

CONFIG="config.json"

CATEGORY=$(python scripts/topic_ledger.py --next-category --config "$CONFIG")
TOPIC=$(python scripts/serp_research.py --category "$CATEGORY" --config "$CONFIG")

# Generate post HTML — wire to your LLM call or a templating script
python scripts/generate_post.py --topic "$TOPIC" --category "$CATEGORY" \
  --config "$CONFIG" --output /tmp/post_body.html

# Verify internal links extracted from the draft
SLUGS=$(python scripts/extract_slugs.py /tmp/post_body.html)
python scripts/wp_publish.py check-slugs --slugs "$SLUGS"

# Upload and publish
python scripts/wp_publish.py publish \
  --title "$TOPIC" \
  --content /tmp/post_body.html \
  --category "$CATEGORY" \
  --image /tmp/featured.jpg \
  --image-alt "Image for: $TOPIC"

python scripts/topic_ledger.py --log --category "$CATEGORY" --topic "$TOPIC" \
  --config "$CONFIG"
```

A minimal PowerShell wrapper (Windows):

```powershell
$ErrorActionPreference = "Stop"
$CONFIG = "config.json"

$CATEGORY = python scripts\topic_ledger.py --next-category --config $CONFIG
$TOPIC    = python scripts\serp_research.py --category $CATEGORY --config $CONFIG

python scripts\wp_publish.py publish `
  --title $TOPIC `
  --content C:\tmp\post_body.html `
  --category $CATEGORY `
  --image C:\tmp\featured.jpg `
  --image-alt "Image for: $TOPIC"

python scripts\topic_ledger.py --log --category $CATEGORY --topic $TOPIC `
  --config $CONFIG
```

---

## Scheduling

### Linux / macOS — cron

Run the pipeline every Tuesday and Thursday at 07:00 local time:

```
0 7 * * 2,4 cd /path/to/seo-blog-pipeline && bash run_pipeline.sh >> logs/pipeline.log 2>&1
```

Edit with `crontab -e`.

### Windows — Task Scheduler

1. Open Task Scheduler and click "Create Basic Task".
2. Set the trigger to Weekly, select Tuesday and Thursday, time 07:00.
3. Set the action to "Start a program": `powershell.exe`
4. Add arguments: `-NonInteractive -File C:\path\to\seo-blog-pipeline\run_pipeline.ps1`
5. Under "Conditions", uncheck "Start the task only if the computer is on AC power"
   if the machine is a laptop.
6. Ensure the environment variables (`WP_URL`, `WP_USER`, `WP_APP_PASSWORD`,
   `APIFY_TOKEN`) are set as System environment variables or prepend them in the
   PowerShell script.

---

## Environment Variables Reference

| Variable           | Description                                      |
|--------------------|--------------------------------------------------|
| `WP_URL`           | Base URL of your WordPress site, no trailing `/` |
| `WP_USER`          | WordPress username                               |
| `WP_APP_PASSWORD`  | WordPress application password (spaces OK)       |
| `APIFY_TOKEN`      | Apify API token from your Apify account settings |
| `YOUTUBE_API_KEY`  | (Optional) YouTube Data API v3 key               |

---

## File Layout

```
seo-blog-pipeline/
├── SKILL.md
├── README.md
├── LICENSE                 # MIT
├── .gitignore
├── config.example.json
├── run_pipeline.sh         # end-to-end wrapper (Linux/macOS)
├── run_pipeline.ps1        # end-to-end wrapper (Windows)
├── scripts/
│   ├── wp_publish.py       # media upload + post create + s