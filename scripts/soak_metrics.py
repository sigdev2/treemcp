"""Linux process samples and latency distributions for the search soak."""

from collections import Counter, defaultdict
import math
import os
from pathlib import Path
import time


MIB = 1024**2
FD_HEADROOM = 8
THREAD_HEADROOM = 4


def percentiles(histogram):
    """Nearest ranks over individual observations rounded to microseconds."""
    count = histogram.total()
    result = dict(count=count, maxMs=max(histogram) / 1000)
    seen = 0
    for value, frequency in sorted(histogram.items()):
        seen += frequency
        for rank in (50, 95, 99):
            if seen >= math.ceil(count * rank / 100):
                result.setdefault(f"p{rank}Ms", value / 1000)
    return result


class Timings:
    def __init__(self):
        self.window = defaultdict(Counter)
        self.total = defaultdict(Counter)

    def observe(self, label, start):
        self.window[label][round((time.monotonic() - start) * 1_000_000)] += 1

    def sample(self):
        for name, observations in self.window.items():
            self.total[name].update(observations)
        results = {name: percentiles(values) for name, values in self.window.items()}
        self.window.clear()
        return results


class Process:
    """Track one PID. Never compute CPU or RSS drift across a restart."""

    def __init__(self, pid, started, warmup):
        self.proc = Path("/proc") / str(pid)
        self.warm = started + warmup
        self.clock = os.sysconf("SC_CLK_TCK")
        self.last_cpu = self.cpu()
        self.last_time = time.monotonic()
        self.initial_fds = self.max_fds = self.fds()
        self.initial_threads = self.max_threads = self.status()[2]
        self.rss_start = None
        # Online least-squares fit of RSS against elapsed time after warm-up.
        self.n = self.x = self.y = self.xx = self.xy = 0
        self.next_check = started

    def status(self):
        fields = {}
        for line in (self.proc / "status").read_text().splitlines():
            key, _, value = line.partition(":")
            if key in ("VmRSS", "VmHWM", "Threads"):
                fields[key] = int(value.split()[0])
        return fields["VmRSS"] * 1024, fields["VmHWM"] * 1024, fields["Threads"]

    def cpu(self):
        # Fields 14 and 15 follow a parenthesized name that may contain spaces.
        fields = (self.proc / "stat").read_text().rsplit(")", 1)[1].split()
        return (int(fields[11]) + int(fields[12])) / self.clock

    def fds(self):
        return len(os.listdir(self.proc / "fd"))

    def check(self, now, rss, threads):
        self.next_check = now + 1
        self.open_fds = self.fds()
        self.max_fds = max(self.max_fds, self.open_fds)
        self.max_threads = max(self.max_threads, threads)
        if self.open_fds > self.initial_fds + FD_HEADROOM or threads > self.initial_threads + THREAD_HEADROOM:
            raise RuntimeError(f"Resource growth: FDs {self.initial_fds} -> {self.open_fds}, "
                               f"threads {self.initial_threads} -> {threads}")
        if now < self.warm:
            return
        if self.rss_start is None:
            self.rss_start = rss
        x, y = now - self.warm, rss / MIB
        self.n += 1
        self.x += x
        self.y += y
        self.xx += x * x
        self.xy += x * y

    def sample(self, now, rss, threads):
        cpu = self.cpu()
        percent = 100 * (cpu - self.last_cpu) / (now - self.last_time)
        self.last_cpu, self.last_time = cpu, now
        denominator = self.n * self.xx - self.x**2
        slope = (self.n * self.xy - self.x * self.y) / denominator if self.n >= 3 and denominator > 0 else None
        return dict(rssBytes=rss, sessionRssDeltaBytes=None if self.rss_start is None else rss - self.rss_start,
                    sessionRssMiBPerHour=None if slope is None or now - self.warm < 3600 else round(3600 * slope, 3),
                    cpuPercent=round(percent, 2), fileDescriptors=self.open_fds, threads=threads,
                    initialFds=self.initial_fds, initialThreads=self.initial_threads,
                    sessionMaxFds=self.max_fds, sessionMaxThreads=self.max_threads)
