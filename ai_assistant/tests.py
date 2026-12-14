from unittest.mock import patch

from django.test import TestCase
from django.contrib.auth import get_user_model
from django.urls import reverse

from rest_framework import status
from rest_framework.test import APITestCase

from .models import ChatSession, ChatMessage
from .services.llm_service import GeminiServiceError

User = get_user_model()


# ==========================================================
# CHAT SESSION MODEL TESTS
# ==========================================================


class ChatSessionModelTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            username="test_employee",
            password="TestPass123!",
        )

    def test_chat_session_creation(self):
        session = ChatSession.objects.create(
            user=self.user,
            title="Leave Policy Questions",
        )

        self.assertEqual(session.user, self.user)
        self.assertEqual(session.title, "Leave Policy Questions")

    def test_default_chat_session_title(self):
        session = ChatSession.objects.create(
            user=self.user,
        )

        self.assertEqual(session.title, "New Chat")

    def test_chat_session_string_representation(self):
        session = ChatSession.objects.create(
            user=self.user,
            title="HR Questions",
        )

        self.assertEqual(
            str(session),
            "test_employee - HR Questions",
        )


# ==========================================================
# CHAT MESSAGE MODEL TESTS
# ==========================================================


class ChatMessageModelTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            username="test_employee",
            password="TestPass123!",
        )

        self.session = ChatSession.objects.create(
            user=self.user,
            title="Leave Policy Questions",
        )

    def test_user_message_creation(self):
        message = ChatMessage.objects.create(
            session=self.session,
            role=ChatMessage.Role.USER,
            content="How many casual leaves are available?",
        )

        self.assertEqual(message.session, self.session)
        self.assertEqual(message.role, "user")
        self.assertEqual(
            message.content,
            "How many casual leaves are available?",
        )

    def test_assistant_message_creation(self):
        message = ChatMessage.objects.create(
            session=self.session,
            role=ChatMessage.Role.ASSISTANT,
            content="Please check your HR leave policy.",
        )

        self.assertEqual(message.role, "assistant")

    def test_message_string_representation(self):
        message = ChatMessage.objects.create(
            session=self.session,
            role=ChatMessage.Role.USER,
            content="Hello",
        )

        self.assertEqual(
            str(message),
            "user - Leave Policy Questions",
        )

    def test_multiple_messages_in_one_session(self):
        ChatMessage.objects.create(
            session=self.session,
            role=ChatMessage.Role.USER,
            content="Hello",
        )

        ChatMessage.objects.create(
            session=self.session,
            role=ChatMessage.Role.ASSISTANT,
            content="Hello! How can I help?",
        )

        self.assertEqual(self.session.messages.count(), 2)

    def test_messages_deleted_with_session(self):
        ChatMessage.objects.create(
            session=self.session,
            role=ChatMessage.Role.USER,
            content="Hello",
        )

        self.session.delete()

        self.assertEqual(ChatMessage.objects.count(), 0)


# ==========================================================
# CHAT API AND PRIVACY TESTS
# ==========================================================


class ChatPrivacyAPITests(APITestCase):

    def setUp(self):
        self.user_a = User.objects.create_user(
            username="employee_a",
            password="TestPass123!",
        )

        self.user_b = User.objects.create_user(
            username="employee_b",
            password="TestPass123!",
        )

        self.session_a = ChatSession.objects.create(
            user=self.user_a,
            title="Employee A Chat",
        )

        self.session_b = ChatSession.objects.create(
            user=self.user_b,
            title="Employee B Chat",
        )

        ChatMessage.objects.create(
            session=self.session_b,
            role=ChatMessage.Role.USER,
            content="Private message of Employee B",
        )

        self.list_url = reverse("chat-session-list")

    def test_employee_can_see_only_own_sessions(self):

        self.client.force_authenticate(user=self.user_a)

        response = self.client.get(self.list_url)

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        returned_ids = [item["id"] for item in response.data]

        self.assertIn(self.session_a.id, returned_ids)
        self.assertNotIn(self.session_b.id, returned_ids)

    def test_employee_cannot_access_other_employee_session(self):

        self.client.force_authenticate(user=self.user_a)

        url = reverse(
            "chat-session-detail",
            kwargs={"pk": self.session_b.id},
        )

        response = self.client.get(url)

        self.assertEqual(
            response.status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_employee_cannot_read_other_employee_messages(self):

        self.client.force_authenticate(user=self.user_a)

        url = reverse(
            "chat-session-messages",
            kwargs={"pk": self.session_b.id},
        )

        response = self.client.get(url)

        self.assertEqual(
            response.status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_employee_cannot_send_message_to_other_employee_session(self):

        self.client.force_authenticate(user=self.user_a)

        url = reverse(
            "chat-session-messages",
            kwargs={"pk": self.session_b.id},
        )

        response = self.client.post(
            url,
            {
                "content": "Trying to access another employee's chat",
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_404_NOT_FOUND,
        )

    @patch(
        "ai_assistant.views.GeminiService.generate_response",
        return_value="Hello! How can I help you?",
    )
    def test_client_cannot_set_assistant_role(self, mock_gemini):

        self.client.force_authenticate(user=self.user_a)

        url = reverse(
            "chat-session-messages",
            kwargs={"pk": self.session_a.id},
        )

        response = self.client.post(
            url,
            {
                "content": "Hello",
                "role": "assistant",
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED,
        )

        self.assertEqual(
            response.data["user_message"]["role"],
            ChatMessage.Role.USER,
        )

        self.assertEqual(
            response.data["assistant_message"]["role"],
            ChatMessage.Role.ASSISTANT,
        )

        self.assertEqual(
            self.session_a.messages.count(),
            2,
        )

        mock_gemini.assert_called_once()

    def test_unauthenticated_user_cannot_list_sessions(self):

        self.client.force_authenticate(user=None)

        response = self.client.get(self.list_url)

        self.assertEqual(
            response.status_code,
            status.HTTP_401_UNAUTHORIZED,
        )


# ==========================================================
# GEMINI AI INTEGRATION TESTS
# ==========================================================


class GeminiIntegrationAPITests(APITestCase):

    def setUp(self):

        self.user = User.objects.create_user(
            username="gemini_employee",
            password="TestPass123!",
        )

        self.session = ChatSession.objects.create(
            user=self.user,
            title="Gemini Test Chat",
        )

        self.client.force_authenticate(user=self.user)

        self.messages_url = reverse(
            "chat-session-messages",
            kwargs={"pk": self.session.id},
        )

    @patch(
        "ai_assistant.views.GeminiService.generate_response",
        return_value="HRMS is a Human Resource Management System.",
    )
    def test_gemini_generates_assistant_response(self, mock_gemini):

        response = self.client.post(
            self.messages_url,
            {
                "content": "Explain HRMS.",
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED,
        )

        self.assertEqual(
            response.data["user_message"]["role"],
            ChatMessage.Role.USER,
        )

        self.assertEqual(
            response.data["assistant_message"]["role"],
            ChatMessage.Role.ASSISTANT,
        )

        self.assertEqual(
            response.data["assistant_message"]["content"],
            "HRMS is a Human Resource Management System.",
        )

        self.assertEqual(
            self.session.messages.count(),
            2,
        )

        mock_gemini.assert_called_once()

    @patch(
        "ai_assistant.views.GeminiService.generate_response",
        side_effect=GeminiServiceError("Gemini service unavailable"),
    )
    def test_gemini_service_failure_returns_503(self, mock_gemini):

        response = self.client.post(
            self.messages_url,
            {
                "content": "Explain HRMS.",
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_503_SERVICE_UNAVAILABLE,
        )

        self.assertIn("error", response.data)

        # User message remains saved.
        self.assertEqual(
            self.session.messages.count(),
            1,
        )

        self.assertEqual(
            self.session.messages.first().role,
            ChatMessage.Role.USER,
        )

        mock_gemini.assert_called_once()

    @patch(
        "ai_assistant.views.GeminiService.generate_response",
        return_value="This is a valid response.",
    )
    def test_empty_message_is_rejected(self, mock_gemini):

        response = self.client.post(
            self.messages_url,
            {
                "content": "   ",
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        self.assertEqual(
            self.session.messages.count(),
            0,
        )

        mock_gemini.assert_not_called()

    @patch(
        "ai_assistant.views.GeminiService.generate_response",
        return_value="I can help with that.",
    )
    def test_conversation_history_is_sent_to_gemini(self, mock_gemini):

        ChatMessage.objects.create(
            session=self.session,
            role=ChatMessage.Role.USER,
            content="My name is Rahul.",
        )

        ChatMessage.objects.create(
            session=self.session,
            role=ChatMessage.Role.ASSISTANT,
            content="Hello Rahul!",
        )

        response = self.client.post(
            self.messages_url,
            {
                "content": "What is my name?",
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED,
        )

        # Check the prompt sent to Gemini.
        prompt = mock_gemini.call_args.args[0]

        self.assertIn("My name is Rahul.", prompt)
        self.assertIn("Hello Rahul!", prompt)
        self.assertIn("What is my name?", prompt)

        mock_gemini.assert_called_once()
