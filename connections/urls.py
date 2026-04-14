from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import (
    DatabaseConnectionViewSet,
    SupportedTypesView,
    QueryLogListView,
)

router = DefaultRouter()
router.register(r"connections", DatabaseConnectionViewSet, basename="connection")

urlpatterns = [
    path("", include(router.urls)),
    path("supported-types/", SupportedTypesView.as_view(), name="supported-types"),
    path("logs/", QueryLogListView.as_view(), name="global-logs"),
]
