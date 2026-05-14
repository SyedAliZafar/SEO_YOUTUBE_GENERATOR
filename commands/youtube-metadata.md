---
name: youtube-metadata
description: Full YouTube metadata pipeline — keyword research + SERP analysis (main repo skills) + DeepSeek metadata generation + GEO optimization for 1 long video + 5 Shorts. Upgrades steps 1+2 with live skill data vs. DeepSeek-only mode.
argument-hint: "\"<topic>\" --folder <path-to-script-folder>"
parameters:
  - name: topic
    type: string
    required: true
    description: The psychology topic for this video (used for keyword research + SERP analysis)
  - name: folder
    type: string
    required: true
    description: Path to folder containing long-script.md and short-1.md … short-5.md
---

# YouTube Metadata Command

Orchestrates the full YouTube metadata pipeline using main repo SEO/GEO skills for research, then hands off to the DeepSeek-powered generator for metadata production.

## Route

`keyword-research` → `serp-analysis` → `youtube-title-generator/scripts/server.py` (or run.py) → `memory-management`

## Steps

1. Run `keyword-research` skill for `<topic>`:
   - Use the psychology channel context from `youtube-title-generator/channel-profile.md`
   - Extract: primary keyword, keyword clusters, long-tail variants, terms to avoid

2. Write keyword findings to file:
   - Path: `youtube-title-generator/research/YYYY-MM-DD-<topic-slug>/keyword-brief.md`
   - Use the Write tool to save the skill output directly

3. Run `serp-analysis` skill for the primary keyword identified in step 1:
   - Focus on YouTube SERP patterns for psychology content
   - Extract: dominant title formats, content type, PAA angles, patterns to avoid

4. Write SERP findings to file:
   - Path: `youtube-title-generator/research/YYYY-MM-DD-<topic-slug>/serp-brief.md`
   - Use the Write tool to save the skill output directly

5. Run the metadata generator with pre-written research:
   ```
   uv run scripts/run.py full-metadata --folder <folder> --topic "<topic>" --research youtube-title-generator/research/YYYY-MM-DD-<topic-slug>/
   ```
   Run from inside `youtube-title-generator/` directory.
   This skips DeepSeek keyword/SERP steps and uses the richer skill data instead.

6. Run `memory-management`:
   - Log to `memory/hot-cache.md`: topic covered, primary keyword, upload date
   - This prevents the `topic-cluster` prompt from suggesting already-covered topics

## Output

- Research files: `youtube-title-generator/research/YYYY-MM-DD-<slug>/`
- Final metadata: `youtube-title-generator/outputs/YYYY-MM-DD_<folder-name>.md`
- Memory entry: `memory/hot-cache.md`

## Notes

- If the browser UI (`uv run scripts/server.py`) is already running, the output file will appear in the UI's outputs list automatically
- The `--research` flag in run.py skips steps 1+2, so the richer skill data from steps 1–4 above replaces what DeepSeek would have generated independently
- MCP integrations (Ahrefs, Semrush via `.mcp.json`) are used automatically by `keyword-research` and `serp-analysis` if configured — no extra steps needed
