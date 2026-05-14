# How to Run

## First time (do this once)

**Step 1 — Install uv**
Open PowerShell and run:
```
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```
Close and reopen PowerShell after this.

**Step 2 — Install dependencies**
Navigate to this folder in PowerShell, then run:
```
uv sync
```

**Step 3 — Start the server**
```
uv run scripts/server.py
```

**Step 4 — Open the app**
Go to http://localhost:8000 in your browser.

**Step 5 — Enter your API key**
Click the **Settings** tab → paste your DeepSeek API key → click Save Key.
Done. The key is saved locally and you never need to enter it again.

**Step 6 — Fill in your channel profile**
Open `channel-profile.md` in any text editor and fill in your channel name, audience, and tone.

---

## Every time after that

1. Open PowerShell in this folder
2. Run: `uv run scripts/server.py`
3. Open: http://localhost:8000

---

## Generate metadata for a video

1. Put your scripts in a folder:
   ```
   my-video/
   ├── long-script.md
   ├── short-1.md
   ├── short-2.md
   ├── short-3.md
   ├── short-4.md
   └── short-5.md
   ```

2. In the app → **Full Metadata** tab:
   - Folder path: paste the full path to your folder
   - Topic: type the video topic (e.g. `attachment theory`)
   - Click **Generate All**

3. Watch the 5 steps stream live. Click **Download .md** when done.

4. Copy-paste into YouTube Studio.

---

## Other tools in the app

- **Topic Cluster** tab — enter a psychology topic, get a content plan: 1 pillar video + 5 Shorts angles
- **Hook Scorer** tab — paste title ideas, get them ranked with rewrite suggestions
