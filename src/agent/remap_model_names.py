#!/usr/bin/env python3
"""Replace legacy inference model strings (name_1) with proxy allowlist ids (name_2)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# Mirrors docker/proxy/model_pairs.json "pairs" (name_1 -> name_2).
PAIRS: list[tuple[str, str]] = [
    ("deepseek-ai/DeepSeek-V3.2-TEE", "deepseek/deepseek-v3.2"),
    ("deepseek-ai/DeepSeek-V3.1-TEE", "deepseek/deepseek-chat-v3.1"),
    ("deepseek-ai/DeepSeek-V3-0324-TEE", "deepseek/deepseek-chat-v3-0324"),
    ("deepseek-ai/DeepSeek-R1-0528-TEE", "deepseek/deepseek-r1-0528"),
    ("Qwen/Qwen3-32B-TEE", "qwen/qwen3-32b"),
    ("Qwen/Qwen3.5-397B-A17B-TEE", "qwen/qwen3.5-397b-a17b"),
    ("Qwen/Qwen3.6-27B-TEE", "qwen/qwen3.6-27b"),
    ("google/gemma-4-31B-turbo-TEE", "google/gemma-4-31b-it"),
    ("zai-org/GLM-5-TEE", "z-ai/glm-5"),
    ("zai-org/GLM-5.1-TEE", "z-ai/glm-5.1"),
    ("moonshotai/Kimi-K2.5-TEE", "moonshotai/kimi-k2.5"),
    ("moonshotai/Kimi-K2.6-TEE", "moonshotai/kimi-k2.6"),
    ("MiniMaxAI/MiniMax-M2.5-TEE", "minimax/minimax-m2.5"),
    ("XiaomiMiMo/MiMo-V2-Flash-TEE", "xiaomi/mimo-v2-flash"),
    ("openai/gpt-oss-120b-TEE", "openai/gpt-oss-120b"),
]

# Longest name_1 first so shorter ids cannot partially match inside longer ones.
_ORDERED = sorted(PAIRS, key=lambda p: len(p[0]), reverse=True)
_NAME_1 = {a for a, _ in PAIRS}


def remap_text(text: str) -> tuple[str, dict[str, int]]:
    counts: dict[str, int] = {}
    out = text
    for name_1, name_2 in _ORDERED:
        n = out.count(name_1)
        if n:
            counts[name_1] = n
            out = out.replace(name_1, name_2)
    return out, counts


def process_file(path: Path, *, dry_run: bool) -> bool:
    original = path.read_text(encoding="utf-8")
    updated, counts = remap_text(original)
    if updated == original:
        return False
    detail = ", ".join(f"{k!r} x{v}" for k, v in sorted(counts.items()))
    print(f"{path}: {detail}")
    if not dry_run:
        path.write_text(updated, encoding="utf-8")
    return True


def default_targets(agent_dir: Path) -> list[Path]:
    here = agent_dir.resolve()
    skip = {here / "remap_model_names.py"}
    return sorted(
        p
        for p in here.glob("agent_*.py")
        if p.is_file() and p not in skip
    )


def main(argv: list[str] | None = None) -> int:
    agent_dir = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(
        description="Rewrite name_1 model strings to name_2 in agent sources.",
    )
    parser.add_argument(
        "paths",
        nargs="*",
        type=Path,
        help="Files to update (default: agent_*.py in this directory)",
    )
    parser.add_argument(
        "-n",
        "--dry-run",
        action="store_true",
        help="Print changes without writing files",
    )
    args = parser.parse_args(argv)

    paths = [p.resolve() for p in args.paths] if args.paths else default_targets(agent_dir)
    if not paths:
        print("No files to process.", file=sys.stderr)
        return 1

    changed = 0
    for path in paths:
        if not path.is_file():
            print(f"skip (not a file): {path}", file=sys.stderr)
            continue
        if process_file(path, dry_run=args.dry_run):
            changed += 1

    label = "would update" if args.dry_run else "updated"
    print(f"{label} {changed} file(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
