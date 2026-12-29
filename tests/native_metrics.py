"""Local Linux demo benchmark. No devices, history, or performance thresholds."""

import json
import os
import resource
import select
import subprocess
import tempfile
import time
from math import ceil
from pathlib import Path

from native_integration import BINARY


def summarize(label: str, values: list[float]) -> None:
    values.sort()
    median, tail = (values[ceil(p * len(values)) - 1] for p in (0.50, 0.95))
    print(f"{label} n={len(values)} p50={median:.2f} p95={tail:.2f}")


def measure(home: str) -> None:
    env = {"HOME": home, "PATH": os.defpath, "LC_ALL": "C.UTF-8"}
    scans = []
    for _ in range(20):
        start = time.monotonic()
        data = subprocess.check_output([BINARY, "demo"], env=env, timeout=5)
        scans.append(1000 * (time.monotonic() - start))
        assert json.loads(data)["live_values"]
    summarize("CLI demo with startup (ms)", scans)
    last = None
    prev = 0
    intervals, memory, cpu = [], [], []
    cmd = [BINARY, "_monitor", "--demo", "--pids", "[12,13,5,4]"]
    before = resource.getrusage(resource.RUSAGE_CHILDREN)
    start = time.monotonic()
    with subprocess.Popen(cmd, env=env, stdout=subprocess.PIPE) as worker:
        try:
            for _ in range(21):
                assert select.select([worker.stdout], [], [], 5)[0]
                assert len(json.loads(worker.stdout.readline())) == 4
                now = time.monotonic()
                proc = Path(f"/proc/{worker.pid}")
                memory.append(
                    int((proc / "statm").read_text().split()[1]) * os.sysconf("SC_PAGE_SIZE") / 1024
                )
                ticks = sum(map(int, (proc / "stat").read_text().split()[13:15]))
                if last:
                    intervals.append(1000 * (now - last))
                    cpu.append(100 * (ticks - prev) / os.sysconf("SC_CLK_TCK") / (now - last))
                last, prev = now, ticks
        finally:
            worker.kill()
    after = resource.getrusage(resource.RUSAGE_CHILDREN)
    used = after.ru_utime + after.ru_stime - before.ru_utime - before.ru_stime
    summarize("Four-PID interval (ms)", intervals)
    summarize("Worker RSS (KiB)", memory)
    summarize("Worker CPU per interval (% one core, tick resolution)", cpu)
    print(f"Worker mean CPU including startup {100 * used / (time.monotonic() - start):.3f}%")
    assert not (Path(home) / ".local/share/roadscan/scans.db").exists()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        measure(directory)
