from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class ConnectionConfig:
    """
    Normalised configuration passed into every connector.
    Extra driver options are forwarded via `extra_options`.
    """
    host: str
    port: int
    database_name: str
    username: str = ''
    password: str = ''
    extra_options: Dict[str, Any] = field(default_factory=dict)


@dataclass
class QueryResult:
    """Uniform result envelope returned by every connector."""
    columns: List[str]
    rows: List[List[Any]]
    row_count: int
    duration_ms: float
    raw_metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            'columns': self.columns,
            'rows': self.rows,
            'row_count': self.row_count,
            'duration_ms': self.duration_ms,
            'metadata': self.raw_metadata,
        }


class BaseConnector(ABC):
    """
    Abstract connector.  Sub-class this to add support for a new database.

    Lifecycle
    ---------
    1. Instantiate with a ConnectionConfig.
    2. Call connect() — raises ConnectorError on failure.
    3. Use test_connection() / execute_query() as needed.
    4. Always call disconnect() when done (or use as a context manager).

    Extending
    ---------
    To add a new database type:
      1. Create `connections/connectors/<dbtype>.py`
      2. Sub-class BaseConnector and implement all @abstractmethods.
      3. Register via @ConnectorRegistry.register('<db_type_string>').
    """

    def __init__(self, config: ConnectionConfig):
        self.config = config
        self._connection = None

    # ------------------------------------------------------------------
    # Abstract interface — must be implemented by every subclass
    # ------------------------------------------------------------------

    @abstractmethod
    def connect(self) -> None:
        """Open the physical connection.  Raise ConnectorError on failure."""

    @abstractmethod
    def disconnect(self) -> None:
        """Close/release the connection cleanly."""

    @abstractmethod
    def test_connection(self) -> Dict[str, Any]:
        """
        Run a lightweight ping / health-check.

        Returns a dict with at minimum:
          { "success": bool, "latency_ms": float, "server_version": str }
        """

    @abstractmethod
    def execute_query(
        self,
        query: str,
        parameters: Optional[List[Any]] = None,
    ) -> QueryResult:
        """
        Execute *query* (with optional positional *parameters*) and return
        a normalised QueryResult.  Raise ConnectorError on failure.
        """

    @abstractmethod
    def get_databases(self) -> List[str]:
        """Return a list of database / schema names available on the server."""

    @abstractmethod
    def get_tables(self, database: Optional[str] = None) -> List[str]:
        """Return table / collection names for the given (or current) database."""

    @abstractmethod
    def get_schema(self, table: str, database: Optional[str] = None) -> Dict[str, Any]:
        """Return column / field definitions for *table*."""

    # ------------------------------------------------------------------
    # Concrete helpers available to all subclasses
    # ------------------------------------------------------------------

    @property
    def is_connected(self) -> bool:
        return self._connection is not None

    def __enter__(self):
        self.connect()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.disconnect()
        return False          # do not suppress exceptions

    def __repr__(self) -> str:
        status = 'connected' if self.is_connected else 'disconnected'
        return (
            f"<{self.__class__.__name__} "
            f"host={self.config.host}:{self.config.port} [{status}]>"
        )
