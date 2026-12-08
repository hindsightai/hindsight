"""A vector backend switch over existing knowledge-bank passages refuses to start, as memory banks do.

The knowledge store builds its vector indexes itself on first use; the startup reconcile
(`ensure_vector_extension`) only has to refuse when passages already sit under an index of another type.
"""

import pytest
from sqlalchemy import create_engine, text

from hindsight_api.migrations import (
    _kb_vector_tables_on_other_index,
    convert_knowledge_backends,
    ensure_text_search_extension,
    ensure_vector_extension,
    run_migrations,
)


def _reset(engine, schema: str) -> None:
    with engine.connect() as conn:
        conn.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        conn.commit()


def _kb_on_ivfflat(engine, schema: str, *, rows: int) -> None:
    """Passages under an index that is not the configured pgvector's HNSW: the state a backend switch leaves."""
    with engine.connect() as conn:
        conn.execute(text(f'ALTER TABLE "{schema}".kb_passages ALTER COLUMN embedding TYPE vector(3)'))
        conn.execute(text("SET session_replication_role = replica"))  # skip the kb_documents foreign key
        for i in range(rows):
            conn.execute(
                text(
                    f'INSERT INTO "{schema}".kb_passages (bank_id, document_id, idx, modality, embedding) '
                    "VALUES ('b', 'd', :i, 'text', '[1,0,0]')"
                ),
                {"i": i},
            )
        conn.execute(text("SET session_replication_role = DEFAULT"))
        conn.execute(
            text(f'CREATE INDEX idx_kbp_emb_x ON "{schema}".kb_passages USING ivfflat (embedding vector_cosine_ops)')
        )
        conn.commit()


@pytest.mark.xdist_group("vecidx_pg0")
def test_populated_kb_passages_refuse_a_vector_backend_switch(fresh_db_url):
    schema = "kbvec_populated"
    engine = create_engine(fresh_db_url)
    try:
        _reset(engine, schema)
        run_migrations(fresh_db_url, schema=schema)
        _kb_on_ivfflat(engine, schema, rows=2)

        with pytest.raises(RuntimeError, match=r"(?s)kb_passages\(2 rows\).*repair-knowledge-bank"):
            ensure_vector_extension(fresh_db_url, vector_extension="pgvector", schema=schema)
    finally:
        _reset(engine, schema)
        engine.dispose()


@pytest.mark.xdist_group("vecidx_pg0")
def test_empty_kb_passages_leave_the_rebuild_to_the_store(fresh_db_url):
    schema = "kbvec_empty"
    engine = create_engine(fresh_db_url)
    try:
        _reset(engine, schema)
        run_migrations(fresh_db_url, schema=schema)
        _kb_on_ivfflat(engine, schema, rows=0)

        ensure_vector_extension(fresh_db_url, vector_extension="pgvector", schema=schema)  # no error
    finally:
        _reset(engine, schema)
        engine.dispose()


@pytest.mark.xdist_group("vecidx_pg0")
def test_convert_knowledge_backends_lets_a_refused_switch_start(fresh_db_url):
    """`hindsight-admin repair-knowledge-bank`: what startup refuses boots after it, passages untouched."""
    schema = "kbvec_convert"
    engine = create_engine(fresh_db_url)
    try:
        _reset(engine, schema)
        run_migrations(fresh_db_url, schema=schema)
        _kb_on_ivfflat(engine, schema, rows=2)
        with engine.connect() as conn:
            # Text search on another backend's shape: pg_textsearch's dummy TEXT column, no index.
            conn.execute(text(f'DROP INDEX "{schema}".idx_kb_passages_search'))
            conn.execute(text(f'ALTER TABLE "{schema}".kb_passages DROP COLUMN search_vector'))
            conn.execute(text(f'ALTER TABLE "{schema}".kb_passages ADD COLUMN search_vector TEXT'))
            conn.execute(text(f"UPDATE \"{schema}\".kb_passages SET text = 'hello world'"))
            conn.commit()
        with pytest.raises(RuntimeError, match="repair-knowledge-bank"):
            ensure_vector_extension(fresh_db_url, vector_extension="pgvector", schema=schema)
        with pytest.raises(RuntimeError, match="repair-knowledge-bank"):
            ensure_text_search_extension(fresh_db_url, text_search_extension="native", schema=schema)

        preview = convert_knowledge_backends(
            fresh_db_url, vector_extension="pgvector", text_search_extension="native", schema=schema, dry_run=True
        )
        assert preview.dropped_vector_indexes == ["idx_kbp_emb_x"] and preview.text_search_converted
        with pytest.raises(RuntimeError, match="repair-knowledge-bank"):  # the dry run changed nothing
            ensure_vector_extension(fresh_db_url, vector_extension="pgvector", schema=schema)

        result = convert_knowledge_backends(
            fresh_db_url, vector_extension="pgvector", text_search_extension="native", schema=schema
        )
        assert result.dropped_vector_indexes == ["idx_kbp_emb_x"]
        assert result.text_search_converted

        ensure_vector_extension(fresh_db_url, vector_extension="pgvector", schema=schema)  # no error
        ensure_text_search_extension(fresh_db_url, text_search_extension="native", schema=schema)  # no error
        with engine.connect() as conn:
            matches = conn.execute(
                text(
                    f"SELECT COUNT(*) FROM \"{schema}\".kb_passages WHERE search_vector @@ to_tsquery('simple', 'hello')"
                )
            ).scalar()
        assert matches == 2  # every stored passage is searchable again
        # A second run finds nothing left to do.
        again = convert_knowledge_backends(
            fresh_db_url, vector_extension="pgvector", text_search_extension="native", schema=schema
        )
        assert again.dropped_vector_indexes == [] and not again.text_search_converted
    finally:
        _reset(engine, schema)
        engine.dispose()


@pytest.mark.xdist_group("vecidx_pg0")
def test_convert_knowledge_backends_drops_pre_131_hnsw_for_pgvectorscale(fresh_db_url):
    """#7264: before 1.3.1 knowledge banks always built HNSW, so a pgvectorscale deployment refused to boot."""
    schema = "kbvec_pre131"
    engine = create_engine(fresh_db_url)
    try:
        _reset(engine, schema)
        run_migrations(fresh_db_url, schema=schema)
        _kb_on_ivfflat(engine, schema, rows=2)
        with engine.connect() as conn:
            conn.execute(text(f'DROP INDEX "{schema}".idx_kbp_emb_x'))
            conn.execute(
                text(
                    f'CREATE INDEX idx_kbp_emb_0123 ON "{schema}".kb_passages USING hnsw (embedding vector_cosine_ops)'
                )
            )
            conn.commit()
            assert [t.table_name for t in _kb_vector_tables_on_other_index(conn, schema, "diskann")] == ["kb_passages"]

        convert_knowledge_backends(
            fresh_db_url, vector_extension="pgvectorscale", text_search_extension="native", schema=schema
        )

        with engine.connect() as conn:
            assert _kb_vector_tables_on_other_index(conn, schema, "diskann") == []
    finally:
        _reset(engine, schema)
        engine.dispose()
