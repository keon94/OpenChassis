# SPDX-License-Identifier: MIT
"""
engine.performance.memory — how much of the RAM is in use.

Used is MemTotal less MemAvailable from /proc/meminfo: what the kernel
could hand out without swapping counts as free, page cache included, the
way `free` and system monitors count it. A plain kernel file, the same on
every distribution.
"""

from __future__ import annotations

from engine.performance.models import MemoryReading

PROC_MEMINFO = "/proc/meminfo"
KIB_PER_MIB = 1024


class Memory:
    """Readings of the RAM, from /proc/meminfo."""

    def __init__(self, meminfo: str = PROC_MEMINFO) -> None:
        self._meminfo = meminfo

    def read(self) -> MemoryReading:
        kib = self._fields()
        total, free = kib.get("MemTotal"), kib.get("MemAvailable")
        if total is None or free is None:
            return MemoryReading(ram_used_mb=None, ram_total_mb=None)
        return MemoryReading(ram_used_mb=(total - free) // KIB_PER_MIB,
                             ram_total_mb=total // KIB_PER_MIB)

    def _fields(self) -> dict[str, int]:
        """Each "Name:  123 kB" line as {"Name": 123}; nothing if unreadable."""
        try:
            with open(self._meminfo) as fh:
                lines = fh.read().splitlines()
        except OSError:
            return {}
        out = {}
        for line in lines:
            name, _, rest = line.partition(":")
            value = rest.split()[:1]
            if value and value[0].isdigit():
                out[name] = int(value[0])
        return out
