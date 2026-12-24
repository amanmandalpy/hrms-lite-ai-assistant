import tempfile
from datetime import date, timedelta
from employees.models import Employee, Department
from django.test import override_settings
from unittest.mock import patch
from .services.llm_service import GeminiService, GeminiServiceError
from django.test import TestCase
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.urls import reverse
from django.core.files.uploadedfile import SimpleUploadedFile

from rest_framework import status
from rest_framework.test import APITestCase

from .models import (
    ChatSession,
    ChatMessage,
    PolicyDocument,
    PolicyCategory,
    PolicyVersion,
    PolicyAcknowledgement,
)
from .services.policy_service import (
    refresh_policy_lifecycle,
    get_active_policy_context,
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

        hr_admin_group, _ = Group.objects.get_or_create(name="HR Admin")
        self.admin.groups.add(hr_admin_group)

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
            status=PolicyDocument.Status.ACTIVE,
            is_active=True,
        )

        PolicyVersion.objects.create(
            policy=active_policy,
            version_number=1,
            file="hr_policies/active.txt",
            extracted_text="Active policy content",
            created_by=self.admin,
            status=PolicyVersion.Status.ACTIVE,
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
            status=PolicyDocument.Status.ACTIVE,
            is_active=True,
        )

        PolicyVersion.objects.create(
            policy=policy,
            version_number=1,
            file="hr_policies/attendance.txt",
            extracted_text="Attendance policy content.",
            created_by=self.admin,
            status=PolicyVersion.Status.ACTIVE,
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


class PolicyLifecycleAPITests(APITestCase):

    def setUp(self):
        self.temp_media = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_media.cleanup)

        self.settings_override = override_settings(MEDIA_ROOT=self.temp_media.name)
        self.settings_override.enable()
        self.addCleanup(self.settings_override.disable)

        self.admin = User.objects.create_user(
            username="lifecycle_admin",
            password="TestPass123!",
            is_staff=True,
        )
        hr_group, _ = Group.objects.get_or_create(name="HR Admin")
        self.admin.groups.add(hr_group)

        self.employee_user = User.objects.create_user(
            username="lifecycle_employee",
            password="TestPass123!",
        )

        self.department = Department.objects.create(name="Lifecycle Department")

        self.employee = Employee.objects.create(
            user=self.employee_user,
            employee_id="EMP-LC-001",
            department=self.department,
            designation="Software Engineer",
            date_of_joining=date.today(),
            status=Employee.EmploymentStatus.ACTIVE,
        )

        self.category = PolicyCategory.objects.create(
            name="Lifecycle Category",
            description="Policy lifecycle tests",
        )

        self.policy = PolicyDocument.objects.create(
            title="Lifecycle Test Policy",
            category=self.category,
            file="hr_policies/legacy.txt",
            uploaded_by=self.admin,
            status=PolicyDocument.Status.DRAFT,
            is_active=False,
        )

        self.version = PolicyVersion.objects.create(
            policy=self.policy,
            version_number=1,
            file="hr_policies/versions/v1.txt",
            extracted_text="Original policy content.",
            created_by=self.admin,
            status=PolicyVersion.Status.DRAFT,
            effective_date=date.today(),
            expiry_date=date.today() + timedelta(days=30),
        )

        self.policy_detail_url = reverse(
            "policy-document-detail",
            kwargs={"pk": self.policy.pk},
        )

    def create_version(self, version_number, effective_date=None):
        return PolicyVersion.objects.create(
            policy=self.policy,
            version_number=version_number,
            file=f"hr_policies/versions/v{version_number}.txt",
            extracted_text=f"Policy content version {version_number}.",
            created_by=self.admin,
            status=PolicyVersion.Status.DRAFT,
            effective_date=effective_date or date.today(),
            expiry_date=date.today() + timedelta(days=60),
        )

    def publish(self, version):
        return self.client.post(
            reverse(
                "policy-document-publish",
                kwargs={"pk": self.policy.pk},
            ),
            {"version_id": version.pk},
            format="multipart",
        )

    def test_admin_can_create_policy_version(self):
        self.client.force_authenticate(user=self.admin)

        uploaded_file = SimpleUploadedFile(
            "policy_v2.txt",
            b"Updated policy content.",
            content_type="text/plain",
        )

        response = self.client.post(
            reverse(
                "policy-document-create-version",
                kwargs={"pk": self.policy.pk},
            ),
            {"file": uploaded_file},
            format="multipart",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

        self.assertEqual(
            PolicyVersion.objects.filter(policy=self.policy).count(),
            2,
        )

        created_version = PolicyVersion.objects.get(
            policy=self.policy,
            version_number=2,
        )

        self.assertEqual(
            created_version.status,
            PolicyVersion.Status.DRAFT,
        )

        self.assertEqual(
            created_version.effective_date,
            date.today(),
        )

    def test_employee_cannot_create_policy_version(self):
        self.client.force_authenticate(user=self.employee_user)

        response = self.client.post(
            reverse(
                "policy-document-create-version",
                kwargs={"pk": self.policy.pk},
            ),
            {},
            format="multipart",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_admin_can_publish_version_immediately(self):
        self.client.force_authenticate(user=self.admin)

        response = self.publish(self.version)

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        self.version.refresh_from_db()
        self.policy.refresh_from_db()

        self.assertEqual(
            self.version.status,
            PolicyVersion.Status.ACTIVE,
        )
        self.assertEqual(
            self.policy.status,
            PolicyDocument.Status.ACTIVE,
        )
        self.assertTrue(self.policy.is_active)

    def test_future_version_is_scheduled_without_deactivating_active_version(self):
        self.client.force_authenticate(user=self.admin)

        active_version = self.create_version(2)
        active_response = self.publish(active_version)

        self.assertEqual(
            active_response.status_code,
            status.HTTP_200_OK,
        )

        future_version = self.create_version(
            3,
            effective_date=date.today() + timedelta(days=10),
        )

        response = self.publish(future_version)

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        active_version.refresh_from_db()
        future_version.refresh_from_db()
        self.policy.refresh_from_db()

        self.assertEqual(
            active_version.status,
            PolicyVersion.Status.ACTIVE,
        )
        self.assertEqual(
            future_version.status,
            PolicyVersion.Status.SCHEDULED,
        )
        self.assertEqual(
            self.policy.status,
            PolicyDocument.Status.ACTIVE,
        )

    def test_immediate_publish_expires_previous_active_version(self):
        self.client.force_authenticate(user=self.admin)

        first_response = self.publish(self.version)
        self.assertEqual(first_response.status_code, status.HTTP_200_OK)

        second_version = self.create_version(2)

        response = self.publish(second_version)

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        self.version.refresh_from_db()
        second_version.refresh_from_db()

        self.assertEqual(
            self.version.status,
            PolicyVersion.Status.EXPIRED,
        )
        self.assertEqual(
            second_version.status,
            PolicyVersion.Status.ACTIVE,
        )

    def test_inactive_version_cannot_be_published(self):
        self.client.force_authenticate(user=self.admin)

        self.version.status = PolicyVersion.Status.INACTIVE
        self.version.save(update_fields=["status"])

        response = self.publish(self.version)

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

    def test_deactivate_marks_all_versions_inactive(self):
        self.client.force_authenticate(user=self.admin)

        second_version = self.create_version(2)

        response = self.client.post(
            reverse(
                "policy-document-deactivate",
                kwargs={"pk": self.policy.pk},
            )
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        self.policy.refresh_from_db()
        self.version.refresh_from_db()
        second_version.refresh_from_db()

        self.assertEqual(
            self.policy.status,
            PolicyDocument.Status.INACTIVE,
        )
        self.assertFalse(self.policy.is_active)

        self.assertEqual(
            self.version.status,
            PolicyVersion.Status.INACTIVE,
        )
        self.assertEqual(
            second_version.status,
            PolicyVersion.Status.INACTIVE,
        )

    def test_employee_can_acknowledge_active_policy_version(self):
        self.client.force_authenticate(user=self.admin)

        publish_response = self.publish(self.version)
        self.assertEqual(
            publish_response.status_code,
            status.HTTP_200_OK,
        )

        self.client.force_authenticate(user=self.employee_user)

        response = self.client.post(
            reverse(
                "policy-document-acknowledge",
                kwargs={"pk": self.policy.pk},
            ),
            {"version_id": self.version.pk},
            format="multipart",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED,
        )
        self.assertEqual(
            PolicyAcknowledgement.objects.filter(
                employee=self.employee,
                policy_version=self.version,
            ).count(),
            1,
        )

    def test_duplicate_acknowledgement_is_prevented(self):
        self.client.force_authenticate(user=self.admin)
        self.publish(self.version)

        self.client.force_authenticate(user=self.employee_user)

        url = reverse(
            "policy-document-acknowledge",
            kwargs={"pk": self.policy.pk},
        )

        first_response = self.client.post(
            url,
            {"version_id": self.version.pk},
            format="multipart",
        )

        second_response = self.client.post(
            url,
            {"version_id": self.version.pk},
            format="multipart",
        )

        self.assertEqual(
            first_response.status_code,
            status.HTTP_201_CREATED,
        )
        self.assertEqual(
            second_response.status_code,
            status.HTTP_200_OK,
        )

        self.assertEqual(
            PolicyAcknowledgement.objects.filter(
                employee=self.employee,
                policy_version=self.version,
            ).count(),
            1,
        )

    def test_inactive_employee_cannot_acknowledge_policy(self):
        self.client.force_authenticate(user=self.admin)
        self.publish(self.version)

        self.employee.status = Employee.EmploymentStatus.INACTIVE
        self.employee.save(update_fields=["status"])

        self.client.force_authenticate(user=self.employee_user)

        response = self.client.post(
            reverse(
                "policy-document-acknowledge",
                kwargs={"pk": self.policy.pk},
            ),
            {"version_id": self.version.pk},
            format="multipart",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_employee_can_see_only_active_policy_versions(self):
        self.client.force_authenticate(user=self.admin)
        self.publish(self.version)
        self.create_version(2)

        self.client.force_authenticate(user=self.employee_user)
        response = self.client.get(
            reverse("policy-document-versions", kwargs={"pk": self.policy.pk})
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["id"], self.version.pk)

    def test_hr_admin_can_see_all_policy_versions(self):
        self.client.force_authenticate(user=self.admin)
        self.publish(self.version)
        self.create_version(2)

        response = self.client.get(
            reverse("policy-document-versions", kwargs={"pk": self.policy.pk})
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 2)

    def test_employee_cannot_access_policy_acknowledgement_report(self):
        self.client.force_authenticate(user=self.employee_user)
        response = self.client.get(
            reverse("policy-document-report", kwargs={"pk": self.policy.pk})
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_hr_admin_can_access_policy_acknowledgement_report(self):
        self.client.force_authenticate(user=self.admin)
        self.publish(self.version)

        response = self.client.get(
            reverse("policy-document-report", kwargs={"pk": self.policy.pk})
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("total_acknowledgements", response.data)
        self.assertIn("acknowledgements", response.data)


class PolicyLifecycleServiceTests(TestCase):

    def setUp(self):
        self.today = date.today()

        self.user = User.objects.create_user(
            username="policy_service_admin",
            password="testpass123",
        )

        self.category = PolicyCategory.objects.create(
            name="Service Test Category",
        )

        self.policy = PolicyDocument.objects.create(
            title="Service Lifecycle Test Policy",
            category=self.category,
            file="hr_policies/service_test.txt",
            uploaded_by=self.user,
            status=PolicyDocument.Status.SCHEDULED,
            is_active=False,
        )

    def create_version(self, version_number, status, effective_date, expiry_date=None):
        return PolicyVersion.objects.create(
            policy=self.policy,
            version_number=version_number,
            file=f"hr_policies/versions/service_v{version_number}.txt",
            extracted_text=f"Test policy content version {version_number}",
            status=status,
            effective_date=effective_date,
            expiry_date=expiry_date,
            created_by=self.user,
        )

    def test_scheduled_version_becomes_active_on_effective_date(self):
        version = self.create_version(
            version_number=1,
            status=PolicyVersion.Status.SCHEDULED,
            effective_date=self.today,
            expiry_date=self.today + timedelta(days=30),
        )

        refresh_policy_lifecycle(today=self.today)

        version.refresh_from_db()
        self.policy.refresh_from_db()

        self.assertEqual(version.status, PolicyVersion.Status.ACTIVE)
        self.assertEqual(self.policy.status, PolicyDocument.Status.ACTIVE)
        self.assertTrue(self.policy.is_active)

    def test_active_version_expires_after_expiry_date(self):
        version = self.create_version(
            version_number=1,
            status=PolicyVersion.Status.ACTIVE,
            effective_date=self.today - timedelta(days=30),
            expiry_date=self.today - timedelta(days=1),
        )

        self.policy.status = PolicyDocument.Status.ACTIVE
        self.policy.is_active = True
        self.policy.save()

        refresh_policy_lifecycle(today=self.today)

        version.refresh_from_db()
        self.policy.refresh_from_db()

        self.assertEqual(version.status, PolicyVersion.Status.EXPIRED)
        self.assertEqual(self.policy.status, PolicyDocument.Status.EXPIRED)
        self.assertFalse(self.policy.is_active)

    def test_new_scheduled_version_expires_previous_active_version(self):
        old_version = self.create_version(
            version_number=1,
            status=PolicyVersion.Status.ACTIVE,
            effective_date=self.today - timedelta(days=30),
            expiry_date=self.today + timedelta(days=60),
        )

        new_version = self.create_version(
            version_number=2,
            status=PolicyVersion.Status.SCHEDULED,
            effective_date=self.today,
            expiry_date=self.today + timedelta(days=90),
        )

        self.policy.status = PolicyDocument.Status.ACTIVE
        self.policy.is_active = True
        self.policy.save()

        refresh_policy_lifecycle(today=self.today)

        old_version.refresh_from_db()
        new_version.refresh_from_db()
        self.policy.refresh_from_db()

        self.assertEqual(old_version.status, PolicyVersion.Status.EXPIRED)
        self.assertEqual(new_version.status, PolicyVersion.Status.ACTIVE)
        self.assertEqual(self.policy.status, PolicyDocument.Status.ACTIVE)
        self.assertTrue(self.policy.is_active)

    def test_draft_and_inactive_versions_are_not_auto_published(self):
        draft_version = self.create_version(
            version_number=1,
            status=PolicyVersion.Status.DRAFT,
            effective_date=self.today,
        )

        inactive_version = self.create_version(
            version_number=2,
            status=PolicyVersion.Status.INACTIVE,
            effective_date=self.today,
        )

        refresh_policy_lifecycle(today=self.today)

        draft_version.refresh_from_db()
        inactive_version.refresh_from_db()
        self.policy.refresh_from_db()

        self.assertEqual(draft_version.status, PolicyVersion.Status.DRAFT)
        self.assertEqual(inactive_version.status, PolicyVersion.Status.INACTIVE)
        self.assertFalse(self.policy.is_active)

    def test_ai_context_includes_only_active_policy_versions(self):
        active_version = self.create_version(
            version_number=1,
            status=PolicyVersion.Status.ACTIVE,
            effective_date=self.today - timedelta(days=5),
            expiry_date=self.today + timedelta(days=30),
        )

        draft_version = self.create_version(
            version_number=2,
            status=PolicyVersion.Status.DRAFT,
            effective_date=self.today,
        )

        self.policy.status = PolicyDocument.Status.ACTIVE
        self.policy.is_active = True
        self.policy.save()

        context = get_active_policy_context(today=self.today)

        self.assertIn("Service Lifecycle Test Policy", context)
        self.assertIn("Version: 1", context)
        self.assertIn(active_version.extracted_text, context)
        self.assertNotIn(draft_version.extracted_text, context)

    def test_policy_is_available_on_effective_and_expiry_dates(self):
        version = self.create_version(
            version_number=1,
            status=PolicyVersion.Status.ACTIVE,
            effective_date=self.today,
            expiry_date=self.today,
        )

        self.policy.status = PolicyDocument.Status.ACTIVE
        self.policy.is_active = True
        self.policy.save()

        context = get_active_policy_context(today=self.today)

        self.assertEqual(
            PolicyVersion.objects.get(pk=version.pk).status,
            PolicyVersion.Status.ACTIVE,
        )
        self.assertIn(version.extracted_text, context)

    def test_inactive_policy_is_excluded_from_ai_context(self):
        version = self.create_version(
            version_number=1,
            status=PolicyVersion.Status.ACTIVE,
            effective_date=self.today - timedelta(days=5),
            expiry_date=self.today + timedelta(days=30),
        )

        self.policy.status = PolicyDocument.Status.INACTIVE
        self.policy.is_active = False
        self.policy.save()

        context = get_active_policy_context(today=self.today)

        self.assertNotIn(version.extracted_text, context)

    def test_future_effective_policy_is_excluded_from_ai_context(self):
        version = self.create_version(
            version_number=1,
            status=PolicyVersion.Status.SCHEDULED,
            effective_date=self.today + timedelta(days=5),
            expiry_date=self.today + timedelta(days=30),
        )

        self.policy.status = PolicyDocument.Status.SCHEDULED
        self.policy.is_active = False
        self.policy.save()

        context = get_active_policy_context(today=self.today)

        version.refresh_from_db()

        self.assertEqual(version.status, PolicyVersion.Status.SCHEDULED)
        self.assertNotIn(version.extracted_text, context)

    def test_expired_policy_is_excluded_from_ai_context(self):
        version = self.create_version(
            version_number=1,
            status=PolicyVersion.Status.ACTIVE,
            effective_date=self.today - timedelta(days=30),
            expiry_date=self.today - timedelta(days=1),
        )

        self.policy.status = PolicyDocument.Status.ACTIVE
        self.policy.is_active = True
        self.policy.save()

        context = get_active_policy_context(today=self.today)

        version.refresh_from_db()

        self.assertEqual(version.status, PolicyVersion.Status.EXPIRED)
        self.assertNotIn(version.extracted_text, context)
