from pathlib import Path

import pytest

from fm_ai.tactic.shortlist import FmfShortlistFile

FIXTURE = Path(__file__).parents[1] / "src/test/resources/my_shortlist.fmf"


def test_decodes_real_java_shortlist_fixture():
    decoded = FmfShortlistFile().read(FIXTURE.read_bytes())

    assert decoded.name == "my_shortlist"
    assert decoded.database_version == 6_455_715
    assert decoded.player_unique_ids == (2_002_082_558, 2_002_093_222, 2_002_081_310)
    assert decoded.resources == ("image.img", "my_shortlist.slf", "_data/details.aom")


def test_shortlist_round_trip_preserves_order_and_unsigned_ids():
    fmf = FmfShortlistFile(random_bytes=lambda size: bytes(range(size)))

    encoded = fmf.write("AI targets", [7_458_500, 2_002_082_558, 4_000_000_000])
    decoded = fmf.read(encoded)

    assert encoded[25] == 3
    assert decoded.name == "AI targets"
    assert decoded.player_unique_ids == (7_458_500, 2_002_082_558, 4_000_000_000)


def test_shortlist_rejects_invalid_archive_marker():
    fmf = FmfShortlistFile()
    encoded = bytearray(fmf.write("AI targets", [2_002_082_558]))
    encoded[25] = 0

    with pytest.raises(ValueError, match="not a supported Football Manager FMF archive"):
        fmf.read(bytes(encoded))
