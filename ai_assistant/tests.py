import tempfile

from django.test import override_settings
from unittest.mock import patch
from .services.llm_service import GeminiService, GeminiServiceError
from django.test import TestCase
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.core.files.uploadedfile import SimpleUploadedFile

from rest_framework import status
from rest_framework.test import APITestCase

from .models import (
    ChatSession,
    ChatMessage,
    PolicyDocument,
    PolicyCategory,
)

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

    # 1. Successful Gemini response

    @patch(
        "ai_assistant.views.GeminiService.generate_response",
        return_value="HRMS is a Human Resource Management System.",
    )
    def test_gemini_generates_assistant_response(self, mock_gemini):

        response = self.client.post(
            self.messages_url,
            {"content": "Explain HRMS."},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["user_message"]["role"], ChatMessage.Role.USER)
        self.assertEqual(
            response.data["assistant_message"]["role"], ChatMessage.Role.ASSISTANT
        )
        self.assertEqual(
            response.data["assistant_message"]["content"],
            "HRMS is a Human Resource Management System.",
        )
        self.assertEqual(self.session.messages.count(), 2)

        mock_gemini.assert_called_once()

    # 2. Missing Gemini API key

    def test_missing_gemini_api_key_raises_service_error(self):

        with self.settings(GEMINI_API_KEY=""):
            with self.assertRaises(GeminiServiceError):
                GeminiService()

    # 3. Gemini client initialization failure

    @patch(
        "ai_assistant.services.llm_service.genai.Client",
        side_effect=Exception("Client initialization failed"),
    )
    def test_gemini_client_initialization_failure(self, mock_client):

        with self.assertRaises(GeminiServiceError) as context:
            GeminiService()

        self.assertIn(
            "Unable to initialize Gemini client.",
            str(context.exception),
        )

        mock_client.assert_called_once()

    # 4. Gemini service failure returns HTTP 503

    @patch(
        "ai_assistant.views.GeminiService.generate_response",
        side_effect=GeminiServiceError("Gemini service unavailable"),
    )
    def test_gemini_service_failure_returns_503(self, mock_gemini):

        response = self.client.post(
            self.messages_url,
            {"content": "Explain HRMS."},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_503_SERVICE_UNAVAILABLE,
        )

        self.assertIn("error", response.data)
        self.assertEqual(self.session.messages.count(), 1)
        self.assertEqual(
            self.session.messages.first().role,
            ChatMessage.Role.USER,
        )

        mock_gemini.assert_called_once()

    # 5. Empty message validation

    @patch(
        "ai_assistant.views.GeminiService.generate_response",
        return_value="This is a valid response.",
    )
    def test_empty_message_is_rejected(self, mock_gemini):

        response = self.client.post(
            self.messages_url,
            {"content": "   "},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        self.assertEqual(self.session.messages.count(), 0)

        mock_gemini.assert_not_called()

    # 6. Conversation history sent to Gemini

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
            {"content": "What is my name?"},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED,
        )

        prompt = mock_gemini.call_args.args[0]

        self.assertIn("My name is Rahul.", prompt)
        self.assertIn("Hello Rahul!", prompt)
        self.assertIn("What is my name?", prompt)

        mock_gemini.assert_called_once()


# ==========================================================
# POLICY DOCUMENT API PERMISSION TESTS
# ==========================================================


class PolicyDocumentPermissionAPITests(APITestCase):

    def setUp(self):
        # Create an isolated temporary media directory.
        self.temp_media = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_media.cleanup)

        # Use this directory for uploaded test files.
        self.settings_override = override_settings(MEDIA_ROOT=self.temp_media.name)
        self.settings_override.enable()
        self.addCleanup(self.settings_override.disable)

        # Create test users.
        self.employee = User.objects.create_user(
            username="policy_employee",
            password="TestPass123!",
            is_staff=False,
        )

        self.admin = User.objects.create_user(
            username="policy_admin",
            password="TestPass123!",
            is_staff=True,
        )

        self.policy_list_url = reverse("policy-document-list")

    def test_employee_cannot_upload_policy(self):
        self.client.force_authenticate(user=self.employee)

        response = self.client.post(
            self.policy_list_url,
            {},
            format="multipart",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_admin_can_access_policy_list(self):
        self.client.force_authenticate(user=self.admin)

        response = self.client.get(self.policy_list_url)

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

    def test_admin_can_upload_txt_policy(self):
        self.client.force_authenticate(user=self.admin)
        category = PolicyCategory.objects.create(
            name="Leave",
            description="Employee leave related policies.",
        )
        policy_file = SimpleUploadedFile(
            "leave_policy.txt",
            b"Employees are eligible for casual leave.",
            content_type="text/plain",
        )

        response = self.client.post(
            self.policy_list_url,
            {
                "title": "Leave Policy",
                "category": category.id,
                "file": policy_file,
                "is_active": True,
            },
            format="multipart",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED,
        )

        self.assertEqual(
            PolicyDocument.objects.count(),
            1,
        )

        policy = PolicyDocument.objects.first()

        self.assertEqual(policy.title, "Leave Policy")
        self.assertEqual(policy.category, category)
        self.assertEqual(response.data["category"], category.id)
        self.assertEqual(
            policy.extracted_text,
            "Employees are eligible for casual leave.",
        )
        self.assertEqual(policy.uploaded_by, self.admin)

    def test_admin_cannot_upload_unsupported_file(self):
        self.client.force_authenticate(user=self.admin)

        invalid_file = SimpleUploadedFile(
            "malicious.exe",
            b"invalid file content",
            content_type="application/octet-stream",
        )

        response = self.client.post(
            self.policy_list_url,
            {
                "title": "Invalid Policy",
                "file": invalid_file,
            },
            format="multipart",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        self.assertEqual(PolicyDocument.objects.count(), 0)

    def test_employee_can_see_only_active_policies(self):
        active_policy = PolicyDocument.objects.create(
            title="Active Leave Policy",
            file="hr_policies/active.txt",
            extracted_text="Active policy content",
            uploaded_by=self.admin,
            is_active=True,
        )

        PolicyDocument.objects.create(
            title="Inactive Leave Policy",
            file="hr_policies/inactive.txt",
            extracted_text="Inactive policy content",
            uploaded_by=self.admin,
            is_active=False,
        )

        self.client.force_authenticate(user=self.employee)

        response = self.client.get(self.policy_list_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        returned_ids = [item["id"] for item in response.data]

        self.assertIn(active_policy.id, returned_ids)
        self.assertEqual(len(returned_ids), 1)

    def test_employee_can_see_policy_category(self):
        category = PolicyCategory.objects.create(
            name="Attendance",
            description="Attendance related policies.",
        )

        policy = PolicyDocument.objects.create(
            title="Attendance Policy",
            category=category,
            file="hr_policies/attendance.txt",
            extracted_text="Attendance policy content.",
            uploaded_by=self.admin,
            is_active=True,
        )

        self.client.force_authenticate(user=self.employee)

        response = self.client.get(self.policy_list_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        returned_policy = next(
            item for item in response.data if item["id"] == policy.id
        )

        self.assertEqual(returned_policy["category"], category.id)

    def test_employee_cannot_delete_policy(self):
        policy = PolicyDocument.objects.create(
            title="Leave Policy",
            file="hr_policies/leave.txt",
            extracted_text="Leave policy content",
            uploaded_by=self.admin,
            is_active=True,
        )

        self.client.force_authenticate(user=self.employee)

        delete_url = reverse(
            "policy-document-detail",
            kwargs={"pk": policy.id},
        )

        response = self.client.delete(delete_url)

        self.assertEqual(
            response.status_code,
            status.HTTP_403_FORBIDDEN,
        )

        self.assertTrue(PolicyDocument.objects.filter(pk=policy.id).exists())

    def test_employee_cannot_update_policy(self):
        policy = PolicyDocument.objects.create(
            title="Leave Policy",
            file="hr_policies/leave.txt",
            extracted_text="Leave policy content",
            uploaded_by=self.admin,
            is_active=True,
        )

        self.client.force_authenticate(user=self.employee)

        update_url = reverse(
            "policy-document-detail",
            kwargs={"pk": policy.id},
        )

        response = self.client.patch(
            update_url,
            {"title": "Modified Leave Policy"},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_403_FORBIDDEN,
        )

        policy.refresh_from_db()

        self.assertEqual(policy.title, "Leave Policy")

    def test_admin_can_update_policy_title(self):
        policy = PolicyDocument.objects.create(
            title="Old Leave Policy",
            file="hr_policies/leave.txt",
            extracted_text="Leave policy content",
            uploaded_by=self.admin,
            is_active=True,
        )

        self.client.force_authenticate(user=self.admin)

        update_url = reverse(
            "policy-document-detail",
            kwargs={"pk": policy.id},
        )

        response = self.client.patch(
            update_url,
            {"title": "Updated Leave Policy"},
            format="multipart",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        policy.refresh_from_db()

        self.assertEqual(policy.title, "Updated Leave Policy")
        self.assertEqual(
            policy.extracted_text,
            "Leave policy content",
        )
