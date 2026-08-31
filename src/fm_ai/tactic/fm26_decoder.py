from __future__ import annotations

from dataclasses import dataclass

# --------------------------------------------------------------------- magic
_TACTIC_MAGIC = bytes((3, 1, ord("c"), ord("a"), ord("t"), ord(".")))
_ROLE_MARKER = bytes((ord("B"), 0, 2))

# ----------------------------------------------------------------- constants
_LEFT_SIDED = 0x100000
_RIGHT_SIDED = 0x200000

_MENTALITIES: dict[int, str] = {
    1: "Very Defensive",
    2: "Defensive",
    3: "Cautious",
    4: "Balanced",
    5: "Positive",
    6: "Attacking",
    7: "Very Attacking",
}
_PASSING_DIRECTNESS: dict[int, str] = {
    3: "Much Shorter",
    4: "Shorter",
    5: "Standard",
    6: "More Direct",
    7: "Much More Direct",
}
_ATTACKING_TRANSITIONS: dict[int, str] = {1: "Counter", 2: "Standard", 3: "Hold Shape"}
_ATTACKING_WIDTHS: dict[int, str] = {
    3: "Much Narrower",
    4: "Narrower",
    5: "Standard",
    6: "Wider",
    7: "Much Wider",
}
_CREATIVE_FREEDOM: dict[int, str] = {1: "More Expressive", 2: "Balanced", 3: "More Disciplined"}
_TIME_WASTING: dict[int, str] = {2: "Less Often", 3: "Standard", 4: "More Often"}

_DUTIES: dict[int, str] = {
    0x200000: "Defend",
    0x400000: "Support",
    0x800000: "Attack",
    0x2000000: "Stopper",
    0x4000000: "Cover",
    0x400000000: "Float",
}

_DUTY_MASK = 0
for duty_value in _DUTIES:
    _DUTY_MASK |= duty_value

# Role tables — values are bitmasks that match FM26's role ID encoding.
_IN_POSSESSION_ROLES: dict[int, str] = {
    0: "No Role",
    1: "Goalkeeper",
    4096: "Ball-Playing Goalkeeper",
    9007199254740992: "No-Nonsense Goalkeeper",
    4: "Full-Back",
    8: "Wing-Back",
    68719476736: "No-Nonsense Full-Back",
    274877906944: "Advanced Wing-Back",
    17592186044416: "Inverted Wing-Back",
    4503599627370496: "Inverted Full-Back",
    36028797018963968: "Playmaking Wing-Back",
    2: "Central Defender",
    16384: "Libero",
    16777216: "Ball-Playing Centre-Back",
    536870912: "No-Nonsense Centre-Back",
    2251799813685248: "Wide Centre-Back",
    18014398509481984: "Overlapping Centre-Back",
    144115188075855872: "Midfield Playmaker",
    16: "Defensive Midfielder",
    32: "Central Midfielder",
    32768: "Deep-Lying Playmaker",
    65536: "Box-to-Box Midfielder",
    268435456: "Ball-Winning Midfielder",
    8589934592: "Anchor",
    34359738368: "Half-Back",
    137438953472: "Enganche",
    549755813888: "Regista",
    70368744177664: "Box-to-Box Playmaker",
    140737488355328: "Mezzala",
    1125899906842624: "Segundo Volante",
    64: "Wide Midfielder",
    128: "Winger",
    512: "Attacking Midfielder",
    72057594037927936: "Channel Midfielder",
    131072: "Advanced Playmaker",
    134217728: "Inside Forward",
    562949953421312: "Inverted Winger",
    1073741824: "Defensive Winger",
    4294967296: "Trequartista",
    4398046511104: "Wide Target Forward",
    8796093022208: "Wide Playmaker",
    35184372088832: "Wide Forward",
    281474976710656: "Wide Central Midfielder",
    1024: "Deep-Lying Forward",
    2048: "Centre Forward",
    262144: "Target Forward",
    524288: "Poacher",
    1048576: "Complete Forward",
    2147483648: "Channel Forward",
    1099511627776: "False Nine",
    2199023255552: "Shadow Striker",
}

_OUT_OF_POSSESSION_ROLES: dict[int, str] = {
    0: "No Role",
    1: "Goalkeeper",
    2: "Sweeper Keeper",
    4: "Line Keeper",
    8: "Centre-Back",
    16: "Stopping Centre-Back",
    32: "Covering Centre-Back",
    64: "Wide Centre-Back",
    128: "Stopping Wide Centre-Back",
    256: "Covering Wide Centre-Back",
    512: "Full-Back",
    1024: "Pressing Full-Back",
    2048: "Holding Full-Back",
    4096: "Wing-Back",
    8192: "Pressing Wing-Back",
    16384: "Holding Wing-Back",
    32768: "Defensive Midfielder",
    65536: "Dropping Defensive Midfielder",
    131072: "Pressing Defensive Midfielder",
    262144: "Screening Defensive Midfielder",
    524288: "Wide-Cover Defensive Midfielder",
    1048576: "Central Midfielder",
    134217728: "Pressing Central Midfielder",
    268435456: "Screening Central Midfielder",
    536870912: "Wide-Cover Central Midfielder",
    1073741824: "Attacking Midfielder",
    2147483648: "Tracking Attacking Midfielder",
    4294967296: "Central Outlet Midfielder",
    8589934592: "Splitting Attacking Midfielder",
    34359738368: "Wide Midfielder",
    68719476736: "Tracking Wide Midfielder",
    137438953472: "Wide Outlet Midfielder",
    274877906944: "Winger",
    549755813888: "Tracking Winger",
    1099511627776: "Inverting Outlet Winger",
    2199023255552: "Wide Outlet Winger",
    4398046511104: "Centre Forward",
    8796093022208: "Tracking Centre Forward",
    17592186044416: "Central Outlet Centre Forward",
    35184372088832: "Splitting Outlet Centre Forward",
}


@dataclass(frozen=True, slots=True)
class RoleSelection:
    """One slot's role selection in a single phase."""

    position: str
    role: str
    duty: str

    def description(self) -> str:
        if self.duty == "Unspecified":
            return self.role
        return f"{self.role} ({self.duty})"


@dataclass(frozen=True, slots=True)
class DecodedTactic:
    """A fully decoded FM26 tactic record."""

    name: str
    tactical_style: str
    mentality: str
    passing_directness: str
    attacking_transition: str
    attacking_width: str
    creative_freedom: str
    time_wasting: str
    in_possession: list[RoleSelection]
    out_of_possession: list[RoleSelection]

    def markdown(self) -> str:
        lines: list[str] = []
        lines.append(f"Tactical style: {self.tactical_style}")
        lines.append(f"Mentality: {self.mentality}")
        lines.append("")
        lines.append("### Core team instructions")
        lines.append(f"- Passing directness: {self.passing_directness}")
        lines.append(f"- Attacking transition: {self.attacking_transition}")
        lines.append(f"- Attacking width: {self.attacking_width}")
        lines.append(f"- Creative freedom: {self.creative_freedom}")
        lines.append(f"- Time wasting: {self.time_wasting}")
        lines.append("")
        lines.append("### In possession")
        for role in self.in_possession:
            lines.append(f"- {role.position}: {role.description()}")
        lines.append("")
        lines.append("### Out of possession")
        for role in self.out_of_possession:
            lines.append(f"- {role.position}: {role.description()}")
        return "\n".join(lines) + "\n"


@dataclass(frozen=True, slots=True)
class _RoleRecord:
    position_mask: int
    selection: int


class Fm26TacticDecoder:
    """Decode FM26 tactic payloads (``.tac`` resources) from FMF archives."""

    def decode(self, payload: bytes) -> DecodedTactic:
        if len(payload) < 64 or not _matches_at(payload, 0, _TACTIC_MAGIC):
            raise ValueError("The embedded tactic data is not a supported FM26 tactic")

        name_length = int.from_bytes(payload[16:20], "little", signed=False)
        name_offset = 20
        if name_length <= 0 or name_length > 1024 or name_offset > len(payload) - name_length:
            raise ValueError("The embedded tactic name is damaged")
        name = payload[name_offset : name_offset + name_length].decode("utf-8")
        settings_offset = name_offset + name_length + 12
        if settings_offset > len(payload) - 6:
            raise ValueError("The embedded tactic settings are truncated")

        passing_directness = _option(_PASSING_DIRECTNESS, payload[settings_offset])
        attacking_transition = _option(_ATTACKING_TRANSITIONS, payload[settings_offset + 1])
        mentality = _option(_MENTALITIES, payload[settings_offset + 2])
        attacking_width = _option(_ATTACKING_WIDTHS, payload[settings_offset + 3])
        creative_freedom = _option(_CREATIVE_FREEDOM, payload[settings_offset + 4])
        time_wasting = _option(_TIME_WASTING, payload[settings_offset + 5])

        first_role = _index_of(payload, _ROLE_MARKER, settings_offset)
        if first_role < 0:
            raise ValueError("The embedded tactic contains no player roles")
        tactical_style = _find_tactical_style(payload, settings_offset, first_role, name)
        records = self._parse_role_records(payload, first_role)
        if len(records) < 2 or len(records) % 2 != 0:
            raise ValueError("The embedded tactic role data is incomplete")

        in_possession: list[RoleSelection] = []
        out_of_possession: list[RoleSelection] = []
        for index, record in enumerate(records):
            in_phase = index % 2 == 0
            role_table = _IN_POSSESSION_ROLES if in_phase else _OUT_OF_POSSESSION_ROLES
            role_value = record.selection & ~_DUTY_MASK
            role = role_table.get(role_value, f"Unknown role (0x{role_value:X})")
            duty = _duty(record.selection)
            selection = RoleSelection(_position(record.position_mask), role, duty)
            (in_possession if in_phase else out_of_possession).append(selection)

        return DecodedTactic(
            name=name,
            tactical_style=tactical_style,
            mentality=mentality,
            passing_directness=passing_directness,
            attacking_transition=attacking_transition,
            attacking_width=attacking_width,
            creative_freedom=creative_freedom,
            time_wasting=time_wasting,
            in_possession=in_possession,
            out_of_possession=out_of_possession,
        )

    @staticmethod
    def _parse_role_records(payload: bytes, first_role: int) -> list[_RoleRecord]:
        records: list[_RoleRecord] = []
        offset = first_role
        while _matches_at(payload, offset, _ROLE_MARKER):
            position_mask = _int_le(payload, offset + 3)
            option_count = _int_le(payload, offset + 11)
            if option_count < 0 or option_count > 128:
                raise ValueError("The embedded tactic contains an invalid role option count")
            selected_offset = offset + 15 + 24 * option_count
            if selected_offset > len(payload) - 12:
                raise ValueError("The embedded tactic role data is truncated")
            selection = _long_le(payload, selected_offset + 4)
            records.append(_RoleRecord(position_mask, selection))
            offset = selected_offset + 12
            if (
                not _matches_at(payload, offset, _ROLE_MARKER)
                and offset < len(payload)
                and _matches_at(payload, offset + 1, _ROLE_MARKER)
            ):
                offset += 1
        return records


def _option(options: dict[int, str], raw_value: int) -> str:
    return options.get(raw_value & 0xFF, f"Unknown (code {raw_value & 0xFF})")


def _find_tactical_style(payload: bytes, start: int, end: int, tactic_name: str) -> str:
    """Find a tactical style string in the settings slice.

    Mirrors the Java behaviour: scan the slice for a readable UTF-8 string
    that is neither the tactic name nor all-non-letter, returning the last
    match. Defaults to ``"Custom"`` when nothing qualifies.
    """
    result: str | None = None
    cursor = start
    while cursor <= end - 5:
        length = _int_le(payload, cursor)
        if length <= 0 or length > 128 or cursor + 4 + length > end:
            cursor += 1
            continue
        if not _readable(payload, cursor + 4, length):
            cursor += 1
            continue
        candidate = payload[cursor + 4 : cursor + 4 + length].decode("utf-8").strip()
        if candidate != tactic_name and any(ch.isalpha() for ch in candidate):
            result = candidate
        cursor += 1
    return result if result is not None else "Custom"


def _duty(selected: int) -> str:
    for duty_value, label in _DUTIES.items():
        if (selected & duty_value) != 0:
            return label
    return "Unspecified"


def _position(raw_mask: int) -> str:
    mask = raw_mask & 0xFFFFFFFF
    left = bool(mask & _LEFT_SIDED)
    right = bool(mask & _RIGHT_SIDED)
    base = mask & 0x1FFFF
    if base == 0x1:
        return "GK"
    if base == 0x2:
        return "SW"
    if base == 0x4:
        return "DR"
    if base == 0x8:
        return "DL"
    if base == 0x10:
        return _sided("DC", left, right)
    if base == 0x20:
        return "WBR"
    if base == 0x40:
        return "WBL"
    if base == 0x80:
        return _sided("DM", left, right)
    if base == 0x100:
        return "MR"
    if base == 0x200:
        return "ML"
    if base == 0x400:
        return _sided("MC", left, right)
    if base == 0x800:
        return "AMR"
    if base == 0x1000:
        return "AML"
    if base == 0x2000:
        return _sided("AMC", left, right)
    if base == 0x4000:
        return _sided("ST", left, right)
    if base == 0x8000:
        return "STR"
    if base == 0x10000:
        return "STL"
    return f"Position 0x{mask:X}"


def _sided(centre: str, left: bool, right: bool) -> str:
    if left:
        return f"{centre}L"
    if right:
        return f"{centre}R"
    return centre


def _readable(payload: bytes, offset: int, length: int) -> bool:
    for index in range(offset, offset + length):
        value = payload[index] & 0xFF
        if value < 0x20 or value == 0x7F:
            return False
    return True


def _int_le(payload: bytes, offset: int) -> int:
    if offset < 0 or offset > len(payload) - 4:
        raise IndexError(offset)
    return int.from_bytes(payload[offset : offset + 4], "little", signed=False)


def _long_le(payload: bytes, offset: int) -> int:
    if offset < 0 or offset > len(payload) - 8:
        raise IndexError(offset)
    return int.from_bytes(payload[offset : offset + 8], "little", signed=False)


def _index_of(payload: bytes, needle: bytes, start: int) -> int:
    start = max(0, start)
    last = len(payload) - len(needle)
    for offset in range(start, last + 1):
        if _matches_at(payload, offset, needle):
            return offset
    return -1


def _matches_at(payload: bytes, offset: int, expected: bytes) -> bool:
    if offset < 0 or offset > len(payload) - len(expected):
        return False
    return payload[offset : offset + len(expected)] == expected
