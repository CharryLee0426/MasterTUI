from __future__ import annotations

import curses
import threading
import time
from collections import deque
from dataclasses import dataclass

from .agent import Agent
from .monitor import Snapshot, SystemMonitor


QUICK_ACTIONS = [
    ("/help", "show quick actions"),
    ("/clear", "clear chat history"),
    ("/refresh", "refresh the system snapshot"),
    ("/exit", "exit mastertui"),
    ("/quit", "exit mastertui"),
    ("/q", "exit mastertui"),
    ("/?", "show quick actions"),
]


@dataclass
class ChatMessage:
    role: str
    text: str


@dataclass
class WrappedChatLine:
    role: str
    text: str


def run_tui(refresh_interval: float = 2.0, agent_mode: str = "openai") -> None:
    curses.wrapper(lambda stdscr: App(stdscr, refresh_interval, agent_mode).run())


class App:
    def __init__(self, stdscr: curses.window, refresh_interval: float, agent_mode: str) -> None:
        self.stdscr = stdscr
        self.refresh_interval = refresh_interval
        self.monitor = SystemMonitor()
        self.agent = Agent(agent_mode)
        self.snapshot: Snapshot | None = None
        self.last_refresh = 0.0
        self.focus = "input"
        self.input_text = ""
        self.process_scroll = 0
        self.chat_scroll = 0
        self.messages: deque[ChatMessage] = deque(maxlen=40)
        self.messages.append(ChatMessage("agent", "Ask about CPU, memory, battery, network, GPU, or top processes. Type /help for quick actions."))
        self.agent_busy = False
        self.agent_lock = threading.Lock()

    def run(self) -> None:
        curses.curs_set(1)
        self.stdscr.nodelay(True)
        self.stdscr.keypad(True)
        self._init_colors()
        while True:
            now = time.time()
            if now - self.last_refresh >= self.refresh_interval or self.snapshot is None:
                self.snapshot = self.monitor.snapshot()
                self.last_refresh = now
            self._draw()
            key = self.stdscr.getch()
            if key == -1:
                time.sleep(0.05)
                continue
            if not self._handle_key(key):
                break

    def _init_colors(self) -> None:
        curses.start_color()
        curses.use_default_colors()
        curses.init_pair(1, curses.COLOR_CYAN, -1)
        curses.init_pair(2, curses.COLOR_GREEN, -1)
        curses.init_pair(3, curses.COLOR_YELLOW, -1)
        curses.init_pair(4, curses.COLOR_RED, -1)
        curses.init_pair(5, curses.COLOR_MAGENTA, -1)
        curses.init_pair(6, curses.COLOR_WHITE, curses.COLOR_BLUE)

    def _handle_key(self, key: int) -> bool:
        if key in (ord("q"), 27):
            return False
        if key == 9:
            if self.focus == "input" and self._accept_quick_action_suggestion():
                return True
            self.focus = "processes" if self.focus == "input" else "input"
            return True
        if key in (curses.KEY_PPAGE,):
            self._scroll_chat_page(-1)
            return True
        if key in (curses.KEY_NPAGE,):
            self._scroll_chat_page(1)
            return True
        if key == curses.KEY_HOME:
            self.chat_scroll = self._max_chat_scroll()
            return True
        if key == curses.KEY_END:
            self.chat_scroll = 0
            return True
        if self.focus == "processes":
            if key == curses.KEY_DOWN:
                self.process_scroll += 1
            elif key == curses.KEY_UP:
                self.process_scroll = max(0, self.process_scroll - 1)
            return True
        if key == curses.KEY_UP:
            self.chat_scroll = min(self._max_chat_scroll(), self.chat_scroll + 1)
            return True
        if key == curses.KEY_DOWN:
            self.chat_scroll = max(0, self.chat_scroll - 1)
            return True
        if key in (curses.KEY_ENTER, 10, 13):
            return self._send_prompt()
        elif key in (curses.KEY_BACKSPACE, 127, 8):
            self.input_text = self.input_text[:-1]
        elif key == 21:
            self.input_text = ""
        elif 32 <= key <= 126:
            self.input_text += chr(key)
        return True

    def _send_prompt(self) -> bool:
        prompt = self.input_text.strip()
        if not prompt:
            return True
        self.input_text = ""
        if prompt.startswith("/"):
            return self._handle_quick_action(prompt)
        if self.agent_busy or self.snapshot is None:
            return True
        snapshot = self.snapshot
        self.messages.append(ChatMessage("user", prompt))
        self.messages.append(ChatMessage("agent", "Thinking..."))
        self.chat_scroll = 0
        self.agent_busy = True

        def worker() -> None:
            try:
                answer = self.agent.answer(prompt, snapshot)
            except Exception as exc:
                answer = f"Agent error: {exc}"
            with self.agent_lock:
                if self.messages and self.messages[-1].text == "Thinking...":
                    self.messages.pop()
                self.messages.append(ChatMessage("agent", answer))
                self.chat_scroll = 0
                self.agent_busy = False

        threading.Thread(target=worker, daemon=True).start()
        return True

    def _handle_quick_action(self, prompt: str) -> bool:
        command, _, _ = prompt.partition(" ")
        command = command.lower()
        if command in {"/exit", "/quit", "/q"}:
            return False
        if command in {"/help", "/?"}:
            self.messages.append(ChatMessage("user", prompt))
            self.messages.append(ChatMessage("agent", _quick_action_help()))
            self.chat_scroll = 0
            return True
        if command == "/clear":
            self.messages.clear()
            self.messages.append(ChatMessage("agent", "Chat cleared. Type /help for quick actions."))
            self.chat_scroll = 0
            return True
        if command == "/refresh":
            self.snapshot = self.monitor.snapshot()
            self.last_refresh = time.time()
            self.messages.append(ChatMessage("user", prompt))
            self.messages.append(ChatMessage("agent", "Snapshot refreshed."))
            self.chat_scroll = 0
            return True
        self.messages.append(ChatMessage("user", prompt))
        self.messages.append(ChatMessage("agent", f"Unknown quick action: {command}. Type /help for available actions."))
        self.chat_scroll = 0
        return True

    def _accept_quick_action_suggestion(self) -> bool:
        suggestions = _quick_action_suggestions(self.input_text)
        if not suggestions:
            return False
        self.input_text = suggestions[0][0]
        return True

    def _draw(self) -> None:
        self.stdscr.erase()
        height, width = self.stdscr.getmaxyx()
        if height < 18 or width < 70:
            self._addstr(0, 0, "mastertui needs at least 70x18 terminal cells.", curses.color_pair(4))
            self.stdscr.refresh()
            return
        snapshot = self.snapshot
        if snapshot is None:
            return

        top_h = 8
        chat_h = max(6, height // 3)
        proc_h = height - top_h - chat_h - 2
        self._draw_header(0, width, snapshot)
        self._draw_metrics(2, width, snapshot)
        self._draw_processes(top_h, proc_h, width, snapshot)
        self._draw_chat(top_h + proc_h, chat_h + 2, width)
        self.stdscr.refresh()

    def _draw_header(self, y: int, width: int, snapshot: Snapshot) -> None:
        title = " mastertui "
        status = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(snapshot.timestamp))
        self._addstr(y, 0, title.ljust(width), curses.color_pair(6) | curses.A_BOLD)
        self._addstr(y, max(0, width - len(status) - 1), status, curses.color_pair(6))
        help_text = " q quit | /help actions | Tab focus | Enter ask | Up/Down chat | PgUp/PgDn chat | Ctrl+U clear "
        self._addstr(y + 1, 0, help_text[: width - 1], curses.color_pair(1))

    def _draw_metrics(self, y: int, width: int, snapshot: Snapshot) -> None:
        columns = [
            ("CPU", f"{snapshot.cpu_percent:5.1f}%", snapshot.cpu_percent),
            ("MEM", f"{snapshot.memory_percent:5.1f}%", snapshot.memory_percent),
            ("DISK", f"{snapshot.disk_percent:5.1f}%", snapshot.disk_percent),
            ("BAT", _battery_text(snapshot), snapshot.battery.percent or 0.0),
            ("NET", f"D {_rate(snapshot.network.rx_rate)} U {_rate(snapshot.network.tx_rate)}", 0.0),
            ("GPU", _gpu_text(snapshot), snapshot.gpu.utilization_percent or 0.0),
        ]
        col_w = max(12, width // 3)
        for index, (label, value, percent) in enumerate(columns):
            row = y + (index // 3) * 2
            col = (index % 3) * col_w
            text = f"{label:<5} {value}"
            self._addstr(row, col, text[: col_w - 1], self._metric_color(percent))
            if label in {"CPU", "MEM", "DISK", "GPU"}:
                self._bar(row + 1, col, min(col_w - 2, 28), percent)
        load = f"Load {snapshot.load_avg[0]:.2f} {snapshot.load_avg[1]:.2f} {snapshot.load_avg[2]:.2f}"
        self._addstr(y + 5, 0, load[: width - 1], curses.color_pair(1))
        if snapshot.errors:
            self._addstr(y + 5, max(0, width // 2), ("Errors: " + "; ".join(snapshot.errors))[: width // 2 - 1], curses.color_pair(3))

    def _draw_processes(self, y: int, height: int, width: int, snapshot: Snapshot) -> None:
        focused = ">" if self.focus == "processes" else " "
        self._addstr(y, 0, f"{focused} Processes by CPU".ljust(width), curses.A_BOLD)
        header = f"{'PID':>7} {'CPU%':>6} {'MEM%':>6} {'S':>3} COMMAND"
        self._addstr(y + 1, 0, header[: width - 1], curses.color_pair(1))
        visible = max(0, height - 2)
        max_scroll = max(0, len(snapshot.processes) - visible)
        self.process_scroll = min(self.process_scroll, max_scroll)
        rows = snapshot.processes[self.process_scroll : self.process_scroll + visible]
        for idx, proc in enumerate(rows):
            line = f"{proc.pid:>7} {proc.cpu_percent:>6.1f} {proc.mem_percent:>6.1f} {proc.state[:3]:>3} {proc.command}"
            self._addstr(y + 2 + idx, 0, line[: width - 1], self._metric_color(proc.cpu_percent))

    def _draw_chat(self, y: int, height: int, width: int) -> None:
        focused = ">" if self.focus == "input" else " "
        self._hline(y, width)
        self._addstr(y + 1, 0, f"{focused} Agent".ljust(width), curses.A_BOLD)
        message_top = y + 2
        message_height = max(1, height - 4)
        wrapped = self._wrapped_messages(width)
        max_scroll = max(0, len(wrapped) - message_height)
        self.chat_scroll = min(self.chat_scroll, max_scroll)
        end = len(wrapped) - self.chat_scroll
        start = max(0, end - message_height)
        visible = wrapped[start:end]
        for idx, line in enumerate(visible):
            color = curses.color_pair(2) if line.role == "agent" else curses.color_pair(5)
            self._addstr(message_top + idx, 0, line.text[: width - 1], color)
        if max_scroll:
            position = "latest" if self.chat_scroll == 0 else f"-{self.chat_scroll} lines"
            hint = f" chat {position} "
            self._addstr(y + 1, max(0, width - len(hint) - 1), hint, curses.color_pair(1))
        self._draw_quick_action_suggestions(y + height - 2, width)
        input_y = y + height - 1
        prompt = "ask> "
        available = max(0, width - len(prompt) - 1)
        shown = self.input_text[-available:]
        self._addstr(input_y, 0, (prompt + shown).ljust(width - 1), curses.A_REVERSE if self.focus == "input" else 0)
        if self.focus == "input":
            self.stdscr.move(input_y, min(width - 2, len(prompt) + len(shown)))

    def _draw_quick_action_suggestions(self, y: int, width: int) -> None:
        suggestions = _quick_action_suggestions(self.input_text)
        if not suggestions:
            self._addstr(y, 0, " ".ljust(width - 1))
            return
        parts = [f"{command} {description}" for command, description in suggestions]
        text = " actions: " + "  |  ".join(parts) + "  (Tab to accept)"
        self._addstr(y, 0, text.ljust(width - 1), curses.color_pair(1))

    def _bar(self, y: int, x: int, width: int, percent: float) -> None:
        width = max(4, width)
        filled = int((min(100.0, max(0.0, percent)) / 100.0) * width)
        text = "[" + ("#" * filled).ljust(width) + "]"
        self._addstr(y, x, text, self._metric_color(percent))

    def _hline(self, y: int, width: int) -> None:
        self._addstr(y, 0, "-" * max(0, width - 1), curses.color_pair(1))

    def _addstr(self, y: int, x: int, text: str, attr: int = 0) -> None:
        height, width = self.stdscr.getmaxyx()
        if y < 0 or y >= height or x >= width:
            return
        try:
            self.stdscr.addstr(y, max(0, x), text[: max(0, width - x - 1)], attr)
        except curses.error:
            pass

    def _metric_color(self, percent: float) -> int:
        if percent >= 85:
            return curses.color_pair(4) | curses.A_BOLD
        if percent >= 65:
            return curses.color_pair(3)
        return curses.color_pair(2)

    def _scroll_chat_page(self, direction: int) -> None:
        height, _ = self.stdscr.getmaxyx()
        chat_h = max(6, height // 3)
        page = max(1, chat_h - 4)
        if direction < 0:
            self.chat_scroll = min(self._max_chat_scroll(), self.chat_scroll + page)
        else:
            self.chat_scroll = max(0, self.chat_scroll - page)

    def _max_chat_scroll(self) -> int:
        height, width = self.stdscr.getmaxyx()
        chat_h = max(6, height // 3)
        message_height = max(1, chat_h - 2)
        return max(0, len(self._wrapped_messages(width)) - message_height)

    def _wrapped_messages(self, width: int) -> list[WrappedChatLine]:
        wrapped: list[WrappedChatLine] = []
        with self.agent_lock:
            for message in self.messages:
                prefix = "You: " if message.role == "user" else "Agent: "
                for line in message.text.splitlines() or [""]:
                    wrapped.extend(WrappedChatLine(message.role, text) for text in _wrap(prefix + line, width - 1))
                    prefix = " " * len(prefix)
        return wrapped


def _battery_text(snapshot: Snapshot) -> str:
    if snapshot.battery.percent is None:
        return snapshot.battery.status
    return f"{snapshot.battery.percent:.0f}% {snapshot.battery.status}"


def _gpu_text(snapshot: Snapshot) -> str:
    if snapshot.gpu.utilization_percent is None:
        return f"{snapshot.gpu.label} N/A"
    return f"{snapshot.gpu.utilization_percent:.0f}% {snapshot.gpu.label}"


def _quick_action_help() -> str:
    return "\n".join(
        [
            "Quick actions:",
            "/help or /? - show this help.",
            "/clear - clear chat history.",
            "/refresh - refresh the system snapshot now.",
            "/exit, /quit, or /q - exit mastertui.",
        ]
    )


def _quick_action_suggestions(text: str) -> list[tuple[str, str]]:
    parts = text.strip().split(maxsplit=1)
    if not parts:
        return []
    command = parts[0].lower()
    if not command.startswith("/"):
        return []
    return [(name, description) for name, description in QUICK_ACTIONS if name.startswith(command)][:4]


def _rate(value: float) -> str:
    units = ["B/s", "K/s", "M/s", "G/s"]
    number = value
    for unit in units:
        if number < 1024.0 or unit == units[-1]:
            return f"{number:.1f}{unit}"
        number /= 1024.0
    return f"{number:.1f}G/s"


def _wrap(text: str, width: int) -> list[str]:
    if width <= 10:
        return [text[:width]]
    lines: list[str] = []
    while len(text) > width:
        split_at = text.rfind(" ", 0, width)
        if split_at <= 0:
            split_at = width
        lines.append(text[:split_at])
        text = text[split_at:].lstrip()
    lines.append(text)
    return lines
