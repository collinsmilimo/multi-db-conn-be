"""
MySQL / MariaDB connector — backed by mysql-connector-python.

pip install mysql-connector-python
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


@ConnectorRegistry.register('mysql')
class MySQLConnector(BaseConnector):
    """
    Connector for MySQL 5.7+, MySQL 8.x, and MariaDB 10.x+.

    Extra options
    -------------
    ssl_ca          : str  — path to CA certificate
    ssl_cert        : str  — path to client certificate
    ssl_key         : str  — path to client key
    connect_timeout : int  — seconds (default 10)
    charset         : str  — default 'utf8mb4'
    use_pure        : bool — force pure-Python driver
    """

    def connect(self) -> None:
        try:
            import mysql.connector
        except ImportError:
            raise DBConnectionError(
                "mysql-connector-python is not installed. "
                "Run: pip install mysql-connector-python"
            )

        opts = self.config.extra_options or {}
        kwargs = dict(
            host=self.config.host,
            port=self.config.port,
            database=self.config.database_name,
            user=self.config.username,
            password=self.config.password,
            connect_timeout=opts.get('connect_timeout', 10),
            charset=opts.get('charset', 'utf8mb4'),
            use_pure=opts.get('use_pure', True),
            autocommit=True,
        )
        for ssl_key in ('ssl_ca', 'ssl_cert', 'ssl_key'):
            if ssl_key in opts:
                kwargs[ssl_key] = opts[ssl_key]

        try:
            self._connection = mysql.connector.connect(**kwargs)
        except mysql.connector.errors.ProgrammingError as exc:
            raise AuthenticationError(str(exc), original=exc)
        except mysql.connector.Error as exc:
            raise DBConnectionError(str(exc), original=exc)

    def disconnect(self) -> None:
        if self._connection:
            try:
                self._connection.close()
            finally:
                self._connection = None

    def test_connection(self) -> Dict[str, Any]:
        import mysql.connector
        start = time.monotonic()
        try:
            cur = self._connection.cursor()
            cur.execute("SELECT VERSION(), DATABASE(), USER()")
            row = cur.fetchone()
            cur.close()
        except mysql.connector.Error as exc:
            raise QueryError(str(exc), original=exc)

        latency = (time.monotonic() - start) * 1000
        return {
            'success': True,
            'latency_ms': round(latency, 2),
            'server_version': row[0] if row else 'unknown',
            'current_database': row[1],
            'current_user': row[2],
        }

    def execute_query(
        self,
        query: str,
        parameters: Optional[List[Any]] = None,
    ) -> QueryResult:
        import mysql.connector
        start = time.monotonic()
        try:
            cur = self._connection.cursor()
            cur.execute(query, parameters or [])
            columns = [desc[0] for desc in (cur.description or [])]
            rows = cur.fetchall() if cur.description else []
            row_count = cur.rowcount
            cur.close()
        except mysql.connector.Error as exc:
            raise QueryError(str(exc), original=exc)

        duration = (time.monotonic() - start) * 1000
        return QueryResult(
            columns=columns,
            rows=[list(r) for r in rows],
            row_count=max(row_count, len(rows)),
            duration_ms=round(duration, 2),
        )

    def get_databases(self) -> List[str]:
        result = self.execute_query("SHOW DATABASES")
        return [row[0] for row in result.rows]

    def get_tables(self, database: Optional[str] = None) -> List[str]:
        db = database or self.config.database_name
        result = self.execute_query(f"SHOW FULL TABLES IN `{db}` WHERE Table_type = 'BASE TABLE'")
        return [row[0] for row in result.rows]

    def get_schema(self, table: str, database: Optional[str] = None) -> Dict[str, Any]:
        db = database or self.config.database_name
        result = self.execute_query(
            """
            SELECT COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE, COLUMN_DEFAULT, COLUMN_KEY, EXTRA
            FROM information_schema.COLUMNS
            WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s
            ORDER BY ORDINAL_POSITION
            """,
            [db, table],
        )
        return {
            'table': table,
            'database': db,
            'columns': [
                {
                    'name': row[0],
                    'type': row[1],
                    'nullable': row[2] == 'YES',
                    'default': row[3],
                    'key': row[4],
                    'extra': row[5],
                }
                for row in result.rows
            ],
        }
