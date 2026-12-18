from rest_framework.routers import DefaultRouter

from .views import ChatSessionViewSet, PolicyDocumentViewSet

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

urlpatterns = router.urls
