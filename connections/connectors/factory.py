"""
ConnectorFactory
================
Translates a DatabaseConnection model instance into a live, ready-to-use
BaseConnector.  All connector modules are imported here so their
@ConnectorRegistry.register decorators execute at startup.
"""
# Import all connectors so they self-register
from . import postgresql   # noqa: F401
from . import mysql        # noqa: F401
from . import mongodb      # noqa: F401
from . import clickhouse   # noqa: F401

from .base import BaseConnector, ConnectionConfig
from .registry import ConnectorRegistry


class ConnectorFactory:
    """
    Single entry-point for obtaining a connector.

    Usage
    -----
    connector = ConnectorFactory.build(db_connection_instance)
    connector.connect()
    result = connector.execute_query("SELECT 1")
    connector.disconnect()

    # Or as context manager:
    with ConnectorFactory.build(db_connection_instance) as connector:
        result = connector.execute_query("SELECT 1")
    """

    @staticmethod
    def build(db_connection) -> BaseConnector:
        """
        Build a (disconnected) connector from a DatabaseConnection model.

        Parameters
        ----------
        db_connection : connections.models.DatabaseConnection

        Returns
        -------
        BaseConnector subclass instance (not yet connected)
        """
        config = ConnectionConfig(
            host=db_connection.host,
            port=db_connection.port,
            database_name=db_connection.database_name,
            username=db_connection.username,
            password=db_connection.password,
            extra_options=db_connection.extra_options or {},
        )
        connector_cls = ConnectorRegistry.get(db_connection.db_type)
        return connector_cls(config)

    @staticmethod
    def available_types():
        return ConnectorRegistry.available_types()
