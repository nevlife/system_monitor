import importlib
import sys
from types import ModuleType
from types import SimpleNamespace

import pytest


class NVMLError(Exception):
    pass


class NVMLErrorNotSupported(NVMLError):
    pass


class NVMLErrorUnknown(NVMLError):
    pass


def fake_pynvml(devices):
    nvml = ModuleType('pynvml')
    nvml.NVMLError = NVMLError
    nvml.NVMLError_NotSupported = NVMLErrorNotSupported
    nvml.NVML_TEMPERATURE_GPU = 0
    nvml.calls = []
    nvml.nvmlInit = lambda: nvml.calls.append('init')
    nvml.nvmlShutdown = lambda: nvml.calls.append('shutdown')
    nvml.nvmlDeviceGetCount = lambda: len(devices)
    nvml.nvmlDeviceGetHandleByIndex = lambda i: devices[i]

    def read(field):
        def call(handle, *args):
            value = handle[field]
            if isinstance(value, Exception):
                raise value
            return value

        return call

    nvml.nvmlDeviceGetUtilizationRates = lambda h: SimpleNamespace(gpu=read('util')(h))
    nvml.nvmlDeviceGetMemoryInfo = read('mem')
    nvml.nvmlDeviceGetTemperature = read('temp')
    nvml.nvmlDeviceGetPowerUsage = read('power_mw')
    return nvml


@pytest.fixture
def gpu_module(monkeypatch):
    def load(devices):
        nvml = fake_pynvml(devices)
        monkeypatch.setitem(sys.modules, 'pynvml', nvml)
        monkeypatch.delitem(sys.modules, 'system_monitor.core.gpu', raising=False)
        return importlib.import_module('system_monitor.core.gpu'), nvml

    return load


MIB = 1024 * 1024


def test_sample_converts_units(gpu_module):
    device = {
        'util': 37,
        'mem': SimpleNamespace(used=512 * MIB, total=8192 * MIB),
        'temp': 61,
        'power_mw': 45500,
    }
    gpu, nvml = gpu_module([device])

    sampler = gpu.GpuSampler()
    data = sampler.sample()
    sampler.close()

    assert data == {
        'gpus': [
            {
                'index': 0,
                'utilization_percent': 37.0,
                'memory_used_mb': 512.0,
                'memory_total_mb': 8192.0,
                'temperature_celsius': 61.0,
                'power_watts': 45.5,
            }
        ]
    }
    assert nvml.calls == ['init', 'shutdown']


def test_unsupported_readings_are_minus_one(gpu_module):
    device = {
        'util': NVMLErrorNotSupported(),
        'mem': SimpleNamespace(used=0, total=MIB),
        'temp': NVMLErrorNotSupported(),
        'power_mw': NVMLErrorNotSupported(),
    }
    gpu, _ = gpu_module([device])

    info = gpu.GpuSampler().sample()['gpus'][0]

    assert info['utilization_percent'] == -1.0
    assert info['temperature_celsius'] == -1.0
    assert info['power_watts'] == -1.0


def test_other_nvml_errors_propagate(gpu_module):
    device = {
        'util': NVMLErrorUnknown(),
        'mem': SimpleNamespace(used=0, total=MIB),
        'temp': 50,
        'power_mw': 1000,
    }
    gpu, _ = gpu_module([device])

    with pytest.raises(NVMLErrorUnknown):
        gpu.GpuSampler().sample()


def tegra_tree(tmp_path, load, rail):
    (tmp_path / 'load').write_text(load)
    zone = tmp_path / 'thermal' / 'thermal_zone1'
    zone.mkdir(parents=True)
    (zone / 'type').write_text('gpu-thermal\n')
    (zone / 'temp').write_text('40156\n')
    hwmon = tmp_path / 'hwmon' / 'hwmon7'
    hwmon.mkdir(parents=True)
    for channel, label, mv, ma in rail:
        (hwmon / f'in{channel}_label').write_text(label + '\n')
        (hwmon / f'in{channel}_input').write_text(f'{mv}\n')
        (hwmon / f'curr{channel}_input').write_text(f'{ma}\n')
    return str(tmp_path / 'load'), str(tmp_path / 'thermal'), str(tmp_path / 'hwmon')


def test_tegra_reads_sysfs(gpu_module, tmp_path):
    gpu, _ = gpu_module([])
    rail = [(1, 'VDD_GPU_SOC', 19936, 260), (2, 'VDD_CPU_CV', 19928, 400)]

    info = gpu.TegraGpuSampler(*tegra_tree(tmp_path, '375\n', rail)).sample()['gpus'][0]

    assert info == {
        'index': 0,
        'utilization_percent': 37.5,
        'memory_used_mb': -1.0,
        'memory_total_mb': -1.0,
        'temperature_celsius': 40.156,
        'power_watts': pytest.approx(19.936 * 0.260),
    }


def test_tegra_power_is_minus_one_without_the_rail(gpu_module, tmp_path):
    gpu, _ = gpu_module([])
    rail = [(1, 'VDD_IN', 19936, 900)]

    info = gpu.TegraGpuSampler(*tegra_tree(tmp_path, '0\n', rail)).sample()['gpus'][0]

    assert info['power_watts'] == -1.0
