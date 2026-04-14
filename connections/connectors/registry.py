from typing import Dict, List, Type, TYPE_CHECKING

if TYPE_CHECKING:
    from .base import BaseConnector


class ConnectorRegistry:
    """
    Central registry that maps database type strings to connector classes.

    Usage
    -----
    # Register (done by each connector module at import time):
    @ConnectorRegistry.register('postgresql')
    class PostgreSQLConnector(BaseConnector):
        ...

    # Resolve at runtime:
    connector_cls = ConnectorRegistry.get('postgresql')
    """

    _registry: Dict[str, Type['BaseConnector']] = {}

    @classmethod
    def register(cls, db_type: str):
        """Class decorator — registers *connector_cls* under *db_type*."""
        def decorator(connector_cls: Type['BaseConnector']):
            cls._registry[db_type.lower()] = connector_cls
            return connector_cls
        return decorator

    @classmethod
    def get(cls, db_type: str) -> Type['BaseConnector']:
        """Return the connector class for *db_type*.  Raise KeyError if unknown."""
        key = db_type.lower()
        if key not in cls._registry:
            available = ', '.join(cls.available_types()) or 'none'
            raise KeyError(
                f"No connector registered for db_type '{db_type}'. "
                f"Available: {available}"
            )
        return cls._registry[key]

    @classmethod
    def available_types(cls) -> List[str]:
        """Return sorted list of registered db_type keys."""
        return sorted(cls._registry.keys())

    @classmethod
    def is_registered(cls, db_type: str) -> bool:
        return db_type.lower() in cls._registry
