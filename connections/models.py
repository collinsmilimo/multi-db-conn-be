from django.db import models
from django.core.validators import MinValueValidator, MaxValueValidator
import json
from django.contrib.auth.models import AbstractUser


class User(AbstractUser):
    pass

class DatabaseType(models.TextChoices):
    POSTGRESQL = 'postgresql', 'PostgreSQL'
    MYSQL = 'mysql', 'MySQL'
    MONGODB = 'mongodb', 'MongoDB'
    CLICKHOUSE = 'clickhouse', 'ClickHouse'


class ConnectionStatus(models.TextChoices):
    ACTIVE = 'active', 'Active'
    INACTIVE = 'inactive', 'Inactive'
    ERROR = 'error', 'Error'
    TESTING = 'testing', 'Testing'


class DatabaseConnection(models.Model):
    """
    Stores connection configuration for any supported database type.
    Credentials are stored as JSON to support varying fields per DB type.
    """
    name = models.CharField(
        max_length=255,
        unique=True,
        help_text="Human-readable label for this connection"
    )
    db_type = models.CharField(
        max_length=50,
        choices=DatabaseType.choices,
        help_text="Database engine type"
    )
    host = models.CharField(max_length=255)
    port = models.PositiveIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(65535)]
    )
    database_name = models.CharField(
        max_length=255,
        help_text="Target database / schema / collection namespace"
    )
    username = models.CharField(max_length=255, blank=True, default='')
    # In production: use django-encrypted-model-fields or store in vault
    password = models.CharField(max_length=255, blank=True, default='')

    # Extra driver-specific options (SSL certs, auth source, etc.)
    extra_options = models.JSONField(
        default=dict,
        blank=True,
        help_text="Driver-specific key-value options (e.g. ssl_mode, auth_source)"
    )

    status = models.CharField(
        max_length=20,
        choices=ConnectionStatus.choices,
        default=ConnectionStatus.INACTIVE
    )
    last_tested_at = models.DateTimeField(null=True, blank=True)
    last_error = models.TextField(blank=True, default='')

    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name']
        verbose_name = 'Database Connection'
        verbose_name_plural = 'Database Connections'

    def __str__(self):
        return f"{self.name} ({self.db_type} @ {self.host}:{self.port})"

    @property
    def safe_repr(self):
        """Returns a dict representation with the password masked."""
        return {
            'id': self.id,
            'name': self.name,
            'db_type': self.db_type,
            'host': self.host,
            'port': self.port,
            'database_name': self.database_name,
            'username': self.username,
            'password': '***' if self.password else '',
            'extra_options': self.extra_options,
            'status': self.status,
        }


class ConnectionQueryLog(models.Model):
    """Audit log for every query executed through the connector."""
    connection = models.ForeignKey(
        DatabaseConnection,
        on_delete=models.CASCADE,
        related_name='query_logs'
    )
    query = models.TextField()
    parameters = models.JSONField(default=list, blank=True)
    executed_at = models.DateTimeField(auto_now_add=True)
    duration_ms = models.FloatField(null=True, blank=True)
    row_count = models.IntegerField(null=True, blank=True)
    success = models.BooleanField(default=True)
    error_message = models.TextField(blank=True, default='')

    class Meta:
        ordering = ['-executed_at']
        verbose_name = 'Query Log'
        verbose_name_plural = 'Query Logs'

    def __str__(self):
        status = 'OK' if self.success else 'ERR'
        return f"[{status}] {self.connection.name} @ {self.executed_at}"