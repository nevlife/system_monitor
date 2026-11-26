from system_monitor.core import thermal


def zone(root, index, name, temp):
    path = root / f'thermal_zone{index}'
    path.mkdir()
    (path / 'type').write_text(name + '\n')
    if temp is not None:
        (path / 'temp').write_text(temp)


def test_zones_by_type_in_celsius(tmp_path):
    zone(tmp_path, 0, 'cpu-thermal', '44593\n')
    zone(tmp_path, 1, 'gpu-thermal', '40156\n')

    assert thermal.read_zones(str(tmp_path)) == {'cpu-thermal': 44.593, 'gpu-thermal': 40.156}


def test_unreadable_zones_are_skipped(tmp_path):
    zone(tmp_path, 0, 'cpu-thermal', '44593\n')
    zone(tmp_path, 1, 'soc1-thermal', None)

    assert thermal.read_zones(str(tmp_path)) == {'cpu-thermal': 44.593}
