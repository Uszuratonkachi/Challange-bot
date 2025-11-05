import aiosqlite
from pathlib import Path

DB_FILE = Path("challenge.db")

CREATE_REPORTS_SQL = """
CREATE TABLE IF NOT EXISTS reports (
    user_id INTEGER,
    name TEXT,
    steps INTEGER DEFAULT 0,
    pages INTEGER DEFAULT 0,
    no_sugar INTEGER DEFAULT 0,
    date TEXT,
    PRIMARY KEY (user_id, date)
);
"""

CREATE_PENALTIES_SQL = """
CREATE TABLE IF NOT EXISTS penalties (
    name TEXT PRIMARY KEY,
    r_flags INTEGER DEFAULT 0,
    a_flags INTEGER DEFAULT 0,
    ns_flags INTEGER DEFAULT 0,
    active INTEGER DEFAULT 1
);
"""

CREATE_USER_NICKS_SQL = """
CREATE TABLE IF NOT EXISTS user_nicks (
    user_id INTEGER PRIMARY KEY,
    nick TEXT NOT NULL
);
"""

async def init_db():
    async with aiosqlite.connect(DB_FILE) as db:
        await db.execute(CREATE_REPORTS_SQL)
        await db.execute(CREATE_PENALTIES_SQL)
        await db.execute(CREATE_USER_NICKS_SQL)
        await db.commit()

# reports helpers
async def get_report(db: aiosqlite.Connection, user_id: int, date_iso: str):
    cur = await db.execute(
        "SELECT user_id, name, steps, pages, no_sugar, date FROM reports WHERE user_id = ? AND date = ?",
        (user_id, date_iso),
    )
    row = await cur.fetchone()
    await cur.close()
    return row

async def upsert_report(db: aiosqlite.Connection, user_id: int, name: str, steps: int, pages: int, no_sugar: int, date_iso: str):
    await db.execute(
        """
        INSERT INTO reports(user_id, name, steps, pages, no_sugar, date)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(user_id, date) DO UPDATE SET
            name=excluded.name,
            steps=excluded.steps,
            pages=excluded.pages,
            no_sugar=excluded.no_sugar
        """,
        (user_id, name, steps, pages, no_sugar, date_iso),
    )
    await db.commit()  # 🔥 фикс

async def delete_all_reports_for_date(db: aiosqlite.Connection, date_iso: str):
    await db.execute("DELETE FROM reports WHERE date = ?", (date_iso,))
    await db.commit()

async def get_all_reports_for_date(db: aiosqlite.Connection, date_iso: str):
    cur = await db.execute(
        "SELECT user_id, name, steps, pages, no_sugar FROM reports WHERE date = ? ORDER BY name",
        (date_iso,),
    )
    rows = await cur.fetchall()
    await cur.close()
    return rows

# penalties helpers
async def ensure_penalty_row(db: aiosqlite.Connection, name: str):
    await db.execute(
        "INSERT OR IGNORE INTO penalties(name, r_flags, a_flags, ns_flags, active) VALUES (?, 0, 0, 0, 1)",
        (name,),
    )
    await db.commit()

async def get_penalty(db: aiosqlite.Connection, name: str):
    cur = await db.execute(
        "SELECT name, r_flags, a_flags, ns_flags, active FROM penalties WHERE name = ?",
        (name,),
    )
    row = await cur.fetchone()
    await cur.close()
    return row

async def update_penalty(db: aiosqlite.Connection, name: str, r_delta: int = 0, a_delta: int = 0, ns_delta: int = 0, set_active: bool | None = None):
    await ensure_penalty_row(db, name)
    if r_delta or a_delta or ns_delta:
        await db.execute(
            "UPDATE penalties SET r_flags = r_flags + ?, a_flags = a_flags + ?, ns_flags = ns_flags + ? WHERE name = ?",
            (r_delta, a_delta, ns_delta, name),
        )
    if set_active is not None:
        await db.execute("UPDATE penalties SET active = ? WHERE name = ?", (1 if set_active else 0, name))
    await db.commit()  # 🔥 фикс
