"""
MongoDB connector — backed by pymongo.

pip install pymongo
"""
import time
from typing import Any, Dict, List, Optional

from .base import BaseConnector, ConnectionConfig, QueryResult
from .registry import ConnectorRegistry
from ..exceptions import (
    ConnectionError as DBConnectionError,
    AuthenticationError,
    QueryError,
    UnsupportedOperationError,
)


@ConnectorRegistry.register('mongodb')
class MongoDBConnector(BaseConnector):
    """
    Connector for MongoDB 4.x / 5.x / 6.x and Atlas.

    Because MongoDB is document-oriented, execute_query() accepts a JSON
    string describing the operation:

        {
          "collection": "users",
          "operation": "find",        # find | insert | update | delete | aggregate
          "filter": { "active": true },
          "projection": { "name": 1, "email": 1 },
          "limit": 100
        }

    Extra options
    -------------
    auth_source        : str  — database used for authentication (default 'admin')
    auth_mechanism     : str  — SCRAM-SHA-256 | MONGODB-X509 | etc.
    tls                : bool — enable TLS
    tls_ca_file        : str  — path to CA bundle
    server_selection_timeout_ms: int
    """

    def connect(self) -> None:
        try:
            from pymongo import MongoClient
            from pymongo.errors import ConnectionFailure, OperationFailure
        except ImportError:
            raise DBConnectionError(
                "pymongo is not installed. Run: pip install pymongo"
            )

        opts = self.config.extra_options or {}

        if self.config.username and self.config.password:
            from urllib.parse import quote_plus
            user = quote_plus(self.config.username)
            pwd = quote_plus(self.config.password)
            auth_source = opts.get('auth_source', 'admin')
            uri = (
                f"mongodb://{user}:{pwd}@{self.config.host}:{self.config.port}"
                f"/{self.config.database_name}?authSource={auth_source}"
            )
        else:
            uri = f"mongodb://{self.config.host}:{self.config.port}/{self.config.database_name}"

        client_kwargs = {
            'serverSelectionTimeoutMS': opts.get('server_selection_timeout_ms', 5000),
        }
        if opts.get('tls'):
            client_kwargs['tls'] = True
        if opts.get('tls_ca_file'):
            client_kwargs['tlsCAFile'] = opts['tls_ca_file']
        if opts.get('auth_mechanism'):
            client_kwargs['authMechanism'] = opts['auth_mechanism']

        try:
            from pymongo import MongoClient
            from pymongo.errors import ConnectionFailure, OperationFailure
            client = MongoClient(uri, **client_kwargs)
            # Force a real connection attempt
            client.admin.command('ping')
            self._connection = client
        except OperationFailure as exc:
            raise AuthenticationError(str(exc), original=exc)
        except ConnectionFailure as exc:
            raise DBConnectionError(str(exc), original=exc)

    def disconnect(self) -> None:
        if self._connection:
            try:
                self._connection.close()
            finally:
                self._connection = None

    def test_connection(self) -> Dict[str, Any]:
        from pymongo.errors import PyMongoError
        start = time.monotonic()
        try:
            info = self._connection.server_info()
        except PyMongoError as exc:
            raise QueryError(str(exc), original=exc)

        latency = (time.monotonic() - start) * 1000
        return {
            'success': True,
            'latency_ms': round(latency, 2),
            'server_version': info.get('version', 'unknown'),
            'ok': info.get('ok'),
        }

    def execute_query(
        self,
        query: str,
        parameters: Optional[List[Any]] = None,
    ) -> QueryResult:
        """
        *query* must be a JSON string with keys:
          collection (required), operation (required), filter, projection,
          limit, sort, pipeline (for aggregate), document/documents (for insert),
          update (for update), options.
        """
        import json
        from pymongo.errors import PyMongoError

        try:
            spec = json.loads(query)
        except json.JSONDecodeError as exc:
            raise QueryError(
                "MongoDB query must be a valid JSON string. "
                f"Parse error: {exc}"
            )

        collection_name = spec.get('collection')
        operation = spec.get('operation', 'find').lower()
        if not collection_name:
            raise QueryError("'collection' key is required in query spec.")

        db = self._connection[self.config.database_name]
        collection = db[collection_name]

        start = time.monotonic()
        try:
            rows, columns = self._dispatch(collection, operation, spec)
        except PyMongoError as exc:
            raise QueryError(str(exc), original=exc)

        duration = (time.monotonic() - start) * 1000
        return QueryResult(
            columns=columns,
            rows=rows,
            row_count=len(rows),
            duration_ms=round(duration, 2),
            raw_metadata={'operation': operation, 'collection': collection_name},
        )

    def _dispatch(self, collection, operation: str, spec: Dict) -> tuple:
        if operation == 'find':
            cursor = collection.find(
                spec.get('filter', {}),
                spec.get('projection'),
            ).limit(spec.get('limit', 100))
            if spec.get('sort'):
                cursor = cursor.sort(list(spec['sort'].items()))
            docs = list(cursor)
            rows, cols = self._docs_to_rows(docs)
            return rows, cols

        elif operation == 'aggregate':
            docs = list(collection.aggregate(spec.get('pipeline', [])))
            return self._docs_to_rows(docs)

        elif operation == 'insert':
            docs = spec.get('documents') or ([spec['document']] if 'document' in spec else [])
            result = collection.insert_many(docs)
            return [[str(id_)] for id_ in result.inserted_ids], ['inserted_id']

        elif operation == 'update':
            result = collection.update_many(
                spec.get('filter', {}),
                spec.get('update', {}),
            )
            return [[result.matched_count, result.modified_count]], ['matched', 'modified']

        elif operation == 'delete':
            result = collection.delete_many(spec.get('filter', {}))
            return [[result.deleted_count]], ['deleted_count']

        elif operation == 'count':
            count = collection.count_documents(spec.get('filter', {}))
            return [[count]], ['count']

        else:
            raise UnsupportedOperationError(f"Unknown MongoDB operation: '{operation}'")

    @staticmethod
    def _docs_to_rows(docs: List[Dict]) -> tuple:
        """Flatten documents into (rows, columns) suitable for QueryResult."""
        if not docs:
            return [], []
        # Collect all unique keys preserving insertion order
        all_keys: List[str] = []
        seen = set()
        for doc in docs:
            for k in doc.keys():
                if k not in seen:
                    all_keys.append(str(k))
                    seen.add(k)
        rows = [[str(doc.get(k, '')) for k in all_keys] for doc in docs]
        return rows, all_keys

    def get_databases(self) -> List[str]:
        return self._connection.list_database_names()

    def get_tables(self, database: Optional[str] = None) -> List[str]:
        db_name = database or self.config.database_name
        return self._connection[db_name].list_collection_names()

    def get_schema(self, table: str, database: Optional[str] = None) -> Dict[str, Any]:
        """
        MongoDB is schema-less; we sample up to 100 documents and infer
        the field set and their observed Python types.
        """
        db_name = database or self.config.database_name
        collection = self._connection[db_name][table]
        sample = list(collection.find({}, limit=100))
        field_types: Dict[str, set] = {}
        for doc in sample:
            for k, v in doc.items():
                field_types.setdefault(k, set()).add(type(v).__name__)

        return {
            'collection': table,
            'database': db_name,
            'schema_type': 'inferred',
            'sample_size': len(sample),
            'fields': [
                {'name': k, 'observed_types': sorted(types)}
                for k, types in field_types.items()
            ],
        }
