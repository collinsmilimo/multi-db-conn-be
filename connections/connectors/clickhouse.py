"""
ClickHouse connector — backed by clickhouse-connect (official Python client).

pip install clickhouse-connect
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


@ConnectorRegistry.register('clickhouse')
class ClickHouseConnector(BaseConnector):
    """
    Connector for ClickHouse 22.x+ using the HTTP interface via
    clickhouse-connect.

    Extra options
    -------------
    secure          : bool — use HTTPS (default False)
    verify          : bool — verify TLS certificates (default True)
    compress        : bool — enable LZ4 compression (default True)
    connect_timeout : int  — seconds (default 10)
    send_receive_timeout: int — seconds for query execution (default 300)
    """

    def connect(self) -> None:
        try:
            import clickhouse_connect
        except ImportError:
            raise DBConnectionError(
                "clickhouse-connect is not installed. "
                "Run: pip install clickhouse-connect"
            )

        opts = self.config.extra_options or {}
        try:
            self._connection = clickhouse_connect.get_client(
                host=self.config.host,
                port=self.config.port,
                database=self.config.database_name,
                username=self.config.username or 'default',
                password=self.config.password,
                secure=opts.get('secure', False),
                verify=opts.get('verify', True),
                compress=opts.get('compress', True),
                connect_timeout=opts.get('connect_timeout', 10),
                send_receive_timeout=opts.get('send_receive_timeout', 300),
            )
        except Exception as exc:
            msg = str(exc).lower()
            if 'authentication' in msg or 'password' in msg or 'wrong' in msg:
                raise AuthenticationError(str(exc), original=exc)
            raise DBConnectionError(str(exc), original=exc)

    def disconnect(self) -> None:
        if self._connection:
            try:
                self._connection.close()
            finally:
                self._connection = None

    def test_connection(self) -> Dict[str, Any]:
        start = time.monotonic()
        try:
            result = self._connection.query(
                "SELECT version(), currentDatabase(), currentUser()"
            )
            row = result.first_row
        except Exception as exc:
            raise QueryError(str(exc), original=exc)

        latency = (time.monotonic() - start) * 1000
        return {
            'success': True,
            'latency_ms': round(latency, 2),
            'server_version': row[0] if row else 'unknown',
            'current_database': row[1] if row else None,
            'current_user': row[2] if row else None,
        }

    def execute_query(
        self,
        query: str,
        parameters: Optional[List[Any]] = None,
    ) -> QueryResult:
        start = time.monotonic()
        try:
            if parameters:
                # clickhouse-connect uses {name:type} placeholders; for
                # positional compat we inject a simple list as named params.
                params = {f'p{i}': v for i, v in enumerate(parameters)}
                result = self._connection.query(query, parameters=params)
            else:
                result = self._connection.query(query)

            columns = result.column_names
            rows = [list(r) for r in result.result_rows]
            row_count = len(rows)
        except Exception as exc:
            raise QueryError(str(exc), original=exc)

        duration = (time.monotonic() - start) * 1000
        return QueryResult(
            columns=list(columns),
            rows=rows,
            row_count=row_count,
            duration_ms=round(duration, 2),
            raw_metadata={
                'query_id': getattr(result, 'query_id', None),
                'summary': getattr(result, 'summary', {}),
            },
        )

    def get_databases(self) -> List[str]:
        result = self.execute_query("SHOW DATABASES")
        return [row[0] for row in result.rows]

    def get_tables(self, database: Optional[str] = None) -> List[str]:
        db = database or self.config.database_name
        result = self.execute_query(f"SHOW TABLES FROM `{db}`")
        return [row[0] for row in result.rows]

    def get_schema(self, table: str, database: Optional[str] = None) -> Dict[str, Any]:
        db = database or self.config.database_name
        result = self.execute_query(
            f"DESCRIBE TABLE `{db}`.`{table}`"
        )
        # DESCRIBE returns: name, type, default_type, default_expression, comment, codec, ttl
        return {
            'table': table,
            'database': db,
            'columns': [
                {
                    'name': row[0],
                    'type': row[1],
                    'default_type': row[2],
                    'default_expression': row[3],
                    'comment': row[4] if len(row) > 4 else '',
                }
                for row in result.rows
            ],
        }
