from collections.abc import Iterable, Mapping
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

SCHEMA = """
CREATE TABLE IF NOT EXISTS competitions (
 id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, source_address INTEGER,
 nation TEXT, reputation INTEGER, gender TEXT
);
CREATE TABLE IF NOT EXISTS clubs (
 id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, source_address INTEGER, gender TEXT,
 competition TEXT, competition_id INTEGER, reputation INTEGER, nation TEXT,
 balance INTEGER, transfer_budget INTEGER, payroll_budget INTEGER,
 training_facilities INTEGER, youth_facilities INTEGER, youth_coaching INTEGER,
 youth_recruitment INTEGER, corporate_facilities INTEGER
);
CREATE TABLE IF NOT EXISTS players (
 id INTEGER PRIMARY KEY AUTOINCREMENT, unique_id INTEGER, player_index TEXT,
 record_address TEXT, name TEXT, gender TEXT, nationality TEXT, club TEXT,
 club_id INTEGER, playing_club TEXT, playing_club_id INTEGER, loan_club TEXT,
 is_loaned_out TEXT, current_reputation INTEGER, home_reputation INTEGER,
 world_reputation INTEGER, ca INTEGER, pa INTEGER, asking_price INTEGER,
 asking_price_raw INTEGER, joined_club_date TEXT, transfer_listed INTEGER,
 listed_for_loan INTEGER, transfer_agreed INTEGER, future_transfer_club TEXT,
 future_transfer_date TEXT, future_transfer_contract_end_date TEXT, injured INTEGER,
 injury TEXT, injury_start_date TEXT, injury_expected_return TEXT,
 contract_end_date TEXT, salary_pa INTEGER, salary_weekly_raw INTEGER,
 date_of_birth TEXT, age TEXT, age_as_of TEXT, height_cm INTEGER,
 goalkeeper INTEGER, defender_left INTEGER, defender_central INTEGER,
 defender_right INTEGER, wing_back_left INTEGER, defensive_midfielder INTEGER,
 wing_back_right INTEGER, midfielder_left INTEGER, midfielder_central INTEGER,
 midfielder_right INTEGER, attacking_midfielder_left INTEGER,
 attacking_midfielder_central INTEGER, attacking_midfielder_right INTEGER,
 striker INTEGER, crossing INTEGER, dribbling INTEGER, finishing INTEGER,
 heading INTEGER, long_shots INTEGER, marking INTEGER, off_the_ball INTEGER,
 passing INTEGER, penalties INTEGER, tackling INTEGER, vision INTEGER,
 handling INTEGER, aerial_ability INTEGER, command_of_area INTEGER,
 communication INTEGER, kicking INTEGER, throwing INTEGER, anticipation INTEGER,
 decisions INTEGER, one_on_ones INTEGER, positioning INTEGER, reflexes INTEGER,
 first_touch INTEGER, technique INTEGER, left_foot INTEGER, right_foot INTEGER,
 flair INTEGER, corners INTEGER, teamwork INTEGER, work_rate INTEGER,
 long_throws INTEGER, eccentricity INTEGER, rushing_out INTEGER,
 tendency_to_punch INTEGER, acceleration INTEGER, free_kicks INTEGER,
 strength INTEGER, stamina INTEGER, pace INTEGER, jumping_reach INTEGER,
 leadership INTEGER, dirtiness INTEGER, balance INTEGER, bravery INTEGER,
 consistency INTEGER, aggression INTEGER, agility INTEGER, important_matches INTEGER,
 injury_proneness INTEGER, versatility INTEGER, natural_fitness INTEGER,
 determination INTEGER, composure INTEGER, concentration INTEGER,
 adaptability INTEGER, ambition INTEGER, loyalty INTEGER, pressure INTEGER,
 professionalism INTEGER, sportsmanship INTEGER, temperament INTEGER, controversy INTEGER
);
CREATE TABLE IF NOT EXISTS staff (
 id INTEGER PRIMARY KEY AUTOINCREMENT, staff_index INTEGER, record_address TEXT,
 unique_id INTEGER, name TEXT, gender TEXT, nationality TEXT, club TEXT,
 club_id INTEGER, division TEXT, job_id INTEGER, job TEXT, date_of_birth TEXT,
 age INTEGER, age_as_of TEXT, salary_weekly_raw INTEGER, contract_end_date TEXT,
 home_reputation INTEGER, current_reputation INTEGER, world_reputation INTEGER,
 ca INTEGER, pa INTEGER, attacking INTEGER, defending INTEGER, fitness INTEGER,
 possession INTEGER, technical INTEGER, tactical INTEGER, set_pieces INTEGER,
 determination INTEGER, people_management INTEGER, motivating INTEGER,
 judging_player_ability INTEGER, judging_player_potential INTEGER,
 judging_staff_ability INTEGER, negotiating INTEGER, tactical_knowledge INTEGER,
 physiotherapy INTEGER, sports_science INTEGER, data_analysis INTEGER,
 working_with_youngsters INTEGER, goalkeeping_distribution INTEGER,
 goalkeeping_handling INTEGER, goalkeeping_shot_stopping INTEGER,
 authority INTEGER, goalkeeping INTEGER
);
CREATE TABLE IF NOT EXISTS load_metadata (meta_key TEXT PRIMARY KEY, meta_value TEXT);
CREATE TABLE IF NOT EXISTS fm_role (
 id INTEGER PRIMARY KEY AUTOINCREMENT, game TEXT NOT NULL, position_group TEXT NOT NULL,
 role_name TEXT NOT NULL, phase TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS fm_attribute (
 id INTEGER PRIMARY KEY AUTOINCREMENT, attribute_name TEXT UNIQUE NOT NULL
);
CREATE TABLE IF NOT EXISTS fm_role_attribute (
 role_id INTEGER NOT NULL, attribute_id INTEGER NOT NULL,
 attribute_priority TEXT NOT NULL, sort_order INTEGER NOT NULL,
 PRIMARY KEY(role_id, attribute_id, attribute_priority)
);
CREATE TABLE IF NOT EXISTS recruitment_case (
 career_key TEXT NOT NULL DEFAULT 'legacy', player_unique_id INTEGER NOT NULL,
 interest_status TEXT, deal_stage TEXT, quoted_fee INTEGER, quoted_weekly_wage INTEGER,
 note TEXT, source TEXT, observed_game_date TEXT, valid_until_game_date TEXT,
 updated_at TEXT, PRIMARY KEY(career_key, player_unique_id)
);
CREATE TABLE IF NOT EXISTS tactic_context (
 id INTEGER PRIMARY KEY, file_name TEXT NOT NULL, fmf_data BLOB NOT NULL,
 fingerprint TEXT NOT NULL, uploaded_at TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX IF NOT EXISTS idx_players_unique_id ON players(unique_id);
CREATE INDEX IF NOT EXISTS idx_players_name ON players(name);
CREATE INDEX IF NOT EXISTS idx_clubs_name ON clubs(name);
CREATE INDEX IF NOT EXISTS idx_staff_unique_id ON staff(unique_id);
CREATE INDEX IF NOT EXISTS idx_staff_name ON staff(name);
"""

TABLES = {
    "competitions",
    "clubs",
    "players",
    "staff",
    "load_metadata",
    "fm_role",
    "fm_attribute",
    "fm_role_attribute",
    "recruitment_case",
    "tactic_context",
}


class Database:
    def __init__(self, url: str) -> None:
        self.url = url
        self.engine: AsyncEngine = create_async_engine(url)

    async def initialize(self) -> None:
        async with self.engine.begin() as connection:
            for statement in SCHEMA.split(";"):
                if statement.strip():
                    await connection.execute(text(statement))

    async def close(self) -> None:
        await self.engine.dispose()

    async def seed_rows(self, table: str, rows: Iterable[Mapping[str, Any]]) -> None:
        if table not in TABLES:
            raise ValueError(f"Unknown table: {table}")
        async with self.engine.begin() as connection:
            for row in rows:
                if not row:
                    continue
                columns = list(row)
                if not all(column.replace("_", "").isalnum() for column in columns):
                    raise ValueError("Invalid column name")
                names = ", ".join(columns)
                values = ", ".join(f":{column}" for column in columns)
                await connection.execute(text(f"INSERT INTO {table} ({names}) VALUES ({values})"), dict(row))

    async def fetch_all(self, statement: str, parameters: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
        async with self.engine.connect() as connection:
            result = await connection.execute(text(statement), dict(parameters or {}))
            return [dict(row) for row in result.mappings().all()]

    async def fetch_one(self, statement: str, parameters: Mapping[str, Any] | None = None) -> dict[str, Any] | None:
        rows = await self.fetch_all(statement, parameters)
        return rows[0] if rows else None

    async def execute(self, statement: str, parameters: Mapping[str, Any] | None = None) -> None:
        async with self.engine.begin() as connection:
            await connection.execute(text(statement), dict(parameters or {}))
