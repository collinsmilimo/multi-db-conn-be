# Multi-DB Connector — Django REST Framework

A production-ready Django REST Framework application for managing connections to multiple heterogeneous databases through a unified API.

---

## Supported Databases

| DB Type | Driver | Install |
|---|---|---|
| PostgreSQL | psycopg2 | `pip install psycopg2-binary` |
| MySQL / MariaDB | mysql-connector-python | `pip install mysql-connector-python` |
| MongoDB | pymongo | `pip install pymongo` |
| ClickHouse | clickhouse-connect | `pip install clickhouse-connect` |

---

## Quick Start

```bash
# 1. Install deps (install only what you need)
pip install django djangorestframework
pip install psycopg2-binary          # PostgreSQL
pip install mysql-connector-python   # MySQL
pip install pymongo                  # MongoDB
pip install clickhouse-connect       # ClickHouse

# 2. Run migrations
python manage.py migrate

# 3. Create a superuser (for /admin/)
python manage.py createsuperuser

# 4. Start the dev server
python manage.py runserver
```

---

## Architecture

```
db_connector/
├── db_connector/          # Django project
│   ├── settings.py
│   └── urls.py
└── connections/           # App
    ├── models.py          # DatabaseConnection, ConnectionQueryLog
    ├── serializers.py
    ├── views.py           # ViewSet + utility views
    ├── urls.py
    ├── exceptions.py      # ConnectorError hierarchy + DRF handler
    └── connectors/
        ├── base.py        # BaseConnector (abstract)
        ├── registry.py    # ConnectorRegistry (decorator-based)
        ├── factory.py     # ConnectorFactory (model → connector)
        ├── postgresql.py  # PostgreSQLConnector
        ├── mysql.py       # MySQLConnector
        ├── mongodb.py     # MongoDBConnector
        └── clickhouse.py  # ClickHouseConnector
```

### Connector Abstraction Layer

Every connector implements `BaseConnector`:

| Method | Description |
|---|---|
| `connect()` | Open the physical connection |
| `disconnect()` | Close/release cleanly |
| `test_connection()` | Lightweight ping, returns latency + version |
| `execute_query(query, params)` | Run a query, return `QueryResult` |
| `get_databases()` | List databases on the server |
| `get_tables(database)` | List tables / collections |
| `get_schema(table, database)` | Column / field definitions |

All connectors support the context manager protocol:
```python
with ConnectorFactory.build(db_conn) as connector:
    result = connector.execute_query("SELECT 1")
```

---

## API Reference

### Base URL: `/api/`

#### Connection Management

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/connections/` | List all connections |
| `POST` | `/api/connections/` | Create a connection |
| `GET` | `/api/connections/{id}/` | Retrieve a connection |
| `PUT` | `/api/connections/{id}/` | Full update |
| `PATCH` | `/api/connections/{id}/` | Partial update |
| `DELETE` | `/api/connections/{id}/` | Delete |

#### Connection Actions

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/api/connections/{id}/test/` | Ping the DB, update status |
| `POST` | `/api/connections/{id}/query/` | Execute a query |
| `GET` | `/api/connections/{id}/databases/` | List databases on server |
| `GET` | `/api/connections/{id}/tables/?database=X` | List tables |
| `GET` | `/api/connections/{id}/schema/?table=X` | Table schema |
| `GET` | `/api/connections/{id}/logs/` | Query audit log |

#### Utility

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/supported-types/` | All registered connector types |
| `GET` | `/api/logs/` | Global query audit log |

---

## Example Requests

### Create a PostgreSQL connection

```json
POST /api/connections/
{
  "name": "prod-postgres",
  "db_type": "postgresql",
  "host": "db.example.com",
  "port": 5432,
  "database_name": "myapp",
  "username": "admin",
  "password": "secret",
  "extra_options": {
    "sslmode": "require",
    "connect_timeout": 10
  }
}
```

### Create a MongoDB connection

```json
POST /api/connections/
{
  "name": "analytics-mongo",
  "db_type": "mongodb",
  "host": "mongo.example.com",
  "port": 27017,
  "database_name": "analytics",
  "username": "reader",
  "password": "secret",
  "extra_options": { "auth_source": "admin" }
}
```

### Test a connection

```
POST /api/connections/1/test/
→ { "success": true, "latency_ms": 2.3, "server_version": "PostgreSQL 15.2", ... }
```

### Execute a SQL query

```json
POST /api/connections/1/query/
{
  "query": "SELECT id, email FROM users WHERE active = %s LIMIT 10",
  "parameters": [true],
  "log": true
}
```

### Execute a MongoDB query

```json
POST /api/connections/2/query/
{
  "query": "{\"collection\": \"events\", \"operation\": \"find\", \"filter\": {\"type\": \"click\"}, \"limit\": 50}",
  "parameters": [],
  "log": true
}
```

MongoDB `execute_query` spec keys:
- `collection` — target collection (required)
- `operation` — `find` | `aggregate` | `insert` | `update` | `delete` | `count`
- `filter`, `projection`, `limit`, `sort`
- `pipeline` — for aggregate
- `document` / `documents` — for insert
- `update` — update document

---

## Adding a New Database Type

1. Create `connections/connectors/mydb.py`
2. Sub-class `BaseConnector` and implement all abstract methods
3. Decorate the class with `@ConnectorRegistry.register('mydb')`
4. Import the module in `connections/connectors/factory.py`
5. Add `'mydb'` to the `DatabaseType` choices in `models.py`

```python
# connections/connectors/mydb.py
from .base import BaseConnector, QueryResult
from .registry import ConnectorRegistry

@ConnectorRegistry.register('mydb')
class MyDBConnector(BaseConnector):
    def connect(self): ...
    def disconnect(self): ...
    def test_connection(self): ...
    def execute_query(self, query, parameters=None): ...
    def get_databases(self): ...
    def get_tables(self, database=None): ...
    def get_schema(self, table, database=None): ...
```

That's it — the factory, registry, and all API endpoints will pick it up automatically.

---

## Models

### `DatabaseConnection`

| Field | Type | Notes |
|---|---|---|
| `name` | CharField | Unique human label |
| `db_type` | CharField | postgresql / mysql / mongodb / clickhouse |
| `host` | CharField | |
| `port` | PositiveIntegerField | 1–65535 |
| `database_name` | CharField | |
| `username` | CharField | |
| `password` | CharField | Write-only in API; use vault in prod |
| `extra_options` | JSONField | Driver-specific key/value |
| `status` | CharField | active / inactive / error / testing |
| `last_tested_at` | DateTimeField | |
| `last_error` | TextField | Last error message |
| `is_active` | BooleanField | Soft-disable a connection |

### `ConnectionQueryLog`

Audit trail for every executed query: connection, query text, parameters, duration, row count, success/error.

---

## Security Notes

- Passwords are stored in plaintext in the dev SQLite DB. In production use **django-encrypted-model-fields** or store credentials in a secrets manager (AWS Secrets Manager, HashiCorp Vault, etc.) and reference them by key.
- Add authentication/permissions to the ViewSet (`permission_classes`) before exposing this API externally.
- The query endpoint executes **raw SQL** — restrict who can call it in production.