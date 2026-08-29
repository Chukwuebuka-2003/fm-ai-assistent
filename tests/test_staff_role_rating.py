"""Port of Java ``StaffRoleRatingCalculatorTest``."""


from fm_ai.staff.attributes import ALL as STAFF_ATTRIBUTES
from fm_ai.staff.rating import DictStaffSnapshot, StaffRoleRatingCalculator, quality, rating_for, ratings


def _staff(values: dict[str, int]) -> DictStaffSnapshot:
    defaults = {attr.key: 10 for attr in STAFF_ATTRIBUTES}
    defaults.update(values)
    return DictStaffSnapshot(defaults)


def test_calculates_nine_fm26_assignments_using_reference_weights() -> None:
    staff = _staff(
        {
            "authority": 12,
            "determination": 14,
            "motivating": 16,
            "attacking": 18,
            "defending": 10,
            "fitness": 8,
            "goalkeeping": 6,
            "possession": 15,
            "technical": 17,
            "tactical": 13,
            "set_pieces": 11,
            "tactical_knowledge": 19,
        }
    )

    rating_list = ratings(staff)
    assert len(rating_list) == 9
    attacking_technical = rating_for(staff, "attacking_technical")
    assert attacking_technical is not None
    assert attacking_technical.score20 == 16.2
    assert attacking_technical.stars == 4.5
    assert attacking_technical.quality == "Very Good"
    keys = [attr.key for attr in attacking_technical.attributes]
    assert keys == ["attacking", "technical", "authority", "determination", "motivating"]


def test_uses_fm26_half_star_rounding_and_quality_thresholds() -> None:
    average = _staff({})
    rating = rating_for(average, "fitness")
    assert rating is not None
    assert rating.score20 == 10.0
    assert rating.stars == 3.0
    assert rating.quality == "Average"
    assert quality(20) == "Elite"
    assert quality(18) == "Outstanding"
    assert quality(15) == "Very Good"
    assert quality(12) == "Good"
    assert quality(7) == "Competent"
    assert quality(4) == "Reasonable"
    assert quality(3.9) == "Unsuited"


def test_possession_technical_uses_technical_as_the_fm26_specialist() -> None:
    staff = _staff({"technical": 20, "possession": 1})
    rating = rating_for(staff, "possession_technical")
    assert rating is not None
    keys = [attr.key for attr in rating.attributes]
    assert keys == ["technical", "authority", "determination", "motivating"]
    assert rating.score20 == 16.0


def test_calculator_namespace_alias_matches_java_surface() -> None:
    """The class-style API mirrors the Java helper for callers expecting it."""
    staff = _staff({"goalkeeping": 17})
    java_rating = StaffRoleRatingCalculator.rating(staff, "goalkeeping")
    assert java_rating is not None
    assert java_rating.key == "goalkeeping"
