from django.contrib import admin
from .models import DatabaseConnection, ConnectionQueryLog


@admin.register(DatabaseConnection)
class DatabaseConnectionAdmin(admin.ModelAdmin):
    list_display = ['name', 'db_type', 'host', 'port', 'database_name', 'status', 'is_active', 'updated_at']
    list_filter = ['db_type', 'status', 'is_active']
    search_fields = ['name', 'host', 'database_name']
    readonly_fields = ['status', 'last_tested_at', 'last_error', 'created_at', 'updated_at']
    fieldsets = (
        ('Identity', {'fields': ('name', 'db_type', 'is_active')}),
        ('Connection', {'fields': ('host', 'port', 'database_name', 'username', 'password')}),
        ('Options', {'fields': ('extra_options',)}),
        ('Status', {'fields': ('status', 'last_tested_at', 'last_error')}),
        ('Timestamps', {'fields': ('created_at', 'updated_at')}),
    )


@admin.register(ConnectionQueryLog)
class ConnectionQueryLogAdmin(admin.ModelAdmin):
    list_display = ['connection', 'success', 'duration_ms', 'row_count', 'executed_at']
    list_filter = ['success', 'connection']
    search_fields = ['query', 'connection__name']
    readonly_fields = [f.name for f in ConnectionQueryLog._meta.fields]
