# YouTube Metadata Generator

Generates upload-ready YouTube metadata for a psychology channel using DeepSeek AI. Per upload cycle: 1 long video + 5 Shorts. Every run includes keyword research, SERP pattern analysis, and GEO optimization — automatically.

---

## Setup (one time)

**1. Install uv** (if not already):
```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

**2. Install dependencies** (from inside `youtube-title-generator/`):
```powershell
uv sync
```

**3. Set your DeepSeek API key:**
```powershell   
$env:DEEPSEEK_API_KEY = "your-key-here"
```

**4. Fill in your channel profile** — open [channel-profile.md](channel-profile.md) and fill in your details. This is injected into every prompt.

---

## Usage — Browser UI (recommended)

```powershell
uv run scripts/server.py
```

Open **http://localhost:8000** in your browser.

### Tab 1 — Full Metadata
Enter the path to your script folder and the video topic. Click **Generate All** to run the full 5-step pipeline:

1. Keyword Research → finds primary keyword + clusters
2. SERP Patterns → maps competing title formats
3. Long Video Metadata → title, description, tags, chapters, hashtags, filename
4. Shorts × 5 → hook, title, 2-line description, tags per Short
5. GEO Optimize → rewrites description for AI-engine citation

Output streams live. Download the `.md` file when done.

### Tab 2 — Topic Cluster
Enter a broad psychology topic. Returns a pillar video concept + 5 Shorts angles + suggested upload order.

### Tab 3 — Hook Scorer
Paste title candidates (one per line). Returns a ranked table with curiosity/emotion/specificity scores and rewrite suggestions for weak titles.

---

## Your Script Folder Structure (per upload cycle)

```
my-video/
├── long-script.md       ← full long video script
├── short-1.md           ← Short 1 script
├── short-2.md
├── short-3.md
├── short-4.md
└── short-5.md
```

---

## Usage — Main Repo Integration (optional upgrade)

When Claude Code is running, use `/seo:youtube-metadata` to replace the keyword research and SERP steps with real skill data (Ahrefs/Semrush if MCP connected):

```
/seo:youtube-metadata "attachment theory" --folder ./my-video/
```

This writes richer research files to `research/` and passes them to the generator automatically.

---

## Usage — Terminal Fallback

```powershell
# Full pipeline
uv run scripts/run.py full-metadata --folder ./my-video/ --topic "attachment theory"

# Topic cluster
uv run scripts/run.py topic-cluster --topic "narcissism"

# Hook scorer
uv run scripts/run.py hook-scorer --titles titles.txt

# With pre-written research (from /seo:youtube-metadata)
uv run scripts/run.py full-metadata --folder ./my-video/ --topic "attachment theory" --research ./research/2026-05-12-attachment-theory/
```

---

## Prompts (standalone use)

All prompt files work without the script — paste them directly into DeepSeek chat:

| File | Step | Model |
|---|---|---|
| [prompts/keyword-research.md](prompts/keyword-research.md) | Step 1 | deepseek-chat |
| [prompts/serp-patterns.md](prompts/serp-patterns.md) | Step 2 | deepseek-chat |
| [prompts/long-metadata.md](prompts/long-metadata.md) | Step 3 | deepseek-chat |
| [prompts/short-metadata.md](prompts/short-metadata.md) | Step 4 | deepseek-chat |
| [prompts/geo-optimize.md](prompts/geo-optimize.md) | Step 5 | deepseek-chat |
| [prompts/topic-cluster.md](prompts/topic-cluster.md) | Strategic | deepseek-reasoner |
| [prompts/hook-scorer.md](prompts/hook-scorer.md) | Scoring | deepseek-chat |

---

## What the tool produces vs what you handle

| Asset | Tool | You |
|---|---|---|
| Keyword research + SERP patterns | Yes (Step 1+2) | |
| Long video: title, description, tags, chapters, hashtags, filename | Yes (Step 3) | |
| Each Short: hook line, title, description, tags | Yes (Step 4) | |
| GEO-optimized description | Yes (Step 5) | |
| Video file (.mp4) | | Yes |
| Thumbnail image | | Yes |
| Captions / SRT | | Yes (or YouTube auto) |

---

See [context.md](context.md) for the full YouTube SEO framework this tool is built on.
