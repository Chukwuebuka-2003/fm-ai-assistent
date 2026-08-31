from fm_ai.memory.regions import MemoryRegion


def test_memory_region_contains_only_complete_range():
    region = MemoryRegion(start=0x1000, end=0x2000, readable=True)

    assert region.contains(0x1000, 1)
    assert region.contains(0x1FFF, 1)
    assert not region.contains(0x2000, 1)
    assert not region.contains(0x1FFF, 2)
    assert not region.contains(0x1000, -1)
