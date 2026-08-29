"""FM26 staff attribute catalog and role rating calculator."""

from fm_ai.staff.attributes import (
    ATTRIBUTES_REL,
    BY_KEY,
    StaffAttribute,
    StaffAttributeDefinitions,
    Storage,
)
from fm_ai.staff.rating import (
    RoleAttribute,
    RoleDefinition,
    RoleRating,
    StaffRoleRatingCalculator,
    StaffSnapshot,
    best_rating,
    normalize_role_key,
    quality,
    rating_for,
    ratings,
)

__all__ = [
    "ATTRIBUTES_REL",
    "BY_KEY",
    "RoleAttribute",
    "RoleDefinition",
    "RoleRating",
    "StaffAttribute",
    "StaffAttributeDefinitions",
    "StaffRoleRatingCalculator",
    "StaffSnapshot",
    "Storage",
    "best_rating",
    "normalize_role_key",
    "quality",
    "rating_for",
    "ratings",
]
