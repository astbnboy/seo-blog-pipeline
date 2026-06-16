# run_pipeline.ps1 — end-to-end SEO blog pipeline (Windows PowerShell).
# Requires: WP_URL, WP_USER, WP_APP_PASSWORD, APIFY_TOKEN as environment variables.
$ErrorActionPreference = "Stop"
$CONFIG = if ($env:CONFIG) { $env:CONFIG } else { "config.json" }
$tmp = New-Item -ItemType Directory -Path ([System.IO.Path]::GetTempPath()) -Name ("seo_" + [guid]::NewGuid())

try {
    # 1. Next silo + researched topic.
    $CATEGORY = (python scripts\topic_ledger.py --next-category --config $CONFIG).Trim()
    $TOPIC = (python scripts\serp_research.py --category $CATEGORY --config $CONFIG |
              Select-String '^CHOSEN_TOPIC: ' | ForEach-Object { $_.Line -replace '^CHOSEN_TOPIC: ', '' })
    if (-not $TOPIC) { Write-Host "no uncovered topic found for $CATEGORY"; exit 0 }
    Write-Host "Category: $CATEGORY"
    Write-Host "Topic:    $TOPIC"

    # 2. Generate the draft.
    python scripts\generate_post.py --topic $TOPIC --category $CATEGORY --config $CONFIG --output "$tmp\post_body.html"

    # 3. Featured image (optional).
    python scripts\image_stub.py --topic $TOPIC --out "$tmp\featured.jpg" --fallback assets\placeholder.jpg

    # 4. Verify internal links.
    $SLUGS = (python scripts\extract_slugs.py "$tmp\post_body.html").Trim()
    if ($SLUGS) { python scripts\wp_publish.py check-slugs --slugs $SLUGS }

    # 5. Publish.
    if (Test-Path "$tmp\featured.jpg") {
        python scripts\wp_publish.py publish --title $TOPIC --content "$tmp\post_body.html" --category $CATEGORY --image "$tmp\featured.jpg" --image-alt "Image for: $TOPIC"
    } else {
        python scripts\wp_publish.py publish --title $TOPIC --content "$tmp\post_body.html" --category $CATEGORY
    }

    # 6. Log + advance rotation.
    python scripts\topic_ledger.py --log --category $CATEGORY --topic $TOPIC --config $CONFIG
    Write-Host "Done."
}
finally {
    Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue
}
