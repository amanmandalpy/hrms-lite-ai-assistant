from rest_framework.routers import DefaultRouter

from .views import (
    ChatSessionViewSet,
    PolicyDocumentViewSet,
    PolicyVersionViewSet,
)

router = DefaultRouter()

router.register(
    "sessions",
    ChatSessionViewSet,
    basename="chat-session",
)

router.register(
    "policies",
    PolicyDocumentViewSet,
    basename="policy-document",
)

router.register(
    "policy-versions",
    PolicyVersionViewSet,
    basename="policy-version",
)


urlpatterns = router.urls
