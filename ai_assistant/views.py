from rest_framework import viewsets, status
from rest_framework.permissions import IsAuthenticated, IsAdminUser
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import MultiPartParser, FormParser

from .models import PolicyDocument
from .serializers import PolicyDocumentSerializer
from .services.policy_service import (
    extract_policy_text,
    get_active_policy_context,
    PolicyExtractionError,
)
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
from .services.llm_service import (
    GeminiService,
    GeminiServiceError,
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

        # Only the authenticated user's session is accessible.
        session = self.get_object()

        # GET: Return chat history.
        if request.method == "GET":

            messages = session.messages.all()

            serializer = ChatMessageSerializer(
                messages,
                many=True,
            )

            return Response(serializer.data)

        # POST: Validate and save the user's message.
        serializer = ChatMessageSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        user_message = serializer.save(
            session=session,
            role=ChatMessage.Role.USER,
        )

        # Get the last 10 previous messages for conversation context.
        previous_messages = list(
            session.messages.exclude(id=user_message.id).order_by("-created_at")[:10]
        )

        previous_messages.reverse()

        # Build conversation history.
        conversation_history = []

        for message in previous_messages:

            role = "USER" if message.role == ChatMessage.Role.USER else "ASSISTANT"

            conversation_history.append(f"{role}: {message.content}")

        history_text = "\n".join(conversation_history)

        # Build the Gemini prompt.
        prompt = f"""
You are a professional HRMS AI Assistant.

Instructions:
1. Answer in clear and simple English.
2. Be helpful, professional, and accurate.
3. Use the conversation history to understand the user's question.
4. Do not invent company-specific HR policies, leave balances,
   employee details, salary information, or other private data.
5. If company-specific information is not provided,
   clearly explain that the information is not available.
6. Do not claim that you accessed company records or databases.

Previous conversation:
{history_text}

Current user question:
{user_message.content}

Provide a clear and relevant answer.
"""

        # Generate AI response.
        try:

            gemini_service = GeminiService()
            policy_context = get_active_policy_context()

            answer = gemini_service.generate_response(
                prompt,
                policy_context=policy_context,
            )

        except GeminiServiceError:

            return Response(
                {
                    "error": "AI service is temporarily unavailable.",
                    "user_message": ChatMessageSerializer(user_message).data,
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        # Save the assistant's response.
        assistant_message = ChatMessage.objects.create(
            session=session,
            role=ChatMessage.Role.ASSISTANT,
            content=answer,
        )

        # Update session activity timestamp.
        session.updated_at = timezone.now()
        session.save(update_fields=["updated_at"])

        # Return both messages.
        return Response(
            {
                "user_message": ChatMessageSerializer(user_message).data,
                "assistant_message": ChatMessageSerializer(assistant_message).data,
            },
            status=status.HTTP_201_CREATED,
        )


class PolicyDocumentViewSet(viewsets.ModelViewSet):
    serializer_class = PolicyDocumentSerializer
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def get_queryset(self):
        user = self.request.user

        if user.is_staff:
            return PolicyDocument.objects.all()

        return PolicyDocument.objects.filter(is_active=True)

    def get_permissions(self):
        if self.action in ["create", "update", "partial_update", "destroy"]:
            return [IsAdminUser()]

        return [IsAuthenticated()]

    def perform_create(self, serializer):
        uploaded_file = serializer.validated_data["file"]

        try:
            extracted_text = extract_policy_text(uploaded_file)
        except PolicyExtractionError as exc:
            raise ValidationError({"file": str(exc)})

        serializer.save(
            uploaded_by=self.request.user,
            extracted_text=extracted_text,
        )

    def perform_update(self, serializer):
        uploaded_file = serializer.validated_data.get("file")

        if uploaded_file:
            try:
                extracted_text = extract_policy_text(uploaded_file)
            except PolicyExtractionError as exc:
                raise ValidationError({"file": str(exc)})

            serializer.save(extracted_text=extracted_text)
        else:
            serializer.save()
