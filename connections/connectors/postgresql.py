"""
PostgreSQL connector — backed by psycopg2.

pip install psycopg2-binary
"""
import time
from typing import Any, Dict, List, Optional

from .base import BaseConnector, ConnectionConfig, QueryResult
from .registry import ConnectorRegistry
from ..exceptions import (
    ConnectionError as DBConnectionError,
    AuthenticationError,
    QueryError,
)


@ConnectorRegistry.register('postgresql')
class PostgreSQLConnector(BaseConnector):
    """
    Connector for PostgreSQL (and compatible forks such as CockroachDB,
    Aurora PostgreSQL, etc.).

    Extra options
    -------------
    sslmode        : str  — disable | allow | prefer | require | verify-ca | verify-full
    connect_timeout: int  — seconds before connection attempt times out
    application_name: str — label shown in pg_stat_activity
    """

    DRIVER = 'psycopg2'

    def connect(self) -> None:
        try:
            import psycopg2
            import psycopg2.extras
        except ImportError:
            raise DBConnectionError(
                "psycopg2 is not installed. Run: pip install psycopg2-binary"
            )

        opts = self.config.extra_options or {}
        dsn_kwargs = dict(
            host=self.config.host,
            port=self.config.port,
            dbname=self.config.database_name,
            user=self.config.username,
            password=self.config.password,
            connect_timeout=opts.get('connect_timeout', 10),
            application_name=opts.get('application_name', 'db-connector'),
        )
        if 'sslmode' in opts:
            dsn_kwargs['sslmode'] = opts['sslmode']

        try:
            self._connection = psycopg2.connect(**dsn_kwargs)
            self._connection.autocommit = True
        except psycopg2.OperationalError as exc:
            msg = str(exc).lower()
            if 'password' in msg or 'authentication' in msg:
                raise AuthenticationError(str(exc), original=exc)
            raise DBConnectionError(str(exc), original=exc)

    def disconnect(self) -> None:
        if self._connection:
            try:
                self._connection.close()
            finally:
                self._connection = None

    def test_connection(self) -> Dict[str, Any]:
        import psycopg2
        start = time.monotonic()
        try:
            with self._connection.cursor() as cur:
                cur.execute("SELECT version()")
                version_row = cur.fetchone()
                cur.execute("SELECT current_database(), current_user, pg_postmaster_start_time()")
                info_row = cur.fetchone()
        except psycopg2.Error as exc:
            raise QueryError(str(exc), original=exc)

        latency = (time.monotonic() - start) * 1000
        return {
            'success': True,
            'latency_ms': round(latency, 2),
            'server_version': version_row[0] if version_row else 'unknown',
            'current_database': info_row[0],
            'current_user': info_row[1],
        }

    def execute_query(
        self,
        query: str,
        parameters: Optional[List[Any]] = None,
    ) -> QueryResult:
        import psycopg2
        start = time.monotonic()
        try:
            with self._connection.cursor() as cur:
                cur.execute(query, parameters or [])
                columns = [desc[0] for desc in (cur.description or [])]
                rows = cur.fetchall() if cur.description else []
                row_count = cur.rowcount
        except psycopg2.Error as exc:
            raise QueryError(str(exc), original=exc)

        duration = (time.monotonic() - start) * 1000
        return QueryResult(
            columns=columns,
            rows=[list(r) for r in rows],
            row_count=max(row_count, len(rows)),
            duration_ms=round(duration, 2),
        )

    def get_databases(self) -> List[str]:
        result = self.execute_query(
            "SELECT datname FROM pg_database WHERE datistemplate = false ORDER BY datname"
        )
        return [row[0] for row in result.rows]

    def get_tables(self, database: Optional[str] = None) -> List[str]:
        result = self.execute_query(
            """
            SELECT table_schema || '.' || table_name
            FROM information_schema.tables
            WHERE table_type = 'BASE TABLE'
              AND table_schema NOT IN ('pg_catalog', 'information_schema')
            ORDER BY table_schema, table_name
            """
        )
        return [row[0] for row in result.rows]

    def get_schema(self, table: str, database: Optional[str] = None) -> Dict[str, Any]:
        schema, _, tbl = table.rpartition('.')
        result = self.execute_query(
            """
            SELECT column_name, data_type, is_nullable, column_default
            FROM information_schema.columns
            WHERE table_name = %s
              AND (%s = '' OR table_schema = %s)
            ORDER BY ordinal_position
            """,
            [tbl, schema, schema],
        )
        return {
            'table': table,
            'columns': [
                {
                    'name': row[0],
                    'type': row[1],
                    'nullable': row[2] == 'YES',
                    'default': row[3],
                }
                for row in result.rows
            ],
        }
