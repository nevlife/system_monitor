"""Kernel thermal zones by type, in degrees Celsius."""

import glob
import os
from typing import Dict

THERMAL_ROOT = '/sys/class/thermal'


def read_zones(root: str) -> Dict[str, float]:
    zones = {}
    for zone in sorted(glob.glob(os.path.join(root, 'thermal_zone*'))):
        try:
            with open(os.path.join(zone, 'type')) as f:
                name = f.read().strip()
            with open(os.path.join(zone, 'temp')) as f:
                zones[name] = int(f.read()) / 1000.0
        # Jetson lists zones whose sensor is off; reading their temp fails with ENODATA.
        except OSError:
            continue
    return zones
