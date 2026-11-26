"""Health levels for /diagnostics from the CPU, memory and disk samples. A limit of 0 is off."""

from typing import Dict, List, Tuple

OK, WARN, ERROR = 0, 1, 2
MIB = 1024 * 1024

Status = Tuple[int, str, Dict[str, str]]


def high_level(value: float, warn: float, error: float) -> int:
    if error > 0.0 and value > error:
        return ERROR
    if warn > 0.0 and value > warn:
        return WARN
    return OK


def low_level(value: float, warn: float, error: float) -> int:
    if error > 0.0 and value < error:
        return ERROR
    if warn > 0.0 and value < warn:
        return WARN
    return OK


class CountedThreshold:
    # Rises only after count consecutive samples over a limit and falls at once, so a single
    # busy sample does not warn.
    def __init__(self, warn: float, error: float, warn_count: int, error_count: int) -> None:
        self._warn, self._error = warn, error
        self._warn_count, self._error_count = warn_count, error_count
        self._over_warn = self._over_error = 0

    def update(self, value: float) -> int:
        self._over_warn = self._over_warn + 1 if value > self._warn else 0
        self._over_error = self._over_error + 1 if value > self._error else 0
        if self._over_error >= self._error_count:
            return ERROR
        if self._over_warn >= self._warn_count:
            return WARN
        return OK


def cpu_status(usage_percent: float, threshold: CountedThreshold) -> Status:
    level = threshold.update(usage_percent)
    message = ('ok', 'high load', 'very high load')[level]
    return level, message, {'usage': f'{usage_percent:.1f}%'}


def memory_status(data: dict, warn_mib: float, error_mib: float, swap_error_mib: float) -> Status:
    available = data['available'] / MIB
    swap_used = data['swap_used'] / MIB
    level = low_level(available, warn_mib, error_mib)
    if swap_error_mib > 0.0 and swap_used > swap_error_mib:
        level = ERROR
    message = 'ok' if level == OK else 'low memory'
    return level, message, {'available_mib': f'{available:.0f}', 'swap_used_mib': f'{swap_used:.0f}'}


def disk_status(partitions: List[dict], mounts: List[str], warn: float, error: float) -> Status:
    by_mount = {p['mountpoint']: p for p in partitions}
    level, message, values = OK, 'ok', {}
    for mount in mounts:
        p = by_mount.get(mount)
        if p is None or not p['accessible']:
            level, message = ERROR, f'cannot read {mount}'
            continue
        level = max(level, high_level(p['percent'], warn, error))
        values[mount] = f"{p['percent']:.1f}%"
    if message == 'ok' and level != OK:
        message = ('ok', 'disk filling up', 'disk almost full')[level]
    return level, message, values
