"""Read-only original-column and row comparisons for a reviewed catalog rollout."""

import hashlib
from contextlib import contextmanager

from psycopg import sql
from psycopg.pq import TransactionStatus

# Tables that reviewed migrations add to the retained revisions. Any other new table is refused.
NEW_TABLES = frozenset(
    {
        "state_reservation_journals",
        "operator_launch_journals",
        "terraform_executions",
        "app_builds",
        "automatic_releases",
        "app_databases",
        "archived_services",
        "proposals",
        "agent_access",
        "watch",
    }
)


class CatalogChanged(RuntimeError):
    """The original catalog contents or column definitions no longer match."""


@contextmanager
def consistent_catalog(connection):
    if connection.info.transaction_status != TransactionStatus.IDLE:
        raise CatalogChanged("snapshot_requires_idle_connection")
    with connection.transaction():
        connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        connection.execute("SET LOCAL row_security = off")
        connection.execute("SET LOCAL search_path = pg_catalog")
        connection.execute("SET LOCAL timezone = 'UTC'")
        connection.execute("SET LOCAL datestyle = 'ISO, YMD'")
        connection.execute("SET LOCAL intervalstyle = 'postgres'")
        connection.execute("SET LOCAL extra_float_digits = 3")
        connection.execute("SET LOCAL bytea_output = 'hex'")
        yield connection


def snapshot_catalog(connection, *, original=None, allowed_new_tables=frozenset()):
    """Hash ordered row multisets; compare old columns, allowing named new tables only.

    Caller holds consistent_catalog open through any exported-snapshot dump. Hashes
    contain original-column values only during comparison. Fresh snapshots record
    all columns. This is not a constraint, function, grant or full-backup verifier.
    """
    if connection.execute("SHOW transaction_read_only").fetchone()[0] != "on" or (
        connection.execute("SHOW transaction_isolation").fetchone()[0] != "repeatable read"
    ):
        raise CatalogChanged("read_only_repeatable_snapshot_required")
    revision = connection.execute("SELECT version_num FROM catalog.alembic_version").fetchall()
    if len(revision) != 1:
        raise CatalogChanged("one_catalog_revision_required")
    names = [
        row[0]
        for row in connection.execute(
            "SELECT c.relname FROM pg_catalog.pg_class c "
            "JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace "
            "WHERE n.nspname='catalog' AND c.relkind IN ('r','p','f') "
            "AND c.relname<>'alembic_version' ORDER BY c.relname COLLATE \"C\""
        )
    ]
    if original is not None:
        old_names = set(original["tables"])
        if old_names - set(names) or set(names) - old_names - set(allowed_new_tables):
            raise CatalogChanged("catalog_table_set_changed")
    tables = {}
    for name in names:
        columns = [
            list(row)
            for row in connection.execute(
                "SELECT a.attname,pg_catalog.format_type(a.atttypid,a.atttypmod),"
                "a.attnotnull,pg_catalog.pg_get_expr(d.adbin,d.adrelid),"
                "a.attidentity,a.attgenerated,co.collname,cn.nspname "
                "FROM pg_catalog.pg_attribute a "
                "JOIN pg_catalog.pg_class c ON c.oid=a.attrelid "
                "JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace "
                "LEFT JOIN pg_catalog.pg_attrdef d ON d.adrelid=c.oid AND d.adnum=a.attnum "
                "LEFT JOIN pg_catalog.pg_collation co ON co.oid=a.attcollation "
                "LEFT JOIN pg_catalog.pg_namespace cn ON cn.oid=co.collnamespace "
                "WHERE n.nspname='catalog' AND c.relname=%s "
                "AND a.attnum>0 AND NOT a.attisdropped ORDER BY a.attnum",
                (name,),
            )
        ]
        old = original["tables"].get(name) if original is not None else None
        selected = old["columns"] if old is not None else columns
        current = {c[0]: c for c in columns}
        if old is not None and any(current.get(c[0]) != c for c in selected):
            raise CatalogChanged("original_column_changed")
        query = sql.SQL(
            "SELECT pg_catalog.to_jsonb(r)::text FROM (SELECT {} FROM catalog.{}) r "
            'ORDER BY pg_catalog.to_jsonb(r)::text COLLATE "C"'
        ).format(sql.SQL(",").join(sql.Identifier(c[0]) for c in selected), sql.Identifier(name))
        digest = hashlib.sha256()
        count = 0
        with connection.cursor(name="catalog_snapshot_rows") as cursor:
            cursor.execute(query)
            for (value,) in cursor:
                encoded = value.encode("utf-8")
                digest.update(len(encoded).to_bytes(8, "big"))
                digest.update(encoded)
                count += 1
        observed = {"columns": selected, "rows": count, "row_sha256": digest.hexdigest()}
        if old is not None and observed != old:
            raise CatalogChanged("original_rows_changed")
        tables[name] = observed
    return {"revision": revision[0][0], "tables": tables}
