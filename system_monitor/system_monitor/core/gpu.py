"""GPU metrics from NVML, or from sysfs on Jetson, where NVML reports every reading as unsupported.

NVML is initialised per GpuSampler and shut down by close().
"""

import glob
import os
from typing import List, Optional, Tuple, TypedDict

import pynvml

from system_monitor.core import thermal

# Per mille of the last sampling period.
TEGRA_LOAD = '/sys/devices/platform/gpu.0/load'
TEGRA_ZONE = 'gpu-thermal'
TEGRA_RAIL = 'VDD_GPU_SOC'
HWMON_ROOT = '/sys/class/hwmon'


class GPUInfo(TypedDict):
    index: int
    utilization_percent: float
    memory_used_mb: float
    memory_total_mb: float
    temperature_celsius: float
    power_watts: float


class GPUDynamic(TypedDict):
    gpus: List[GPUInfo]


def read_or_unsupported(read, *args) -> float:
    # Utilization, temperature and power readings are optional in NVML; some boards
    # report NOT_SUPPORTED for them. Any other NVML error propagates.
    try:
        return float(read(*args))
    except pynvml.NVMLError_NotSupported:
        return -1.0


class GpuSampler:
    def __init__(self) -> None:
        pynvml.nvmlInit()
        count = pynvml.nvmlDeviceGetCount()
        self._handles = [pynvml.nvmlDeviceGetHandleByIndex(i) for i in range(count)]

    def close(self) -> None:
        pynvml.nvmlShutdown()

    def sample(self) -> GPUDynamic:
        gpus: List[GPUInfo] = []
        for i, handle in enumerate(self._handles):
            mem = pynvml.nvmlDeviceGetMemoryInfo(handle)
            gpus.append(
                {
                    'index': i,
                    'utilization_percent': read_or_unsupported(
                        lambda h: pynvml.nvmlDeviceGetUtilizationRates(h).gpu, handle
                    ),
                    'memory_used_mb': mem.used / (1024 * 1024),
                    'memory_total_mb': mem.total / (1024 * 1024),
                    'temperature_celsius': read_or_unsupported(
                        pynvml.nvmlDeviceGetTemperature, handle, pynvml.NVML_TEMPERATURE_GPU
                    ),
                    'power_watts': read_or_unsupported(
                        lambda h: pynvml.nvmlDeviceGetPowerUsage(h) / 1000.0, handle
                    ),
                }
            )
        return {'gpus': gpus}


def read_number(path: str) -> int:
    with open(path) as f:
        return int(f.read())


def find_rail(root: str, label: str) -> Optional[Tuple[str, str]]:
    """Directory and channel number of the INA3221 channel with that label."""
    for path in sorted(glob.glob(os.path.join(root, 'hwmon*', 'in*_label'))):
        with open(path) as f:
            if f.read().strip() == label:
                name = os.path.basename(path)
                return os.path.dirname(path), name[len('in'): -len('_label')]
    return None


class TegraGpuSampler:
    # The integrated GPU shares system RAM (see MemoryMetrics), so memory is -1.0. The rail also
    # feeds the SoC, so power is the GPU and SoC together, as tegrastats shows it.
    def __init__(self, load_path: str, thermal_root: str, hwmon_root: str) -> None:
        self._load_path = load_path
        self._thermal_root = thermal_root
        self._rail = find_rail(hwmon_root, TEGRA_RAIL)

    def close(self) -> None:
        pass

    def power_watts(self) -> float:
        if self._rail is None:
            return -1.0
        directory, channel = self._rail
        millivolts = read_number(os.path.join(directory, f'in{channel}_input'))
        milliamps = read_number(os.path.join(directory, f'curr{channel}_input'))
        return millivolts * milliamps / 1e6

    def sample(self) -> GPUDynamic:
        zones = thermal.read_zones(self._thermal_root)
        return {
            'gpus': [
                {
                    'index': 0,
                    'utilization_percent': read_number(self._load_path) / 10.0,
                    'memory_used_mb': -1.0,
                    'memory_total_mb': -1.0,
                    'temperature_celsius': zones.get(TEGRA_ZONE, -1.0),
                    'power_watts': self.power_watts(),
                }
            ]
        }


def open_sampler():
    if os.path.exists(TEGRA_LOAD):
        return TegraGpuSampler(TEGRA_LOAD, thermal.THERMAL_ROOT, HWMON_ROOT)
    return GpuSampler()
