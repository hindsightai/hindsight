"""Sessions keep their turns and their moments in tables: one row per message, one per moment.

A session used to buffer only the lines its next save would write (what was said, one line per tool
call) in its own row, and dropped them once saved: the conversation could be read back only from the
document. Now every message the client sends is a row of ``session_turns``, numbered by ``seq`` in
the session, with tool outputs kept. A save reads the turns after ``sessions.saved_seq``.

``session_checks`` holds one row per moment the watcher saw (checked or set aside): its short record
in ``record``, and on the rows that wrote a thought the thought itself in ``note``, with its number in
the session (``note_seq``, what a client acknowledges) and in the bank (``note_number``, what the agent
names). A check inserts one row and a verdict updates one, where the session row's arrays were
rewritten whole on each (2026-12-09).

Both tables are kept ``HINDSIGHT_API_SESSION_RETENTION_DAYS`` (by ``created_at`` / ``at``, indexed for
the sweep); a turn not saved into the document yet is never removed.

The layout copies the knowledge-bank passages (``kb_passages``): a few fixed columns, the message
body in ``data``, and the searchable words in ``text`` with ``search_vector`` written for it. The
text-search reconcile (``migrations.ensure_text_search_extension``) moves ``search_vector`` and its
index to the configured backend at startup, as it does for the passages; this creates the native
shape: a stored ``tsvector`` of the first and last 4 KB of a long turn, with a GIN index over
``(bank_id, search_vector)`` (``_text_search.create_session_turns_native_index`` has the measurements).
Oracle gets an Oracle Text index over ``text`` instead.

Revision ID: b5d1e8a3c7f2
Revises: f3a9c2d7e4b1
Create Date: 2026-12-07
"""

from collections.abc import Sequence

from alembic import context, op

from hindsight_api._text_search import create_session_turns_native_index
from hindsight_api.alembic._dialect import run_for_dialect

revision: str = "b5d1e8a3c7f2"
down_revision: str | Sequence[str] | None = "f3a9c2d7e4b1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _pg_schema_prefix() -> str:
    """Schema-qualifier for raw SQL on PG (multi-tenant search_path)."""
    schema = context.config.get_main_option("target_schema")
    return f'"{schema}".' if schema else ""


def _pg_upgrade() -> None:
    schema = _pg_schema_prefix()
    op.execute(
        f"""
        CREATE TABLE IF NOT EXISTS {schema}session_turns (
            bank_id       TEXT NOT NULL,
            session_id    TEXT NOT NULL,
            seq           BIGINT NOT NULL,
            role          TEXT NOT NULL,
            created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
            text          TEXT,
            data          JSONB NOT NULL DEFAULT '{{}}'::jsonb,
            search_vector tsvector,
            PRIMARY KEY (bank_id, session_id, seq),
            FOREIGN KEY (bank_id) REFERENCES {schema}banks(bank_id) ON DELETE CASCADE
        )
        """
    )
    # GIN over (bank_id, search_vector) with btree_gin when it can be installed, fastupdate off: the
    # numbers are on create_session_turns_native_index, which the text-search reconcile uses too.
    create_session_turns_native_index(op.get_bind(), schema)
    op.execute(f"CREATE INDEX IF NOT EXISTS idx_session_turns_created ON {schema}session_turns (created_at)")
    op.execute(
        f"""
        CREATE TABLE IF NOT EXISTS {schema}session_checks (
            bank_id     TEXT NOT NULL,
            session_id  TEXT NOT NULL,
            seq         BIGINT NOT NULL,
            at          TIMESTAMPTZ NOT NULL DEFAULT now(),
            note_seq    INTEGER,
            note_number INTEGER,
            record      JSONB NOT NULL,
            note        JSONB,
            PRIMARY KEY (bank_id, session_id, seq),
            FOREIGN KEY (bank_id) REFERENCES {schema}banks(bank_id) ON DELETE CASCADE
        )
        """
    )
    op.execute(f"CREATE INDEX IF NOT EXISTS idx_session_checks_at ON {schema}session_checks (at)")
    # A thought by its number in the bank: the session list's "#123" search, and the notes an earlier
    # run of a job set aside.
    op.execute(
        f"CREATE INDEX IF NOT EXISTS idx_session_checks_note_number ON {schema}session_checks (bank_id, note_number) "
        "WHERE note_number IS NOT NULL"
    )


def _pg_downgrade() -> None:
    schema = _pg_schema_prefix()
    op.execute(f"DROP TABLE IF EXISTS {schema}session_checks")
    op.execute(f"DROP TABLE IF EXISTS {schema}session_turns")


def _oracle_execute_ignoring(sql: str, *codes: int) -> None:
    """Run a DDL statement and swallow the given ORA- codes (already exists / already gone)."""
    checks = " OR ".join(f"SQLCODE = {c}" for c in codes)
    block = f"BEGIN EXECUTE IMMEDIATE :stmt; EXCEPTION WHEN OTHERS THEN IF {checks} THEN NULL; ELSE RAISE; END IF; END;"
    op.get_bind().exec_driver_sql(block, {"stmt": sql.strip()})


def _oracle_upgrade() -> None:
    # Same shape as PG, minus search_vector: Oracle Text indexes ``text`` itself (CONTAINS), as on
    # memory_units and mental_models. SYNC (ON COMMIT) keeps it current without a maintenance job.
    _oracle_execute_ignoring(
        """
        CREATE TABLE session_turns (
            bank_id    VARCHAR2(256) NOT NULL,
            session_id VARCHAR2(256) NOT NULL,
            seq        NUMBER(19) NOT NULL,
            role       VARCHAR2(32) NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE DEFAULT SYSTIMESTAMP NOT NULL,
            text       CLOB,
            data       CLOB DEFAULT '{}' NOT NULL CONSTRAINT session_turns_data_json CHECK (data IS JSON),
            CONSTRAINT pk_session_turns PRIMARY KEY (bank_id, session_id, seq),
            CONSTRAINT fk_session_turns_bank FOREIGN KEY (bank_id) REFERENCES banks(bank_id) ON DELETE CASCADE
        )
        """,
        -955,
    )
    _oracle_execute_ignoring(
        "CREATE INDEX idx_session_turns_text_search ON session_turns(text) "
        "INDEXTYPE IS CTXSYS.CONTEXT PARAMETERS ('SYNC (ON COMMIT)')",
        -955,
    )
    _oracle_execute_ignoring("CREATE INDEX idx_session_turns_created ON session_turns (created_at)", -955)
    _oracle_execute_ignoring(
        """
        CREATE TABLE session_checks (
            bank_id     VARCHAR2(256) NOT NULL,
            session_id  VARCHAR2(256) NOT NULL,
            seq         NUMBER(19) NOT NULL,
            at          TIMESTAMP WITH TIME ZONE DEFAULT SYSTIMESTAMP NOT NULL,
            note_seq    NUMBER(10),
            note_number NUMBER(10),
            record      CLOB NOT NULL CONSTRAINT session_checks_record_json CHECK (record IS JSON),
            note        CLOB CONSTRAINT session_checks_note_json CHECK (note IS JSON),
            CONSTRAINT pk_session_checks PRIMARY KEY (bank_id, session_id, seq),
            CONSTRAINT fk_session_checks_bank FOREIGN KEY (bank_id) REFERENCES banks(bank_id) ON DELETE CASCADE
        )
        """,
        -955,
    )
    _oracle_execute_ignoring("CREATE INDEX idx_session_checks_at ON session_checks (at)", -955)
    # No partial index on Oracle: a row whose key is all NULL is not stored in a B-tree anyway.
    _oracle_execute_ignoring(
        "CREATE INDEX idx_session_checks_note_number ON session_checks (bank_id, note_number)", -955
    )


def _oracle_downgrade() -> None:
    _oracle_execute_ignoring("DROP TABLE session_checks", -942)
    _oracle_execute_ignoring("DROP TABLE session_turns", -942)


def upgrade() -> None:
    run_for_dialect(pg=_pg_upgrade, oracle=_oracle_upgrade)


def downgrade() -> None:
    run_for_dialect(pg=_pg_downgrade, oracle=_oracle_downgrade)
