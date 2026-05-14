"""YouTube Data API v3 helpers — async, quota-friendly.

Quota cost per channel: ~3 units (channel resolve + playlist items + video stats).
At 5 channels: ~15 units. Daily free limit: 10,000 units.
"""
import httpx

YT_BASE = "https://www.googleapis.com/youtube/v3"


async def resolve_channel(handle: str, api_key: str) -> dict | None:
    """@handle → {channel_id, title, uploads_playlist_id} or None if not found."""
    clean = handle.lstrip("@")
    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.get(
            f"{YT_BASE}/channels",
            params={
                "part": "id,snippet,contentDetails",
                "forHandle": clean,
                "key": api_key,
            },
        )
        r.raise_for_status()
        items = r.json().get("items", [])
        if not items:
            return None
        item = items[0]
        return {
            "handle": handle,
            "channel_id": item["id"],
            "title": item["snippet"]["title"],
            "uploads_playlist_id": item["contentDetails"]["relatedPlaylists"]["uploads"],
        }


async def fetch_top_videos(uploads_playlist_id: str, api_key: str, max_results: int = 50) -> list[dict]:
    """Get recent uploads then sort by viewCount descending. ~2 quota units."""
    async with httpx.AsyncClient(timeout=15) as client:
        # 1 quota unit: get video IDs from uploads playlist
        r = await client.get(
            f"{YT_BASE}/playlistItems",
            params={
                "part": "contentDetails",
                "playlistId": uploads_playlist_id,
                "maxResults": min(max_results, 50),
                "key": api_key,
            },
        )
        r.raise_for_status()
        items = r.json().get("items", [])
        video_ids = [i["contentDetails"]["videoId"] for i in items]
        if not video_ids:
            return []

        # 1 quota unit: get stats + snippet for those video IDs
        r2 = await client.get(
            f"{YT_BASE}/videos",
            params={
                "part": "snippet,statistics",
                "id": ",".join(video_ids),
                "key": api_key,
            },
        )
        r2.raise_for_status()
        videos = []
        for v in r2.json().get("items", []):
            stats = v.get("statistics", {})
            snippet = v.get("snippet", {})
            videos.append({
                "title": snippet.get("title", ""),
                "published_at": snippet.get("publishedAt", "")[:10],
                "tags": snippet.get("tags", [])[:10],
                "views": int(stats.get("viewCount", 0)),
                "likes": int(stats.get("likeCount", 0)),
                "video_id": v["id"],
            })

    return sorted(videos, key=lambda x: x["views"], reverse=True)


async def fetch_channels(handles: list[str], api_key: str) -> list[dict]:
    """Resolve and fetch top videos for each handle. Returns list of channel dicts."""
    results = []
    for handle in handles:
        try:
            channel = await resolve_channel(handle, api_key)
            if not channel:
                results.append({"handle": handle, "error": "Channel not found"})
                continue
            videos = await fetch_top_videos(channel["uploads_playlist_id"], api_key)
            results.append({
                "handle": handle,
                "title": channel["title"],
                "channel_id": channel["channel_id"],
                "top_videos": videos,
            })
        except httpx.HTTPStatusError as e:
            results.append({"handle": handle, "error": f"API error {e.response.status_code}: {e.response.text[:200]}"})
        except Exception as e:
            results.append({"handle": handle, "error": str(e)})
    return results


def format_channel_for_prompt(channel: dict) -> str:
    """Format channel data as compact text for the analysis prompt."""
    if "error" in channel:
        return f"Channel: {channel['handle']}\nError: {channel['error']}\n"

    lines = [
        f"Channel: {channel['title']} ({channel['handle']})",
        f"Top {len(channel['top_videos'])} videos by views:",
        "",
    ]
    for i, v in enumerate(channel["top_videos"][:20], 1):
        views_k = f"{v['views'] // 1000}K" if v["views"] >= 1000 else str(v["views"])
        tags_str = ", ".join(v["tags"][:5]) if v["tags"] else "no tags"
        lines.append(f"{i}. [{views_k} views] {v['title']}")
        lines.append(f"   Tags: {tags_str} | Published: {v['published_at']}")

    return "\n".join(lines)
