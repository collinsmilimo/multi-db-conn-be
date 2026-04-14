from rest_framework import serializers
from .models import DatabaseConnection, ConnectionQueryLog, DatabaseType


class DatabaseConnectionSerializer(serializers.ModelSerializer):
    password = serializers.CharField(
        write_only=True,
        required=False,
        allow_blank=True,
        help_text="The password for the database connection (never returned in responses).",
    )
    db_type_display = serializers.CharField(
        source="get_db_type_display", read_only=True
    )
    status_display = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = DatabaseConnection
        fields = [
            "id",
            "name",
            "db_type",
            "db_type_display",
            "host",
            "port",
            "database_name",
            "username",
            "password",
            "extra_options",
            "status",
            "status_display",
            "last_tested_at",
            "last_error",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "status",
            "last_tested_at",
            "last_error",
            "created_at",
            "updated_at",
        ]
        extra_kwargs = {
            "db_type": {
                "help_text": "Type of database eg: 'postgres', 'mongodb', 'mysql'"
            },
            "host": {"help_text": "Hostname or IP address of the database server."},
            "port": {
                "help_text": "Port number to connect to (default for DB used if omitted)."
            },
            "database_name": {
                "help_text": "Name of the default database/schema to connect to."
            },
            "extra_options": {
                "help_text": "JSON object for provider-specific settings."
            },
        }

    def validate_db_type(self, value):
        valid = [c[0] for c in DatabaseType.choices]
        if value not in valid:
            raise serializers.ValidationError(
                f"Invalid db_type '{value}'. Choose from: {', '.join(valid)}"
            )
        return value

    def validate_port(self, value):
        if not (1 <= value <= 65535):
            raise serializers.ValidationError("Port must be between 1 and 65535.")
        return value

    def to_representation(self, instance):
        """Mask the password in all outbound representations."""
        data = super().to_representation(instance)
        if instance.password:
            data["password_set"] = True
        else:
            data["password_set"] = False
        return data


class DatabaseConnectionListSerializer(serializers.ModelSerializer):
    """Lightweight serializer for list views."""

    db_type_display = serializers.CharField(
        source="get_db_type_display", read_only=True
    )
    status_display = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = DatabaseConnection
        fields = [
            "id",
            "name",
            "db_type",
            "db_type_display",
            "host",
            "port",
            "database_name",
            "status",
            "status_display",
            "is_active",
            "last_tested_at",
            "updated_at",
        ]


class QueryExecuteSerializer(serializers.Serializer):
    """Validates a query execution request body."""

    query = serializers.CharField(help_text="SQL or JSON query string")
    parameters = serializers.ListField(
        child=serializers.JSONField(),
        required=False,
        default=list,
        help_text="Positional query parameters",
    )
    log = serializers.BooleanField(
        default=True,
        help_text="Whether to persist this query to the audit log",
    )


class ConnectionQueryLogSerializer(serializers.ModelSerializer):
    connection_name = serializers.CharField(source="connection.name", read_only=True)

    class Meta:
        model = ConnectionQueryLog
        fields = [
            "id",
            "connection",
            "connection_name",
            "query",
            "parameters",
            "executed_at",
            "duration_ms",
            "row_count",
            "success",
            "error_message",
        ]


from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password

User = get_user_model()
