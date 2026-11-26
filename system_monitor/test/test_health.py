from system_monitor.core import health

MIB = health.MIB


def test_cpu_rises_after_consecutive_samples_and_falls_at_once():
    t = health.CountedThreshold(90.0, 98.0, 2, 3)
    levels = [health.cpu_status(u, t)[0] for u in (95, 95, 99, 99, 99, 10)]
    assert levels == [health.OK, health.WARN, health.WARN, health.WARN, health.ERROR, health.OK]


def test_memory_levels_by_available_and_swap():
    def status(available_mib, swap_mib):
        data = {'available': available_mib * MIB, 'swap_used': swap_mib * MIB}
        return health.memory_status(data, 4096.0, 1024.0, 1536.0)

    assert status(8000, 0)[0] == health.OK
    assert status(2000, 0)[:2] == (health.WARN, 'low memory')
    assert status(500, 0)[0] == health.ERROR
    assert status(8000, 2000)[0] == health.ERROR
    assert status(8000, 0)[2] == {'available_mib': '8000', 'swap_used_mib': '0'}


def test_memory_limit_zero_is_off():
    data = {'available': 10 * MIB, 'swap_used': 9000 * MIB}
    assert health.memory_status(data, 0.0, 0.0, 0.0)[0] == health.OK


def partition(mount, percent, accessible=True):
    return {'mountpoint': mount, 'percent': percent, 'accessible': accessible}


def test_disk_takes_the_worst_listed_mount():
    parts = [partition('/', 90.0), partition('/data', 50.0), partition('/boot', 99.0)]
    assert health.disk_status(parts, ['/', '/data'], 85.0, 95.0) == (
        health.WARN, 'disk filling up', {'/': '90.0%', '/data': '50.0%'}
    )


def test_disk_missing_or_unreadable_mount_is_an_error():
    parts = [partition('/', 10.0), partition('/data', 0.0, accessible=False)]
    assert health.disk_status(parts, ['/', '/data'], 85.0, 95.0)[:2] == (
        health.ERROR, 'cannot read /data'
    )
    assert health.disk_status(parts, ['/media'], 85.0, 95.0)[:2] == (
        health.ERROR, 'cannot read /media'
    )
