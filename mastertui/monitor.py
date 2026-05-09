from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess
import time
from dataclasses import dataclass, field


@dataclass(frozen=True)
class ProcessInfo:
    pid: int
    cpu_percent: float
    mem_percent: float
    state: str
    command: str


@dataclass(frozen=True)
class NetworkInfo:
    rx_bytes: int
    tx_bytes: int
    rx_rate: float
    tx_rate: float


@dataclass(frozen=True)
class BatteryInfo:
    percent: float | None
    status: str
    detail: str = ""


@dataclass(frozen=True)
class GpuInfo:
    utilization_percent: float | None
    label: str
    detail: str = ""


@dataclass(frozen=True)
class Snapshot:
    timestamp: float
    cpu_percent: float
    cpu_total_percent: float
    load_avg: tuple[float, float, float]
    memory_percent: float
    memory_used: int
    memory_total: int
    disk_percent: float
    disk_used: int
    disk_total: int
    network: NetworkInfo
    battery: BatteryInfo
    gpu: GpuInfo
    processes: list[ProcessInfo] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


class SystemMonitor:
    def __init__(self) -> None:
        self._last_network: tuple[float, int, int] | None = None

    def snapshot(self) -> Snapshot:
        errors: list[str] = []
        timestamp = time.time()
        cpu_total, cpu_normalized = self._cpu_percent(errors)
        memory_used, memory_total, memory_percent = self._memory(errors)
        disk_used, disk_total, disk_percent = self._disk("/")
        network = self._network(timestamp, errors)
        battery = self._battery()
        gpu = self._gpu()
        processes = self._processes(errors)
        load_avg = os.getloadavg() if hasattr(os, "getloadavg") else (0.0, 0.0, 0.0)
        return Snapshot(
            timestamp=timestamp,
            cpu_percent=cpu_normalized,
            cpu_total_percent=cpu_total,
            load_avg=load_avg,
            memory_percent=memory_percent,
            memory_used=memory_used,
            memory_total=memory_total,
            disk_percent=disk_percent,
            disk_used=disk_used,
            disk_total=disk_total,
            network=network,
            battery=battery,
            gpu=gpu,
            processes=processes,
            errors=errors,
        )

    def _cpu_percent(self, errors: list[str]) -> tuple[float, float]:
        try:
            output = _run(["ps", "-A", "-o", "%cpu="], timeout=3)
            total = sum(float(line.strip() or 0) for line in output.splitlines())
            cores = max(1, os.cpu_count() or 1)
            return total, min(100.0, total / cores)
        except Exception as exc:  # pragma: no cover - host dependent
            errors.append(f"cpu: {exc}")
            cores = max(1, os.cpu_count() or 1)
            try:
                load_1m = os.getloadavg()[0]
                normalized = min(100.0, (load_1m / cores) * 100.0)
                return load_1m * 100.0, normalized
            except OSError:
                return 0.0, 0.0

    def _memory(self, errors: list[str]) -> tuple[int, int, float]:
        system = platform.system().lower()
        try:
            if system == "darwin":
                return self._memory_macos()
            if system == "linux":
                return self._memory_linux()
        except Exception as exc:  # pragma: no cover - host dependent
            errors.append(f"memory: {exc}")
        return 0, 0, 0.0

    def _memory_macos(self) -> tuple[int, int, float]:
        try:
            total = int(_run(["sysctl", "-n", "hw.memsize"], timeout=2).strip())
        except Exception:
            total = os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
        vm_stat = _run(["vm_stat"], timeout=2)
        page_size_match = re.search(r"page size of (\d+) bytes", vm_stat)
        page_size = int(page_size_match.group(1)) if page_size_match else 4096
        pages: dict[str, int] = {}
        for line in vm_stat.splitlines():
            match = re.match(r"Pages ([^:]+):\s+(\d+)\.", line.strip())
            if match:
                pages[match.group(1).lower()] = int(match.group(2))
        free_pages = (
            pages.get("free", 0)
            + pages.get("inactive", 0)
            + pages.get("speculative", 0)
            + pages.get("purgeable", 0)
        )
        used = max(0, total - (free_pages * page_size))
        return used, total, _percent(used, total)

    def _memory_linux(self) -> tuple[int, int, float]:
        values: dict[str, int] = {}
        with open("/proc/meminfo", "r", encoding="utf-8") as handle:
            for line in handle:
                key, value = line.split(":", 1)
                values[key] = int(value.strip().split()[0]) * 1024
        total = values.get("MemTotal", 0)
        available = values.get("MemAvailable", 0)
        used = max(0, total - available)
        return used, total, _percent(used, total)

    def _disk(self, path: str) -> tuple[int, int, float]:
        usage = shutil.disk_usage(path)
        return usage.used, usage.total, _percent(usage.used, usage.total)

    def _network(self, timestamp: float, errors: list[str]) -> NetworkInfo:
        try:
            rx_bytes, tx_bytes = _network_bytes()
        except Exception as exc:  # pragma: no cover - host dependent
            errors.append(f"network: {exc}")
            rx_bytes, tx_bytes = 0, 0
        rx_rate = tx_rate = 0.0
        if self._last_network:
            last_time, last_rx, last_tx = self._last_network
            elapsed = max(0.001, timestamp - last_time)
            rx_rate = max(0.0, (rx_bytes - last_rx) / elapsed)
            tx_rate = max(0.0, (tx_bytes - last_tx) / elapsed)
        self._last_network = (timestamp, rx_bytes, tx_bytes)
        return NetworkInfo(rx_bytes=rx_bytes, tx_bytes=tx_bytes, rx_rate=rx_rate, tx_rate=tx_rate)

    def _battery(self) -> BatteryInfo:
        system = platform.system().lower()
        if system == "darwin":
            try:
                output = _run(["pmset", "-g", "batt"], timeout=2)
                percent_match = re.search(r"(\d+)%", output)
                status = "unknown"
                if "charging" in output.lower():
                    status = "charging"
                elif "discharging" in output.lower():
                    status = "discharging"
                elif "charged" in output.lower():
                    status = "charged"
                percent = float(percent_match.group(1)) if percent_match else None
                detail = " ".join(line.strip() for line in output.splitlines() if line.strip())
                return BatteryInfo(percent=percent, status=status, detail=detail)
            except Exception:
                return BatteryInfo(percent=None, status="N/A")
        if system == "linux":
            base = "/sys/class/power_supply"
            try:
                batteries = [name for name in os.listdir(base) if name.startswith("BAT")]
                if not batteries:
                    return BatteryInfo(percent=None, status="N/A")
                path = os.path.join(base, batteries[0])
                with open(os.path.join(path, "capacity"), "r", encoding="utf-8") as handle:
                    percent = float(handle.read().strip())
                with open(os.path.join(path, "status"), "r", encoding="utf-8") as handle:
                    status = handle.read().strip().lower()
                return BatteryInfo(percent=percent, status=status)
            except Exception:
                return BatteryInfo(percent=None, status="N/A")
        return BatteryInfo(percent=None, status="N/A")

    def _gpu(self) -> GpuInfo:
        if shutil.which("nvidia-smi"):
            try:
                output = _run(
                    [
                        "nvidia-smi",
                        "--query-gpu=utilization.gpu,memory.used,memory.total,name",
                        "--format=csv,noheader,nounits",
                    ],
                    timeout=3,
                )
                first = output.splitlines()[0]
                util, mem_used, mem_total, name = [part.strip() for part in first.split(",", 3)]
                return GpuInfo(float(util), name, f"VRAM {mem_used} MiB / {mem_total} MiB")
            except Exception:
                pass
        if platform.system().lower() == "darwin":
            try:
                output = _run(["ioreg", "-r", "-d", "1", "-c", "IOAccelerator"], timeout=3)
                matches = re.findall(r'"Device Utilization %" = (\d+)', output)
                if matches:
                    util = max(float(value) for value in matches)
                    return GpuInfo(util, "Apple GPU", "ioreg IOAccelerator")
            except Exception:
                pass
            return GpuInfo(None, "Apple GPU", "utilization unavailable without privileged sampler")
        return GpuInfo(None, "N/A")

    def _processes(self, errors: list[str]) -> list[ProcessInfo]:
        commands = [
            ["ps", "-arcwwwxo", "pid=,pcpu=,pmem=,state=,comm="],
            ["ps", "-eo", "pid=,pcpu=,pmem=,state=,comm="],
        ]
        last_error: Exception | None = None
        for command in commands:
            try:
                output = _run(command, timeout=4)
                processes = []
                for line in output.splitlines():
                    parts = line.strip().split(None, 4)
                    if len(parts) < 5:
                        continue
                    try:
                        processes.append(
                            ProcessInfo(
                                pid=int(parts[0]),
                                cpu_percent=float(parts[1]),
                                mem_percent=float(parts[2]),
                                state=parts[3],
                                command=parts[4],
                            )
                        )
                    except ValueError:
                        continue
                return sorted(processes, key=lambda proc: proc.cpu_percent, reverse=True)[:80]
            except Exception as exc:
                last_error = exc
        if last_error:
            errors.append(f"processes: {last_error}")
        return []


def _network_bytes() -> tuple[int, int]:
    system = platform.system().lower()
    if system == "linux":
        rx = tx = 0
        with open("/proc/net/dev", "r", encoding="utf-8") as handle:
            for line in handle:
                if ":" not in line:
                    continue
                name, values = line.split(":", 1)
                if name.strip() == "lo":
                    continue
                fields = values.split()
                rx += int(fields[0])
                tx += int(fields[8])
        return rx, tx
    output = _run(["netstat", "-ibn"], timeout=3)
    per_interface: dict[str, tuple[int, int]] = {}
    for line in output.splitlines()[1:]:
        fields = line.split()
        if len(fields) < 10:
            continue
        name = fields[0]
        if name.startswith("lo") or name.startswith("utun"):
            continue
        try:
            rx = int(fields[6])
            tx = int(fields[9])
        except ValueError:
            continue
        previous_rx, previous_tx = per_interface.get(name, (0, 0))
        per_interface[name] = (max(previous_rx, rx), max(previous_tx, tx))
    return (
        sum(value[0] for value in per_interface.values()),
        sum(value[1] for value in per_interface.values()),
    )


def _run(command: list[str], timeout: float) -> str:
    return subprocess.check_output(
        command,
        text=True,
        stderr=subprocess.DEVNULL,
        timeout=timeout,
    )


def _percent(used: int | float, total: int | float) -> float:
    return 0.0 if total <= 0 else min(100.0, max(0.0, (used / total) * 100.0))
