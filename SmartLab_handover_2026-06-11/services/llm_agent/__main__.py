"""Command-line entrypoint for the SmartLab LLM agent."""

from __future__ import annotations

import argparse
import json

from .agent import SmartLabAgent
from .config import AgentConfig


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="SmartLab local LLM agent")
    parser.add_argument("text", nargs="*", help="Text command. If omitted, starts interactive mode.")
    parser.add_argument("--no-tts", action="store_true", help="Do not publish the response to MQTT TTS.")
    parser.add_argument("--json", action="store_true", help="Print JSON results.")
    parser.add_argument("--serve", action="store_true", help="Run the HTTP API for RK1126B/text clients.")
    parser.add_argument("--host", help="HTTP listen host. Defaults to SMARTLAB_AGENT_HOST or 0.0.0.0.")
    parser.add_argument("--port", type=int, help="HTTP listen port. Defaults to SMARTLAB_AGENT_PORT or 8765.")
    parser.add_argument("--no-asr", action="store_true", help="Disable /api/audio ASR support.")
    args = parser.parse_args(argv)

    config = AgentConfig.from_env()
    if args.serve:
        from .http_api import run_agent_server

        run_agent_server(config, host=args.host, port=args.port, enable_asr=not args.no_asr)
        return 0

    agent = SmartLabAgent(config)
    if args.text:
        result = agent.handle_text(" ".join(args.text), speak=not args.no_tts)
        print_result(result, as_json=args.json)
        return 0 if result.success else 2

    print("SmartLab LLM Agent. 输入 quit 退出。")
    while True:
        try:
            text = input("你: ").strip()
        except EOFError:
            break
        if text.lower() in {"quit", "exit", "退出"}:
            break
        if not text:
            continue
        result = agent.handle_text(text, speak=not args.no_tts)
        print_result(result, as_json=args.json)
    return 0


def print_result(result, as_json: bool = False) -> None:
    if as_json:
        print(json.dumps(result.__dict__, ensure_ascii=False, default=str))
    else:
        print(f"助手: {result.spoken_text}")


if __name__ == "__main__":
    raise SystemExit(main())
