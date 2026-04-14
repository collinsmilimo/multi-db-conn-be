import time
from django.utils import timezone
from rest_framework import status, viewsets, permissions
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView
from drf_spectacular.utils import (
    extend_schema,
    OpenApiParameter,
    OpenApiTypes,
    extend_schema_view,
)

from .connectors.factory import ConnectorFactory
from .connectors.registry import ConnectorRegistry
from .exceptions import ConnectorError
from .models import DatabaseConnection, ConnectionQueryLog, ConnectionStatus
from .serializers import (
    DatabaseConnectionSerializer,
    DatabaseConnectionListSerializer,
    QueryExecuteSerializer,
    ConnectionQueryLogSerializer,
)


@extend_schema_view(
    list=extend_schema(
        summary="List Connection Configs",
        description="Returns a list of all database connection configurations.",
    ),
    create=extend_schema(
        summary="Create Connection Config",
        description="Creates a new database connection configuration.",
    ),
    retrieve=extend_schema(
        summary="Retrieve Connection Config",
        description="Returns the details of a specific database connection configuration.",
    ),
    update=extend_schema(
        summary="Update Connection Config",
        description="Updates an existing database connection configuration.",
    ),
    partial_update=extend_schema(
        summary="Partial Update Connection Config",
        description="Partially updates an existing database connection configuration.",
    ),
    destroy=extend_schema(
        summary="Delete Connection Config",
        description="Deletes a database connection configuration.",
    ),
)
class DatabaseConnectionViewSet(viewsets.ModelViewSet):
    """
    CRUD for database connection configurations.
    """

    queryset = DatabaseConnection.objects.all()

    def get_serializer_class(self):
        if self.action == "list":
            return DatabaseConnectionListSerializer
        return DatabaseConnectionSerializer

    # ------------------------------------------------------------------
    # Helper: build connector, run callable, handle errors
    # ------------------------------------------------------------------

    def _with_connector(self, pk, fn):
        conn = self.get_object()
        connector = ConnectorFactory.build(conn)
        try:
            connector.connect()
            return fn(connector, conn)
        except ConnectorError as exc:
            conn.status = ConnectionStatus.ERROR
            conn.last_error = str(exc)
            conn.save(update_fields=["status", "last_error", "updated_at"])
            return Response(
                {"error": type(exc).__name__, "detail": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        finally:
            connector.disconnect()

    # ------------------------------------------------------------------
    # Custom actions
    # ------------------------------------------------------------------

    @extend_schema(
        summary="Test Connection",
        description="Pings the target database and updates the 'status' and 'last_tested_at' fields.",
        responses={200: OpenApiTypes.OBJECT},
    )
    @action(detail=True, methods=["post"], url_path="test")
    def test_connection(self, request, pk=None):
        """Ping the database and update status."""

        def _test(connector, conn):
            result = connector.test_connection()
            conn.status = ConnectionStatus.ACTIVE
            conn.last_tested_at = timezone.now()
            conn.last_error = ""
            conn.save(
                update_fields=["status", "last_tested_at", "last_error", "updated_at"]
            )
            return Response(
                {"connection_id": conn.id, "connection_name": conn.name, **result}
            )

        return self._with_connector(pk, _test)

    @extend_schema(
        summary="Execute Query",
        request=QueryExecuteSerializer,
        responses={200: OpenApiTypes.OBJECT},
    )
    @action(detail=True, methods=["post"], url_path="query")
    def execute_query(self, request, pk=None):
        """Execute a query on the target database."""
        ser = QueryExecuteSerializer(data=request.data)
        ser.is_valid(raise_exception=True)

        query = ser.validated_data["query"]
        parameters = ser.validated_data["parameters"]
        should_log = ser.validated_data["log"]

        def _query(connector, conn):
            log_entry = None
            try:
                result = connector.execute_query(query, parameters)

                if should_log:
                    log_entry = ConnectionQueryLog.objects.create(
                        connection=conn,
                        query=query,
                        parameters=parameters,
                        duration_ms=result.duration_ms,
                        row_count=result.row_count,
                        success=True,
                    )

                payload = {
                    "connection_id": conn.id,
                    "log_id": log_entry.id if log_entry else None,
                    **result.to_dict(),
                }
                return Response(payload)

            except ConnectorError as exc:
                if should_log:
                    ConnectionQueryLog.objects.create(
                        connection=conn,
                        query=query,
                        parameters=parameters,
                        success=False,
                        error_message=str(exc),
                    )
                raise

        return self._with_connector(pk, _query)

    @extend_schema(
        summary="List Databases",
        description="Lists all databases or schemas available on the target database server.",
        responses={200: OpenApiTypes.OBJECT},
    )
    @action(detail=True, methods=["get"], url_path="databases")
    def list_databases(self, request, pk=None):
        """List databases/schemas available on the server."""

        def _dbs(connector, conn):
            databases = connector.get_databases()
            return Response({"connection_id": conn.id, "databases": databases})

        return self._with_connector(pk, _dbs)

    @extend_schema(
        summary="List Tables",
        description="Lists all tables or collections within the database.",
        parameters=[
            OpenApiParameter(
                name="database",
                type=str,
                location=OpenApiParameter.QUERY,
                description="Optional database name override.",
                required=False,
            )
        ],
        responses={200: OpenApiTypes.OBJECT},
    )
    @action(detail=True, methods=["get"], url_path="tables")
    def list_tables(self, request, pk=None):
        """List tables/collections in the configured database."""
        database = request.query_params.get("database")

        def _tables(connector, conn):
            tables = connector.get_tables(database=database)
            return Response(
                {
                    "connection_id": conn.id,
                    "database": database or conn.database_name,
                    "tables": tables,
                }
            )

        return self._with_connector(pk, _tables)

    @extend_schema(
        summary="Get Table Schema",
        description="Returns column/field definitions for a specific table or collection.",
        parameters=[
            OpenApiParameter(
                name="table",
                type=str,
                location=OpenApiParameter.QUERY,
                description="The name of the table or collection.",
                required=True,
            ),
            OpenApiParameter(
                name="database",
                type=str,
                location=OpenApiParameter.QUERY,
                description="Optional database name override.",
                required=False,
            ),
        ],
        responses={200: OpenApiTypes.OBJECT},
    )
    @action(detail=True, methods=["get"], url_path="schema")
    def get_schema(self, request, pk=None):
        """Return column/field definitions for a table or collection."""
        table = request.query_params.get("table")
        database = request.query_params.get("database")

        if not table:
            return Response(
                {"error": "Query param 'table' is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        def _schema(connector, conn):
            schema = connector.get_schema(table=table, database=database)
            return Response({"connection_id": conn.id, **schema})

        return self._with_connector(pk, _schema)

    @extend_schema(
        summary="Get Connection Logs",
        description="Returns the execution logs for this specific connection.",
        responses={200: ConnectionQueryLogSerializer(many=True)},
    )
    @action(detail=True, methods=["get"], url_path="logs")
    def query_logs(self, request, pk=None):
        """Return the audit log for this connection (most recent first)."""
        conn = self.get_object()
        logs = conn.query_logs.order_by("-executed_at")[:100]
        ser = ConnectionQueryLogSerializer(logs, many=True)
        return Response({"connection_id": conn.id, "logs": ser.data})


class SupportedTypesView(APIView):
    """GET /api/supported-types/ — list all registered connector types."""

    @extend_schema(
        summary="Supported Connector Types",
        description="Lists all database types supported by this connector (Postgres, MongoDB, etc.)",
        responses={200: OpenApiTypes.OBJECT},
    )
    def get(self, request):
        from .models import DatabaseType

        types = [
            {
                "value": db_type.value,
                "label": db_type.label,
                "registered": ConnectorRegistry.is_registered(db_type.value),
            }
            for db_type in DatabaseType
        ]
        return Response({"supported_types": types})


class QueryLogListView(APIView):
    """GET /api/logs/ — global query audit log."""

    @extend_schema(
        summary="Global Query Logs",
        description="Returns a consolidated audit log of all queries executed across all connections.",
        responses={200: ConnectionQueryLogSerializer(many=True)},
    )
    def get(self, request):
        logs = ConnectionQueryLog.objects.select_related("connection").order_by(
            "-executed_at"
        )[:200]
        ser = ConnectionQueryLogSerializer(logs, many=True)
        return Response({"logs": ser.data, "count": len(ser.data)})
