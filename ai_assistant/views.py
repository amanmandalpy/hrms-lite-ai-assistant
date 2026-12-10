from django.utils import timezone

from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import ChatSession, ChatMessage
from .serializers import (
    ChatSessionSerializer,
    ChatMessageSerializer,
)


class ChatSessionViewSet(viewsets.ModelViewSet):

    serializer_class = ChatSessionSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return ChatSession.objects.filter(user=self.request.user).order_by(
            "-updated_at"
        )

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)

    @action(
        detail=True,
        methods=["get", "post"],
        url_path="messages",
    )
    def messages(self, request, pk=None):

        session = self.get_object()

        if request.method == "GET":
            messages = session.messages.all()

            serializer = ChatMessageSerializer(
                messages,
                many=True,
            )

            return Response(serializer.data)

        serializer = ChatMessageSerializer(data=request.data)

        serializer.is_valid(raise_exception=True)

        message = serializer.save(
            session=session,
            role=ChatMessage.Role.USER,
        )

        session.updated_at = timezone.now()
        session.save(update_fields=["updated_at"])

        return Response(
            ChatMessageSerializer(message).data,
            status=status.HTTP_201_CREATED,
        )
