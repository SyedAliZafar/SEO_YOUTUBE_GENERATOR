"""
YouTube metadata CLI — terminal fallback when not using the browser UI.
Usage: uv run scripts/run.py --folder ./my-video/ --topic "attachment theory"
"""
import argparse
import os
import re
import sys
from datetime import date
from pathlib import Path

from openai import OpenAI

ROOT = Path(__file__).parent.parent
PROMPTS_DIR = ROOT / "prompts"
OUTPUTS_DIR = ROOT / "outputs"
CHANNEL_PROFILE = ROOT / "channel-profile.md"

DEEPSEEK_BASE_URL = "https://api.deepseek.com"
MODEL_CREATIVE = "deepseek-chat"
MODEL_REASONER = "deepseek-reasoner"


# ---------------------------------------------------------------------------
# Shared utilities (imported by server.py)
# ---------------------------------------------------------------------------

def read_file(path: Path) -> str:
    if not path.exists():
        print(f"ERROR: File not found: {path}", file=sys.stderr)
        sys.exit(1)
    return path.read_text(encoding="utf-8")


def read_prompt(name: str) -> str:
    return read_file(PROMPTS_DIR / f"{name}.md")


def read_channel_profile() -> str:
    return read_file(CHANNEL_PROFILE)


def save_output(slug: str, content: str) -> Path:
    OUTPUTS_DIR.mkdir(exist_ok=True)
    today = date.today().isoformat()
    out_path = OUTPUTS_DIR / f"{today}_{slug}.md"
    out_path.write_text(content, encoding="utf-8")
    return out_path


def get_client() -> OpenAI:
    api_key = os.environ.get("DEEPSEEK_API_KEY")
    if not api_key:
        print("ERROR: DEEPSEEK_API_KEY environment variable is not set.", file=sys.stderr)
        sys.exit(1)
    return OpenAI(api_key=api_key, base_url=DEEPSEEK_BASE_URL)


def stream_deepseek(client: OpenAI, model: str, system: str, user: str):
    """Sync generator — yields string tokens one at a time."""
    response = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        stream=True,
    )
    for chunk in response:
        if chunk.choices and chunk.choices[0].delta.content:
            yield chunk.choices[0].delta.content


# ---------------------------------------------------------------------------
# Pipeline steps (importable by server.py)
# ---------------------------------------------------------------------------

def run_keyword_research(client: OpenAI, channel_profile: str, topic: str, script: str) -> str:
    prompt = read_prompt("keyword-research")
    system = f"{prompt}\n\n---\n## Channel Profile\n{channel_profile}"
    user = f"Topic: {topic}\n\nScript:\n{script}"
    return "".join(stream_deepseek(client, MODEL_CREATIVE, system, user))


def run_serp_patterns(client: OpenAI, channel_profile: str, keyword_data: str) -> str:
    prompt = read_prompt("serp-patterns")
    primary_kw = _extract_primary_keyword(keyword_data)
    system = f"{prompt}\n\n---\n## Channel Profile\n{channel_profile}"
    user = f"Primary keyword: {primary_kw}"
    return "".join(stream_deepseek(client, MODEL_CREATIVE, system, user))


def run_long_metadata(
    client: OpenAI, channel_profile: str, script: str, keyword_data: str, serp_data: str
) -> str:
    prompt = read_prompt("long-metadata")
    system = (
        prompt
        .replace("{keyword_data}", keyword_data)
        .replace("{serp_data}", serp_data)
    )
    system = f"{system}\n\n---\n## Channel Profile\n{channel_profile}"
    user = f"Here is the long video script:\n\n{script}"
    return "".join(stream_deepseek(client, MODEL_CREATIVE, system, user))


def run_short_metadata(
    client: OpenAI, channel_profile: str, short_script: str, keyword_data: str, n: int
) -> str:
    prompt = read_prompt("short-metadata")
    system = prompt.replace("{keyword_data}", keyword_data)
    system = f"{system}\n\n---\n## Channel Profile\n{channel_profile}"
    user = f"Here is the script for Short {n}:\n\n{short_script}"
    return "".join(stream_deepseek(client, MODEL_CREATIVE, system, user))


def run_geo_optimize(client: OpenAI, channel_profile: str, description: str) -> str:
    prompt = read_prompt("geo-optimize")
    system = f"{prompt}\n\n---\n## Channel Profile\n{channel_profile}"
    user = f"Here is the YouTube description to optimize:\n\n{description}"
    return "".join(stream_deepseek(client, MODEL_CREATIVE, system, user))


def run_topic_cluster(client: OpenAI, channel_profile: str, topic: str) -> str:
    prompt = read_prompt("topic-cluster")
    system = f"{prompt}\n\n---\n## Channel Profile\n{channel_profile}"
    user = f"Map this psychology topic into a content cluster: {topic}"
    return "".join(stream_deepseek(client, MODEL_REASONER, system, user))


def run_hook_scorer(client: OpenAI, channel_profile: str, titles: str) -> str:
    prompt = read_prompt("hook-scorer")
    system = f"{prompt}\n\n---\n## Channel Profile\n{channel_profile}"
    user = f"Score these titles:\n\n{titles}"
    return "".join(stream_deepseek(client, MODEL_CREATIVE, system, user))


def _extract_primary_keyword(keyword_data: str) -> str:
    for line in keyword_data.splitlines():
        if line.strip() and not line.startswith("#") and not line.startswith("-"):
            return line.strip()
    return "psychology"


def _extract_description(long_metadata_output: str) -> str:
    """Pull the Description block out of the long-metadata output."""
    match = re.search(
        r"\*\*Description:\*\*\s*\n(.*?)(?=\n\*\*|\Z)", long_metadata_output, re.DOTALL
    )
    if match:
        return match.group(1).strip()
    return long_metadata_output


# ---------------------------------------------------------------------------
# Full pipeline (CLI mode — prints to terminal)
# ---------------------------------------------------------------------------

def full_pipeline_cli(folder: Path, topic: str, research_folder: Path | None = None) -> Path:
    client = get_client()
    channel_profile = read_channel_profile()

    long_script_path = folder / "long-script.md"
    long_script = read_file(long_script_path)

    sections: list[str] = [f"# YouTube Metadata — {folder.name}\n"]

    def _stream_print(label: str, generator) -> str:
        print(f"\n[{label}]\n{'─' * 60}")
        parts = []
        for token in generator:
            print(token, end="", flush=True)
            parts.append(token)
        print(f"\n{'─' * 60}")
        return "".join(parts)

    if research_folder:
        kw_path = research_folder / "keyword-brief.md"
        serp_path = research_folder / "serp-brief.md"
        keyword_data = kw_path.read_text(encoding="utf-8") if kw_path.exists() else ""
        serp_data = serp_path.read_text(encoding="utf-8") if serp_path.exists() else ""
        print(f"Using pre-written research from {research_folder}")
    else:
        # Step 1: keyword research
        kw_gen = stream_deepseek(
            client, MODEL_CREATIVE,
            f"{read_prompt('keyword-research')}\n\n---\n## Channel Profile\n{channel_profile}",
            f"Topic: {topic}\n\nScript:\n{long_script}",
        )
        keyword_data = _stream_print("Step 1/5 — Keyword Research", kw_gen)
        sections.append(f"## Keyword Research\n{keyword_data}\n")

        # Step 2: SERP patterns
        primary_kw = _extract_primary_keyword(keyword_data)
        serp_gen = stream_deepseek(
            client, MODEL_CREATIVE,
            f"{read_prompt('serp-patterns')}\n\n---\n## Channel Profile\n{channel_profile}",
            f"Primary keyword: {primary_kw}",
        )
        serp_data = _stream_print("Step 2/5 — SERP Patterns", serp_gen)
        sections.append(f"## SERP Patterns\n{serp_data}\n")

    # Step 3: long video metadata
    long_prompt = (
        read_prompt("long-metadata")
        .replace("{keyword_data}", keyword_data)
        .replace("{serp_data}", serp_data)
    )
    long_gen = stream_deepseek(
        client, MODEL_CREATIVE,
        f"{long_prompt}\n\n---\n## Channel Profile\n{channel_profile}",
        f"Here is the long video script:\n\n{long_script}",
    )
    long_metadata = _stream_print("Step 3/5 — Long Video Metadata", long_gen)
    sections.append(f"## Long Video\n{long_metadata}\n")

    # Step 4: shorts metadata
    for i in range(1, 6):
        short_path = folder / f"short-{i}.md"
        if not short_path.exists():
            print(f"WARNING: {short_path} not found, skipping Short {i}.")
            continue
        short_script = short_path.read_text(encoding="utf-8")
        short_prompt = read_prompt("short-metadata").replace("{keyword_data}", keyword_data)
        short_gen = stream_deepseek(
            client, MODEL_CREATIVE,
            f"{short_prompt}\n\n---\n## Channel Profile\n{channel_profile}",
            f"Here is the script for Short {i}:\n\n{short_script}",
        )
        short_out = _stream_print(f"Step 4/5 — Short {i}", short_gen)
        sections.append(f"## Short {i}\n{short_out}\n")

    # Step 5: GEO optimize description
    description = _extract_description(long_metadata)
    geo_gen = stream_deepseek(
        client, MODEL_CREATIVE,
        f"{read_prompt('geo-optimize')}\n\n---\n## Channel Profile\n{channel_profile}",
        f"Here is the YouTube description to optimize:\n\n{description}",
    )
    geo_out = _stream_print("Step 5/5 — GEO Optimize Description", geo_gen)
    sections.append(f"## GEO-Optimized Description\n{geo_out}\n")

    output = "\n".join(sections)
    out_path = save_output(folder.name, output)
    print(f"\nSaved to: {out_path}")
    return out_path


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="YouTube metadata generator — terminal mode.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    meta = sub.add_parser("full-metadata", help="Run full pipeline for 1 long + 5 shorts")
    meta.add_argument("--folder", type=Path, required=True)
    meta.add_argument("--topic", type=str, required=True)
    meta.add_argument("--research", type=Path, help="Pre-written research folder (skips steps 1+2)")

    cluster = sub.add_parser("topic-cluster", help="Map a topic into a content cluster")
    cluster.add_argument("--topic", type=str, required=True)

    scorer = sub.add_parser("hook-scorer", help="Score a list of title candidates")
    scorer.add_argument("--titles", type=Path, required=True)

    args = parser.parse_args()
    client = get_client()
    channel_profile = read_channel_profile()

    if args.cmd == "full-metadata":
        full_pipeline_cli(args.folder.resolve(), args.topic, args.research)

    elif args.cmd == "topic-cluster":
        result = run_topic_cluster(client, channel_profile, args.topic)
        slug = f"cluster-{args.topic.lower().replace(' ', '-')}"
        path = save_output(slug, result)
        print(f"\nSaved to: {path}")

    elif args.cmd == "hook-scorer":
        titles = read_file(args.titles.resolve())
        result = run_hook_scorer(client, channel_profile, titles)
        path = save_output("hook-scores", result)
        print(f"\nSaved to: {path}")


if __name__ == "__main__":
    main()
