from __future__ import annotations

import json
import os
import textwrap
import urllib.error
import urllib.request

from .credentials import OpenAIKeyError
from .monitor import Snapshot


class Agent:
    def __init__(self, mode: str = "openai") -> None:
        self.mode = mode.lower()
        if self.mode not in {"openai", "local"}:
            raise ValueError(f"unsupported agent mode: {mode}")

    @staticmethod
    def require_openai_key(mode: str = "openai") -> None:
        if mode.lower() == "openai" and not os.environ.get("OPENAI_API_KEY"):
            raise OpenAIKeyError(
                "OPENAI_API_KEY is required for OpenAI agent mode. "
                "Run mastertui interactively to save one or run with --agent local."
            )

    def answer(self, prompt: str, snapshot: Snapshot) -> str:
        if self.mode == "openai":
            self.require_openai_key(self.mode)
            return OpenAIAgent().answer(prompt, snapshot)
        return LocalAgent().answer(prompt, snapshot)


class LocalAgent:
    def answer(self, prompt: str, snapshot: Snapshot) -> str:
        issues: list[str] = []
        if snapshot.cpu_percent >= 85:
            issues.append(f"CPU is high at {snapshot.cpu_percent:.0f}%.")
        if snapshot.memory_percent >= 85:
            issues.append(f"Memory pressure is high at {snapshot.memory_percent:.0f}%.")
        if snapshot.disk_percent >= 90:
            issues.append(f"Disk usage is high at {snapshot.disk_percent:.0f}%.")
        if snapshot.battery.percent is not None and snapshot.battery.percent <= 20:
            issues.append(f"Battery is low at {snapshot.battery.percent:.0f}% and {snapshot.battery.status}.")
        if snapshot.network.rx_rate + snapshot.network.tx_rate > 10 * 1024 * 1024:
            issues.append("Network throughput is elevated.")
        if snapshot.gpu.utilization_percent is not None and snapshot.gpu.utilization_percent >= 85:
            issues.append(f"GPU utilization is high at {snapshot.gpu.utilization_percent:.0f}%.")

        top_processes = snapshot.processes[:5]
        process_lines = [
            f"{proc.command} (pid {proc.pid}) CPU {proc.cpu_percent:.1f}% MEM {proc.mem_percent:.1f}%"
            for proc in top_processes
        ]

        lowered = prompt.lower()
        if any(word in lowered for word in ("why", "slow", "lag", "hot", "fan", "issue", "problem")):
            lead = "The main pressure points I see are:"
        elif any(word in lowered for word in ("process", "cpu", "memory", "network", "battery", "gpu")):
            lead = "Current snapshot:"
        else:
            lead = "I can read the current system snapshot. Here is the useful part:"

        if not issues:
            issues.append("No obvious resource bottleneck is visible in this snapshot.")

        lines = [
            lead,
            *[f"- {issue}" for issue in issues],
        ]
        if process_lines:
            lines.extend(["- Top processes:", *[f"  {line}" for line in process_lines]])
        else:
            lines.append("- Top processes are unavailable from the current process sampler.")
        lines.extend(
            [
                f"- Network: down {_human_rate(snapshot.network.rx_rate)}, up {_human_rate(snapshot.network.tx_rate)}.",
                f"- Load average: {snapshot.load_avg[0]:.2f}, {snapshot.load_avg[1]:.2f}, {snapshot.load_avg[2]:.2f}.",
            ]
        )
        return "\n".join(lines)


class OpenAIAgent:
    def answer(self, prompt: str, snapshot: Snapshot) -> str:
        api_key = os.environ.get("OPENAI_API_KEY")
        if not api_key:
            raise RuntimeError("OPENAI_API_KEY is not set")
        model = os.environ.get("OPENAI_MODEL", "gpt-4.1-mini")
        web_search_enabled = _web_search_enabled()
        payload = {
            "model": model,
            "input": [
                {
                    "role": "system",
                    "content": (
                        "You are a concise desktop performance assistant. "
                        "Use the monitoring snapshot to identify likely bottlenecks, "
                        "name the relevant processes, and suggest practical next steps. "
                        "When the user asks for current information, recent software "
                        "issues, documentation, release notes, prices, news, or anything "
                        "that may have changed recently, use web search. Do not include "
                        "source links, URLs, or a sources section unless the user asks for them."
                    ),
                },
                {
                    "role": "user",
                    "content": f"User question: {prompt}\n\nMonitoring snapshot:\n{snapshot_to_text(snapshot)}",
                },
            ],
        }
        if web_search_enabled:
            payload["tools"] = [{"type": os.environ.get("OPENAI_WEB_SEARCH_TOOL", "web_search")}]
            payload["tool_choice"] = "auto"
        request = urllib.request.Request(
            "https://api.openai.com/v1/responses",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                data = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            if web_search_enabled and _looks_like_web_search_error(exc.code, body):
                return self._answer_without_web_search(prompt, snapshot, body)
            raise RuntimeError(f"API returned HTTP {exc.code}: {body[:300]}") from exc
        text = _extract_response_text(data)
        return text or "The agent returned an empty response."

    def _answer_without_web_search(self, prompt: str, snapshot: Snapshot, web_error: str) -> str:
        previous = os.environ.get("MASTERTUI_WEB_SEARCH")
        os.environ["MASTERTUI_WEB_SEARCH"] = "0"
        try:
            answer = self.answer(prompt, snapshot)
        finally:
            if previous is None:
                os.environ.pop("MASTERTUI_WEB_SEARCH", None)
            else:
                os.environ["MASTERTUI_WEB_SEARCH"] = previous
        detail = _compact_error(web_error)
        return f"{answer}\n\nWeb search was unavailable for this request: {detail}"


def snapshot_to_text(snapshot: Snapshot) -> str:
    process_lines = "\n".join(
        f"- pid={proc.pid} cpu={proc.cpu_percent:.1f}% mem={proc.mem_percent:.1f}% "
        f"state={proc.state} command={proc.command}"
        for proc in snapshot.processes[:15]
    )
    return textwrap.dedent(
        f"""
        CPU normalized: {snapshot.cpu_percent:.1f}%
        CPU total across cores: {snapshot.cpu_total_percent:.1f}%
        Load average: {snapshot.load_avg[0]:.2f}, {snapshot.load_avg[1]:.2f}, {snapshot.load_avg[2]:.2f}
        Memory: {_human_bytes(snapshot.memory_used)} / {_human_bytes(snapshot.memory_total)} ({snapshot.memory_percent:.1f}%)
        Disk: {_human_bytes(snapshot.disk_used)} / {_human_bytes(snapshot.disk_total)} ({snapshot.disk_percent:.1f}%)
        Battery: {snapshot.battery.percent if snapshot.battery.percent is not None else "N/A"}%, {snapshot.battery.status}
        Network: down {_human_rate(snapshot.network.rx_rate)}, up {_human_rate(snapshot.network.tx_rate)}
        GPU: {snapshot.gpu.label}, utilization {snapshot.gpu.utilization_percent if snapshot.gpu.utilization_percent is not None else "N/A"}%, {snapshot.gpu.detail}
        Top processes:
        {process_lines}
        """
    ).strip()


def _extract_response_text(data: dict) -> str:
    if isinstance(data.get("output_text"), str):
        return data["output_text"].strip()
    chunks: list[str] = []
    for item in data.get("output", []):
        for content in item.get("content", []):
            if content.get("type") in {"output_text", "text"} and isinstance(content.get("text"), str):
                chunks.append(content["text"])
    return "\n".join(chunks).strip()


def _web_search_enabled() -> bool:
    value = os.environ.get("MASTERTUI_WEB_SEARCH", "1").strip().lower()
    return value not in {"0", "false", "no", "off"}


def _looks_like_web_search_error(status: int, body: str) -> bool:
    lowered = body.lower()
    return status == 400 and "web_search" in lowered


def _compact_error(body: str) -> str:
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        return body[:240]
    error = data.get("error", data)
    if isinstance(error, dict):
        message = error.get("message")
        if isinstance(message, str):
            return message[:240]
    return body[:240]


def _human_bytes(value: float) -> str:
    units = ["B", "KiB", "MiB", "GiB", "TiB"]
    number = float(value)
    for unit in units:
        if abs(number) < 1024.0 or unit == units[-1]:
            return f"{number:.1f} {unit}"
        number /= 1024.0
    return f"{number:.1f} TiB"


def _human_rate(value: float) -> str:
    return f"{_human_bytes(value)}/s"
