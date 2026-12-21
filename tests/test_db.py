import importlib
import os
import sqlite3
import stat

import pytest

import db
import settings


def test_migrate_creates_every_table(con):
    names = {r["name"] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"meta","exchange","edition","person","edition_people","participant","pairing",
            "wish_item","profile_field","profile_value","login_failure","draw_exclusion","draw_preview"} <= names
    assert con.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()[0] == "5"


def test_migrate_is_idempotent(con):
    db.migrate(con); db.migrate(con)
    assert con.execute("SELECT COUNT(*) FROM meta WHERE key='schema_version'").fetchone()[0] == 1


def test_v1_database_upgrades_to_the_current_version_keeping_its_rows(tmp_path):
    path = str(tmp_path / "v1.db")
    c = db.connect(path)
    with db.transaction(c):                       # a database as the v1 release made it
        db.MIGRATIONS[1](c)
        c.execute("INSERT INTO meta (key, value) VALUES ('schema_version', '1')")
    c.execute("INSERT INTO exchange (id, slug, name, password_hash, link_token) VALUES (1, 'family', 'Family', 'h', 't')")
    c.execute("INSERT INTO edition (id, exchange_id, label, year, created_at) VALUES (1, 1, '2026', 2026, 5)")
    c.execute("INSERT INTO person (id, exchange_id, name) VALUES (1, 1, 'Sam')")
    c.execute("INSERT INTO wish_item (id, edition_id, person_id, title, url, note, sort_order, version, created_at, "
              "updated_at, updated_by) VALUES (7, 1, 1, 'Socks', 'https://example.com/s', 'blue', 3, 4, 5, 6, 'Alex')")
    assert "deleted_at" not in {r["name"] for r in c.execute("PRAGMA table_info(wish_item)")}
    db.migrate(c)
    assert c.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()[0] == str(db.SCHEMA_VERSION) == "5"
    row = c.execute("SELECT * FROM wish_item").fetchone()
    assert dict(row) == {"id": 7, "edition_id": 1, "person_id": 1, "title": "Socks", "url": "https://example.com/s",
                         "note": "blue", "sort_order": 3, "version": 4, "created_at": 5, "updated_at": 6,
                         "updated_by": "Alex", "deleted_at": None, "bought_at": None, "bought_by": None}
    assert {"draw_exclusion", "draw_preview"} <= {r[0] for r in c.execute("SELECT name FROM sqlite_master")}  # v1 -> v3
    before = [tuple(r) for r in c.execute("SELECT * FROM sqlite_master ORDER BY name")]
    db.migrate(c)                                 # a second start changes nothing
    assert [tuple(r) for r in c.execute("SELECT * FROM sqlite_master ORDER BY name")] == before
    assert c.execute("SELECT COUNT(*) FROM wish_item").fetchone()[0] == 1
    c.close()


def v2_database(path):
    """A database as the v2 release left it, with a row in every table the family fills in."""
    c = db.connect(path)
    with db.transaction(c):
        db.MIGRATIONS[1](c)
        db.MIGRATIONS[2](c)
        c.execute("INSERT INTO meta (key, value) VALUES ('schema_version', '2')")
    c.execute("INSERT INTO exchange (id, slug, name, password_hash, link_token) VALUES (1, 'family', 'Family', 'h', 't')")
    c.execute("INSERT INTO edition (id, exchange_id, label, year, status, created_at) VALUES (1, 1, '2025', 2025, 'paired', 5)")
    c.execute("INSERT INTO edition (id, exchange_id, label, year, created_at) VALUES (2, 1, '2026', 2026, 6)")
    c.executemany("INSERT INTO person (id, exchange_id, name, household) VALUES (?, 1, ?, ?)",
                  [(1, "Alex", "One"), (2, "Sam", "One"), (3, "Jordan", None)])
    c.executemany("INSERT INTO edition_people VALUES (?, ?)", [(e, p) for e in (1, 2) for p in (1, 2, 3)])
    c.executemany("INSERT INTO pairing VALUES (1, ?, ?)", [(1, 3), (3, 2), (2, 1)])
    c.execute("INSERT INTO pairing VALUES (2, 1, NULL)")
    c.execute("INSERT INTO participant VALUES (2, 1, 'about me', 'https://amazon.com/hz/wishlist/ls/ABC', 2, 9, 'Sam')")
    c.execute("INSERT INTO wish_item (id, edition_id, person_id, title, url, note, sort_order, version, created_at, "
              "updated_at, updated_by, deleted_at) VALUES (7, 2, 1, 'Socks', 'https://example.com/s', 'blue', 3, 4, 5, 6, "
              "'Alex', NULL), (8, 2, 1, 'Hat', NULL, NULL, 4, 2, 5, 6, 'Sam', 99)")
    c.execute("INSERT INTO profile_field (id, exchange_id, label) VALUES (1, 1, 'Shoe size')")
    c.execute("INSERT INTO profile_value VALUES (1, 1, '9', 7, 'Alex')")
    c.execute("INSERT INTO login_failure VALUES ('admin', 3)")
    return c


OLD_TABLES = ("meta", "exchange", "edition", "person", "edition_people", "participant", "pairing", "wish_item",
              "profile_field", "profile_value", "login_failure")


def dump(c, tables=OLD_TABLES):
    return {t: sorted(tuple(r) for r in c.execute(f"SELECT * FROM {t}")) for t in tables}


# Columns added to an old table since the version in the key: name -> (first version that has them, SQL added).
ADDED = {"pairing": (4, ", bought_at INTEGER"), "wish_item": (5, ", bought_at INTEGER, bought_by TEXT")}


def upgraded(c, old_version):
    """Migrates c to the current version and checks nothing the family typed moved: every old row is there column
    for column (columns added since old_version are NULL on every old row), no table was redefined beyond those
    added columns, and a second start is a no-op. Returns the new sqlite_master {name: sql}."""
    before = dump(c)
    old_schema = {r["name"]: r["sql"] for r in c.execute("SELECT name, sql FROM sqlite_master")}
    db.migrate(c)
    after = dump(c)
    assert after.pop("meta") == [("schema_version", "5")] and before.pop("meta") == [("schema_version", old_version)]
    new_schema = {r["name"]: r["sql"] for r in c.execute("SELECT name, sql FROM sqlite_master")}
    grown = {t: sql for t, (since, sql) in ADDED.items() if int(old_version) < since}
    for table, sql in grown.items():
        width = len(before[table][0])
        assert all(set(row[width:]) == {None} for row in after[table])   # the new columns, empty on every old row
        after[table] = [row[:width] for row in after[table]]
        assert new_schema[table].replace(sql, "") == old_schema[table]   # only the columns added
    assert after == before                                           # every old row, column for column
    assert {k: new_schema[k] for k in old_schema if k not in grown} == {k: v for k, v in old_schema.items()
                                                                        if k not in grown}  # no old table rebuilt
    assert c.execute("PRAGMA foreign_key_check").fetchall() == []
    snapshot = ([tuple(r) for r in c.execute("SELECT * FROM sqlite_master ORDER BY name")], dump(c))
    db.migrate(c)                                                    # a second start changes nothing
    assert ([tuple(r) for r in c.execute("SELECT * FROM sqlite_master ORDER BY name")], dump(c)) == snapshot
    return new_schema


def test_populated_v2_database_upgrades_keeping_every_row(tmp_path):
    c = v2_database(str(tmp_path / "v2.db"))
    new_schema = upgraded(c, "2")
    assert {"draw_exclusion", "draw_preview"} <= set(new_schema)
    assert c.execute("SELECT COUNT(*) FROM draw_exclusion").fetchone()[0] == 0
    c.close()


def test_v3_database_upgrades_to_v4(tmp_path):
    c = v2_database(str(tmp_path / "v3.db"))
    with db.transaction(c):                       # ... and as the v3 release left it
        db.MIGRATIONS[3](c)
        c.execute("UPDATE meta SET value = '3' WHERE key = 'schema_version'")
    c.execute("INSERT INTO draw_exclusion VALUES (2, 1, 3)")
    c.execute("INSERT INTO draw_preview (token, edition_id, lookback, pairs, created_at) VALUES ('t', 2, 1, '[]', 0)")
    draw_rows = dump(c, ("draw_exclusion", "draw_preview"))
    upgraded(c, "3")
    assert dump(c, ("draw_exclusion", "draw_preview")) == draw_rows
    assert c.execute("SELECT COUNT(*) FROM pairing WHERE bought_at IS NULL").fetchone()[0] == 4
    c.close()


def test_v4_database_upgrades_to_v5(tmp_path):
    c = v2_database(str(tmp_path / "v4.db"))
    with db.transaction(c):                       # ... and as the v4 release left it, with one gift marked bought
        db.MIGRATIONS[3](c)
        db.MIGRATIONS[4](c)
        c.execute("UPDATE meta SET value = '4' WHERE key = 'schema_version'")
    c.execute("UPDATE pairing SET bought_at = 5 WHERE edition_id = 1 AND giver_id = 1")
    upgraded(c, "4")
    assert c.execute("SELECT bought_at FROM pairing WHERE edition_id = 1 AND giver_id = 1").fetchone()[0] == 5
    assert c.execute("SELECT COUNT(*) FROM wish_item WHERE bought_at IS NOT NULL OR bought_by IS NOT NULL").fetchone()[0] == 0
    c.close()


def test_fresh_database_has_item_bought_columns(con):
    assert {"bought_at", "bought_by"} <= {r["name"] for r in con.execute("PRAGMA table_info(wish_item)")}


def test_fresh_database_has_bought_at(con):
    assert "bought_at" in {r["name"] for r in con.execute("PRAGMA table_info(pairing)")}


def test_v3_tables_hold_what_the_draw_needs(con, seed):
    lo, hi = sorted((seed.a, seed.b))
    con.execute("INSERT INTO draw_exclusion VALUES (?, ?, ?)", (seed.ed, lo, hi))
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("INSERT INTO draw_exclusion VALUES (?, ?, ?)", (seed.ed, lo, hi))      # once per pair
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("INSERT INTO draw_exclusion VALUES (?, ?, ?)", (seed.ed, hi, lo))      # stored in order
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("INSERT INTO draw_exclusion VALUES (?, ?, ?)", (seed.ed, lo, lo))
    con.execute("INSERT INTO draw_preview (token, edition_id, lookback, pairs, created_at) VALUES ('t', ?, 1, '[]', 0)",
                (seed.ed,))
    con.execute("DELETE FROM person WHERE id = ?", (lo,))
    assert con.execute("SELECT COUNT(*) FROM draw_exclusion").fetchone()[0] == 0
    con.execute("DELETE FROM edition WHERE id = ?", (seed.ed,))
    assert con.execute("SELECT COUNT(*) FROM draw_preview").fetchone()[0] == 0


def test_fresh_database_has_deleted_at(con):
    assert "deleted_at" in {r["name"] for r in con.execute("PRAGMA table_info(wish_item)")}


def test_pairing_constraints(con, seed):                     # seed: one exchange, edition, people a, b, c
    ins = "INSERT INTO pairing (edition_id, giver_id, recipient_id) VALUES (?,?,?)"
    con.execute(ins, (seed.ed, seed.a, seed.b))
    with pytest.raises(sqlite3.IntegrityError):
        con.execute(ins, (seed.ed, seed.a, seed.c))      # a giver twice
    # A draft may hold what Mark paired refuses (pairings.problems names it).
    con.execute(ins, (seed.ed, seed.c, seed.b))          # recipient twice
    con.execute(ins, (seed.ed, seed.b, seed.b))          # self


def test_healthz_is_open_and_bare(client):
    r = client.get("/healthz")
    assert r.status_code == 200 and r.get_json() == {"ok": True, "status": "ok", "commit": None}


def test_secret_key_file_is_0600(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.delenv("SECRET_KEY", raising=False)
    try:
        s = importlib.reload(settings)
        path = tmp_path / "secret.key"
        assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
        assert len(s.SECRET_KEY) == 32 and path.read_bytes() == s.SECRET_KEY
        assert importlib.reload(settings).SECRET_KEY == s.SECRET_KEY  # a second start keeps the key
    finally:
        monkeypatch.undo()
        importlib.reload(settings)


def test_secret_key_from_env_writes_no_file(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("SECRET_KEY", "from-the-env")
    try:
        assert importlib.reload(settings).SECRET_KEY == b"from-the-env"
        assert not (tmp_path / "secret.key").exists()
    finally:
        monkeypatch.undo()
        importlib.reload(settings)


def test_connect_sets_pragmas(con):
    assert con.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert con.execute("PRAGMA journal_mode").fetchone()[0] == "wal"


def test_schema_decisions(con, seed):
    def cols(t):
        return {r["name"]: r for r in con.execute(f"PRAGMA table_info({t})")}
    assert "password_salt" not in cols("exchange")
    assert cols("participant")["version"]["dflt_value"] == "1" and cols("wish_item")["version"]["dflt_value"] == "1"
    assert cols("pairing")["recipient_id"]["notnull"] == 0
    con.execute("INSERT INTO pairing (edition_id, giver_id, recipient_id) VALUES (?,?,NULL)", (seed.ed, seed.a))           # a draft row
    con.execute("INSERT INTO pairing (edition_id, giver_id, recipient_id) VALUES (?,?,NULL)", (seed.ed, seed.b))           # NULLs never collide
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("INSERT INTO edition (exchange_id, label, year, created_at) VALUES (?, 'x', 2026, 0)", (seed.ex,))
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("INSERT INTO person (exchange_id, name) VALUES (?, 'Alex')", (seed.ex,))
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("INSERT INTO login_failure VALUES ('other', 0)")
