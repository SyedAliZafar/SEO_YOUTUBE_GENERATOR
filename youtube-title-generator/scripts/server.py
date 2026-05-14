"""
YouTube Metadata Server — FastAPI backend.
Run with: uv run scripts/server.py
Open:     http://localhost:8000
"""
import json
import os
import re
import sys
import uuid
from datetime import date
from pathlib import Path

import uvicorn
from dotenv import load_dotenv, set_key
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from openai import AsyncOpenAI
from pydantic import BaseModel

ENV_FILE = Path(__file__).parent.parent / ".env"
load_dotenv(ENV_FILE)

ROOT = Path(__file__).parent.parent
UI_FILE = ROOT / "ui" / "index.html"
OUTPUTS_DIR = ROOT / "outputs"
BACKLOG_FILE = OUTPUTS_DIR / "topic-backlog.json"
sys.path.insert(0, str(Path(__file__).parent))

from youtube_api import fetch_channels, format_channel_for_prompt
from run import (
    CHANNEL_PROFILE,
    DEEPSEEK_BASE_URL,
    MODEL_CREATIVE,
    MODEL_REASONER,
    PROMPTS_DIR,
    _extract_description,
    _extract_primary_keyword,
    read_file,
    read_prompt,
    save_output,
)

app = FastAPI(title="YouTube Metadata Generator")


def get_async_client() -> AsyncOpenAI:
    load_dotenv(ENV_FILE, override=True)
    api_key = os.environ.get("DEEPSEEK_API_KEY")
    if not api_key:
        raise HTTPException(status_code=500, detail="DEEPSEEK_API_KEY not set. Go to Settings tab and enter your key.")
    return AsyncOpenAI(api_key=api_key, base_url=DEEPSEEK_BASE_URL)


async def stream_deepseek_async(client: AsyncOpenAI, model: str, system: str, user: str):
    """Async generator — yields string tokens."""
    stream = await client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        stream=True,
    )
    async for chunk in stream:
        if chunk.choices and chunk.choices[0].delta.content:
            yield chunk.choices[0].delta.content


def sse(step: str, token: str) -> str:
    return f"data: {json.dumps({'step': step, 'token': token})}\n\n"


def sse_done(output_file: str) -> str:
    return f"data: {json.dumps({'step': 'done', 'output_file': output_file})}\n\n"


def sse_error(msg: str) -> str:
    return f"data: {json.dumps({'step': 'error', 'message': msg})}\n\n"


# ---------------------------------------------------------------------------
# Request models
# ---------------------------------------------------------------------------

class FullMetadataRequest(BaseModel):
    folder: str
    topic: str
    research: str = ""


class TopicClusterRequest(BaseModel):
    topic: str


class HookScorerRequest(BaseModel):
    titles: str


class SettingsRequest(BaseModel):
    api_key: str


class ChannelAnalysisRequest(BaseModel):
    channels: list[str]


class BacklogSaveRequest(BaseModel):
    topics: list[dict]


class BacklogStatusUpdate(BaseModel):
    status: str


class ContentBriefRequest(BaseModel):
    topic: str


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.get("/settings")
async def get_settings():
    load_dotenv(ENV_FILE, override=True)
    key = os.environ.get("DEEPSEEK_API_KEY", "")
    masked = f"sk-...{key[-4:]}" if len(key) > 8 else ("set" if key else "")
    return {"configured": bool(key), "masked": masked}


@app.post("/settings")
async def save_settings(req: SettingsRequest):
    key = req.api_key.strip()
    if not key:
        raise HTTPException(status_code=400, detail="API key cannot be empty")
    ENV_FILE.touch()
    set_key(str(ENV_FILE), "DEEPSEEK_API_KEY", key)
    os.environ["DEEPSEEK_API_KEY"] = key
    return {"ok": True}


@app.get("/")
async def serve_ui():
    if not UI_FILE.exists():
        raise HTTPException(status_code=404, detail="ui/index.html not found")
    return FileResponse(
        UI_FILE,
        media_type="text/html",
        headers={"Cache-Control": "no-store"},
    )


@app.get("/profile")
async def get_profile():
    if not CHANNEL_PROFILE.exists():
        return {"name": "Not configured", "raw": ""}
    raw = CHANNEL_PROFILE.read_text(encoding="utf-8")
    name = ""
    for line in raw.splitlines():
        if line.lower().startswith("channel name:"):
            name = line.split(":", 1)[-1].strip()
            break
    return {"name": name or "Your Channel", "raw": raw}


@app.get("/outputs")
async def list_outputs():
    OUTPUTS_DIR.mkdir(exist_ok=True)
    files = sorted(OUTPUTS_DIR.glob("*.md"), reverse=True)
    return [f.name for f in files]


@app.get("/outputs/{filename}")
async def download_output(filename: str):
    path = OUTPUTS_DIR / filename
    if not path.exists():
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(path, filename=filename, media_type="text/markdown")


@app.post("/generate/full-metadata")
async def generate_full_metadata(req: FullMetadataRequest):
    async def event_stream():
        try:
            client = get_async_client()
            channel_profile = read_file(CHANNEL_PROFILE)
            folder = Path(req.folder)

            if not folder.exists():
                yield sse_error(f"Folder not found: {req.folder}")
                return

            long_script_path = folder / "long-script.md"
            if not long_script_path.exists():
                yield sse_error("long-script.md not found in the specified folder")
                return

            long_script = long_script_path.read_text(encoding="utf-8")
            all_parts: list[str] = [f"# YouTube Metadata — {folder.name}\n\n"]

            # Step 1: keyword research (or use pre-written)
            if req.research:
                research_path = Path(req.research)
                kw_path = research_path / "keyword-brief.md"
                serp_path = research_path / "serp-brief.md"
                keyword_data = kw_path.read_text(encoding="utf-8") if kw_path.exists() else ""
                serp_data = serp_path.read_text(encoding="utf-8") if serp_path.exists() else ""
                yield sse("info", "Using pre-written research data")
            else:
                kw_system = f"{read_prompt('keyword-research')}\n\n---\n## Channel Profile\n{channel_profile}"
                kw_user = f"Topic: {req.topic}\n\nScript:\n{long_script}"
                keyword_parts: list[str] = []
                async for token in stream_deepseek_async(client, MODEL_CREATIVE, kw_system, kw_user):
                    yield sse("keyword-research", token)
                    keyword_parts.append(token)
                keyword_data = "".join(keyword_parts)
                all_parts.append(f"## Keyword Research\n{keyword_data}\n\n")

                # Step 2: SERP patterns
                primary_kw = _extract_primary_keyword(keyword_data)
                serp_system = f"{read_prompt('serp-patterns')}\n\n---\n## Channel Profile\n{channel_profile}"
                serp_user = f"Primary keyword: {primary_kw}"
                serp_parts: list[str] = []
                async for token in stream_deepseek_async(client, MODEL_CREATIVE, serp_system, serp_user):
                    yield sse("serp-patterns", token)
                    serp_parts.append(token)
                serp_data = "".join(serp_parts)
                all_parts.append(f"## SERP Patterns\n{serp_data}\n\n")

            # Step 3: long video metadata
            long_prompt = (
                read_prompt("long-metadata")
                .replace("{keyword_data}", keyword_data)
                .replace("{serp_data}", serp_data)
            )
            long_system = f"{long_prompt}\n\n---\n## Channel Profile\n{channel_profile}"
            long_user = f"Here is the long video script:\n\n{long_script}"
            long_parts: list[str] = []
            async for token in stream_deepseek_async(client, MODEL_CREATIVE, long_system, long_user):
                yield sse("long-metadata", token)
                long_parts.append(token)
            long_metadata = "".join(long_parts)
            all_parts.append(f"## Long Video\n{long_metadata}\n\n")

            # Step 4: shorts metadata
            for i in range(1, 6):
                short_path = folder / f"short-{i}.md"
                if not short_path.exists():
                    yield sse("info", f"short-{i}.md not found, skipping")
                    continue
                short_script = short_path.read_text(encoding="utf-8")
                short_prompt = read_prompt("short-metadata").replace("{keyword_data}", keyword_data)
                short_system = f"{short_prompt}\n\n---\n## Channel Profile\n{channel_profile}"
                short_user = f"Here is the script for Short {i}:\n\n{short_script}"
                short_parts: list[str] = []
                async for token in stream_deepseek_async(client, MODEL_CREATIVE, short_system, short_user):
                    yield sse(f"short-{i}", token)
                    short_parts.append(token)
                short_out = "".join(short_parts)
                all_parts.append(f"## Short {i}\n{short_out}\n\n")

            # Step 5: GEO optimize
            description = _extract_description(long_metadata)
            geo_system = f"{read_prompt('geo-optimize')}\n\n---\n## Channel Profile\n{channel_profile}"
            geo_user = f"Here is the YouTube description to optimize:\n\n{description}"
            geo_parts: list[str] = []
            async for token in stream_deepseek_async(client, MODEL_CREATIVE, geo_system, geo_user):
                yield sse("geo-optimize", token)
                geo_parts.append(token)
            geo_out = "".join(geo_parts)
            all_parts.append(f"## GEO-Optimized Description\n{geo_out}\n")

            out_path = save_output(folder.name, "".join(all_parts))
            yield sse_done(out_path.name)

        except Exception as e:
            yield sse_error(str(e))

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.post("/generate/topic-cluster")
async def generate_topic_cluster(req: TopicClusterRequest):
    async def event_stream():
        try:
            client = get_async_client()
            channel_profile = read_file(CHANNEL_PROFILE)
            system = f"{read_prompt('topic-cluster')}\n\n---\n## Channel Profile\n{channel_profile}"
            user = f"Map this psychology topic into a content cluster: {req.topic}"
            parts: list[str] = []
            async for token in stream_deepseek_async(client, MODEL_REASONER, system, user):
                yield sse("topic-cluster", token)
                parts.append(token)
            slug = f"cluster-{req.topic.lower().replace(' ', '-')}"
            out_path = save_output(slug, "".join(parts))
            yield sse_done(out_path.name)
        except Exception as e:
            yield sse_error(str(e))

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.post("/generate/hook-scorer")
async def generate_hook_scorer(req: HookScorerRequest):
    async def event_stream():
        try:
            client = get_async_client()
            channel_profile = read_file(CHANNEL_PROFILE)
            system = f"{read_prompt('hook-scorer')}\n\n---\n## Channel Profile\n{channel_profile}"
            user = f"Score these titles:\n\n{req.titles}"
            parts: list[str] = []
            async for token in stream_deepseek_async(client, MODEL_CREATIVE, system, user):
                yield sse("hook-scorer", token)
                parts.append(token)
            out_path = save_output("hook-scores", "".join(parts))
            yield sse_done(out_path.name)
        except Exception as e:
            yield sse_error(str(e))

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# ---------------------------------------------------------------------------
# Backlog helpers
# ---------------------------------------------------------------------------

def _load_backlog() -> list[dict]:
    OUTPUTS_DIR.mkdir(exist_ok=True)
    if not BACKLOG_FILE.exists():
        return []
    try:
        return json.loads(BACKLOG_FILE.read_text(encoding="utf-8"))
    except Exception:
        return []


def _save_backlog(topics: list[dict]) -> None:
    OUTPUTS_DIR.mkdir(exist_ok=True)
    BACKLOG_FILE.write_text(json.dumps(topics, indent=2, ensure_ascii=False), encoding="utf-8")


def _get_yt_api_key() -> str:
    load_dotenv(ENV_FILE, override=True)
    key = os.environ.get("GOOGLE_API_KEY", "")
    if not key:
        raise HTTPException(status_code=500, detail="GOOGLE_API_KEY not set in .env")
    return key


# ---------------------------------------------------------------------------
# Channel Research & Content Calendar routes
# ---------------------------------------------------------------------------

@app.post("/analyze/channels")
async def analyze_channels(req: ChannelAnalysisRequest):
    async def event_stream():
        try:
            yt_key = _get_yt_api_key()
            client = get_async_client()
            channel_profile = read_file(CHANNEL_PROFILE)

            handles = [h.strip() for h in req.channels if h.strip()]
            if not handles:
                yield sse_error("No channels provided")
                return

            # Fetch YouTube data for each channel
            yield sse("fetching", f"Fetching video data for {len(handles)} channel(s) via YouTube API...\n")
            channels_data = await fetch_channels(handles, yt_key)

            # Analyze each channel with DeepSeek
            all_analyses: list[str] = []
            analysis_system = read_prompt("channel-topic-analysis")

            for ch in channels_data:
                if "error" in ch:
                    yield sse(f"channel-{ch['handle']}", f"\n[{ch['handle']}] Error: {ch['error']}\n")
                    all_analyses.append(f"## {ch['handle']}\nError: {ch['error']}\n")
                    continue

                channel_text = format_channel_for_prompt(ch)
                parts: list[str] = []
                async for token in stream_deepseek_async(client, MODEL_CREATIVE, analysis_system, channel_text):
                    yield sse(f"channel-{ch['handle']}", token)
                    parts.append(token)
                analysis = "".join(parts)
                all_analyses.append(f"## Analysis: {ch['title']} ({ch['handle']})\n{analysis}\n")

            # Synthesize topic suggestions
            combined_analyses = "\n\n".join(all_analyses)
            suggestion_system = (
                f"{read_prompt('topic-suggestions')}\n\n"
                f"---\n## TheInnerWar Channel Profile\n{channel_profile}"
            )
            suggestion_user = f"Competitor channel analyses:\n\n{combined_analyses}"

            suggestion_parts: list[str] = []
            async for token in stream_deepseek_async(client, MODEL_CREATIVE, suggestion_system, suggestion_user):
                yield sse("topic-suggestions", token)
                suggestion_parts.append(token)
            suggestion_text = "".join(suggestion_parts)

            # Parse JSON topics and add to backlog
            json_match = re.search(r"\[[\s\S]*\]", suggestion_text)
            saved_count = 0
            if json_match:
                try:
                    new_topics = json.loads(json_match.group())
                    existing = _load_backlog()
                    today = date.today().isoformat()
                    for t in new_topics:
                        t["id"] = str(uuid.uuid4())
                        t["created_at"] = today
                        t["status"] = "new"
                        existing.append(t)
                    _save_backlog(existing)
                    saved_count = len(new_topics)
                except json.JSONDecodeError:
                    pass

            yield f"data: {json.dumps({'step': 'done', 'topics_saved': saved_count})}\n\n"

        except Exception as e:
            yield sse_error(str(e))

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/backlog")
async def get_backlog():
    return _load_backlog()


@app.post("/backlog")
async def save_to_backlog(req: BacklogSaveRequest):
    existing = _load_backlog()
    today = date.today().isoformat()
    for t in req.topics:
        t.setdefault("id", str(uuid.uuid4()))
        t.setdefault("created_at", today)
        t.setdefault("status", "new")
        existing.append(t)
    _save_backlog(existing)
    return {"saved": len(req.topics), "total": len(existing)}


@app.patch("/backlog/{topic_id}")
async def update_backlog_status(topic_id: str, req: BacklogStatusUpdate):
    valid = {"new", "scheduled", "used"}
    if req.status not in valid:
        raise HTTPException(status_code=400, detail=f"status must be one of {valid}")
    topics = _load_backlog()
    for t in topics:
        if t.get("id") == topic_id:
            t["status"] = req.status
            _save_backlog(topics)
            return {"ok": True}
    raise HTTPException(status_code=404, detail="Topic not found")


@app.delete("/backlog/{topic_id}")
async def delete_backlog_topic(topic_id: str):
    topics = _load_backlog()
    filtered = [t for t in topics if t.get("id") != topic_id]
    if len(filtered) == len(topics):
        raise HTTPException(status_code=404, detail="Topic not found")
    _save_backlog(filtered)
    return {"ok": True, "remaining": len(filtered)}


@app.post("/generate/from-backlog/{topic_id}")
async def generate_from_backlog(topic_id: str, req: FullMetadataRequest):
    """Run the full metadata pipeline with the topic pre-filled from the backlog."""
    topics = _load_backlog()
    topic_entry = next((t for t in topics if t.get("id") == topic_id), None)
    if not topic_entry:
        raise HTTPException(status_code=404, detail="Topic not found in backlog")

    # Mark as used
    topic_entry["status"] = "used"
    _save_backlog(topics)

    # Delegate to the existing full-metadata pipeline
    filled_req = FullMetadataRequest(
        folder=req.folder,
        topic=topic_entry.get("title", req.topic),
        research=req.research,
    )
    return await generate_full_metadata(filled_req)


@app.post("/generate/content-brief")
async def generate_content_brief(req: ContentBriefRequest):
    """Keyword research + SERP analysis + full pre-production brief. No script needed."""
    async def event_stream():
        try:
            client = get_async_client()
            channel_profile = read_file(CHANNEL_PROFILE)

            # Step 1: keyword research (topic only, no script)
            kw_system = f"{read_prompt('keyword-research')}\n\n---\n## Channel Profile\n{channel_profile}"
            kw_user = f"Topic: {req.topic}\n\nNo script available yet — generate keyword research based on the topic alone."
            kw_parts: list[str] = []
            async for token in stream_deepseek_async(client, MODEL_CREATIVE, kw_system, kw_user):
                yield sse("keyword-research", token)
                kw_parts.append(token)
            keyword_data = "".join(kw_parts)

            # Step 2: SERP patterns
            primary_kw = _extract_primary_keyword(keyword_data)
            serp_system = f"{read_prompt('serp-patterns')}\n\n---\n## Channel Profile\n{channel_profile}"
            serp_parts: list[str] = []
            async for token in stream_deepseek_async(client, MODEL_CREATIVE, serp_system, f"Primary keyword: {primary_kw}"):
                yield sse("serp-patterns", token)
                serp_parts.append(token)
            serp_data = "".join(serp_parts)

            # Step 3: content brief
            brief_system = f"{read_prompt('content-brief')}\n\n---\n## Channel Profile\n{channel_profile}"
            brief_user = (
                f"Topic: {req.topic}\n\n"
                f"Keyword Research:\n{keyword_data}\n\n"
                f"SERP Patterns:\n{serp_data}"
            )
            brief_parts: list[str] = []
            async for token in stream_deepseek_async(client, MODEL_CREATIVE, brief_system, brief_user):
                yield sse("content-brief", token)
                brief_parts.append(token)

            all_content = (
                f"# Content Brief — {req.topic}\n\n"
                f"## Keyword Research\n{keyword_data}\n\n"
                f"## SERP Patterns\n{serp_data}\n\n"
                f"## Pre-Production Brief\n{''.join(brief_parts)}\n"
            )
            slug = f"brief-{req.topic.lower().replace(' ', '-')[:40]}"
            out_path = save_output(slug, all_content)
            yield sse_done(out_path.name)

        except Exception as e:
            yield sse_error(str(e))

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


if __name__ == "__main__":
    print("Starting YouTube Metadata Generator...")
    print("Open: http://localhost:8000")
    uvicorn.run(app, host="0.0.0.0", port=8000)
