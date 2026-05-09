from __future__ import annotations

import argparse
import os
import sys

from .credentials import OpenAIKeyError, ensure_openai_api_key
from .tui import run_tui


def _default_agent_mode() -> str:
    return os.environ.get("MASTERTUI_AGENT", "openai").lower()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="mastertui",
        description="Terminal system monitor with an agent chat panel.",
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=2.0,
        help="refresh interval in seconds, default: 2.0",
    )
    parser.add_argument(
        "--agent",
        choices=("openai", "local"),
        default=_default_agent_mode(),
        help="agent backend to use, default: openai",
    )
    args = parser.parse_args(argv)
    if args.agent not in {"openai", "local"}:
        parser.error("MASTERTUI_AGENT must be 'openai' or 'local'")
    try:
        if args.agent == "openai":
            ensure_openai_api_key()
    except OpenAIKeyError as exc:
        print(f"mastertui: {exc}", file=sys.stderr)
        return 2
    run_tui(refresh_interval=max(0.5, args.interval), agent_mode=args.agent)
    return 0
