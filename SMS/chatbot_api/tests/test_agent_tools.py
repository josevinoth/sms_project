from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase, TestCase, RequestFactory
from django.contrib.auth.models import AnonymousUser
import json
from django.contrib.auth import get_user_model

from chatbot_api.views import chatbot_response, generate_chatbot_stream

from chatbot_api.services.llm_agent import run_agent
from chatbot_api.tools.registry import execute_tool
from chatbot_api.models import ChatConversation, ChatHistory

class AgentToolsTests(SimpleTestCase):
    def test_unknown_tool_returns_error(self):
        user = SimpleNamespace(is_staff=True)
        res = execute_tool("nonexistent_tool", {}, user=user)
        self.assertIn("error", res)

    def test_non_staff_blocked_from_tms_tools(self):
        user = SimpleNamespace(is_staff=False)
        res = execute_tool("count_consignments", {"start_date": "2026-12-01"}, user=user)
        self.assertEqual(res.get("error"), "Permission denied: staff access required.")

    @patch("chatbot_api.services.llm_agent.requests.post")
    @patch("chatbot_api.services.llm_agent.execute_tool")
    def test_run_agent_executes_tool_call_and_returns_grounded_reply(self, mock_exec, mock_post):
        mock_exec.return_value = {"count": 363, "start_date": "2026-12-01", "end_date": "2026-12-05"}

        first_resp = MagicMock()
        first_resp.json.return_value = {
            "message": {
                "role": "assistant",
                "tool_calls": [
                    {
                        "function": {
                            "name": "count_consignments",
                            "arguments": {"start_date": "2026-12-01", "end_date": "2026-12-05"},
                        }
                    }
                ],
            }
        }
        second_resp = MagicMock()
        second_resp.json.return_value = {
            "message": {
                "role": "assistant",
                "content": "There are 363 consignment shipments from 2026-12-01 to 2026-12-05.",
            }
        }
        mock_post.side_effect = [first_resp, second_resp]

        user = SimpleNamespace(is_staff=True)
        reply = run_agent("for the period of 01st dec to 05th dec", user=user, history=[])
        self.assertEqual(reply, "There are 363 consignment shipments from 2026-12-01 to 2026-12-05.")
        mock_exec.assert_called_once_with(
            "count_consignments",
            {"start_date": "2026-12-01", "end_date": "2026-12-05"},
            user=user,
        )

    def test_chatbot_response_returns_401_for_anonymous_user(self):
        factory = RequestFactory()

        request = factory.post(
            "/api/chatbot/chat/",
            data=json.dumps({
                "message": "Show total trips",
                "domain": "tms"
            }),
            content_type="application/json"
        )

        request.user = AnonymousUser()

        response = chatbot_response(request)

        self.assertEqual(response.status_code, 401)

    def test_chatbot_response_returns_400_for_empty_message(self):
        factory = RequestFactory()

        request = factory.post(
            "/api/chatbot/chat/",
            data=json.dumps({
                "message": "",
                "domain": "tms"
            }),
            content_type="application/json"
        )

        request.user = SimpleNamespace(is_authenticated=True)

        response = chatbot_response(request)

        self.assertEqual(response.status_code, 400)

class ChatbotStreamingTests(TestCase):

    def setUp(self):
        User = get_user_model()

        self.user = User.objects.create_user(
            username="stream_test_user",
            password="testpassword123"
        )

        self.conversation = ChatConversation.objects.create(
            user=self.user
        )

    def test_streaming_response_is_saved_to_chat_history(self):

        with patch(
            "chatbot_api.views.stream_ollama_response",
            return_value=iter(["Hello ", "there!"])
        ), patch(
            "chatbot_api.views.log_chatbot_usage"
        ):

            events = list(
                generate_chatbot_stream(
                    user=self.user,
                    conversation=self.conversation,
                    message="Say hello",
                    domain="ems",
                    history=[]
                )
            )

        parsed_events = [
            json.loads(event)
            for event in events
        ]

        streamed_reply = "".join(
            event["content"]
            for event in parsed_events
            if event["type"] == "token"
        )

        self.assertEqual(streamed_reply, "Hello there!")

        self.assertTrue(
            any(event["type"] == "done" for event in parsed_events)
        )

        history = ChatHistory.objects.get(
            conversation=self.conversation
        )

        self.assertEqual(history.user_message, "Say hello")
        self.assertEqual(history.bot_reply, "Hello there!")

    @patch("chatbot_api.views.stream_ollama_response")
    @patch("chatbot_api.views.log_chatbot_usage")
    def test_previous_conversation_memory_is_loaded(
        self,
        mock_log,
        mock_stream
    ):
        ChatHistory.objects.create(
            conversation=self.conversation,
            user=self.user,
            user_message="My project name is BVM",
            bot_reply="Your project name is BVM."
        )

        mock_stream.return_value = iter(["Your project is BVM."])

        events = list(
            generate_chatbot_stream(
                user=self.user,
                conversation=self.conversation,
                message="What is my project name?",
                domain="ems",
                history=[
                    {
                        "role": "user",
                        "content": "My project name is BVM"
                    },
                    {
                        "role": "assistant",
                        "content": "Your project name is BVM."
                    }
                ]
            )
        )

        messages = mock_stream.call_args[0][0]

        self.assertEqual(
            messages[-3]["content"],
            "My project name is BVM"
        )

        self.assertEqual(
            messages[-2]["content"],
            "Your project name is BVM."
        )

        self.assertEqual(
            messages[-1]["content"],
            "What is my project name?"
        )
    @patch("chatbot_api.views.stream_ollama_response")
    @patch("chatbot_api.views.log_chatbot_usage")
    def test_chatbot_response_loads_previous_database_memory(
        self,
        mock_log,
        mock_stream
    ):

        ChatHistory.objects.create(
            conversation=self.conversation,
            user=self.user,
            user_message="My project name is BVM",
            bot_reply="Your project name is BVM."
        )

        mock_stream.return_value = iter(["Your project name is BVM."])

        factory = RequestFactory()

        request = factory.post(
            "/api/chatbot/chat/",
            data=json.dumps({
                "message": "What is my project name?",
                "conversation_id": self.conversation.id,
                "domain": "ems"
            }),
            content_type="application/json"
        )

        request.user = self.user

        from django.contrib.sessions.middleware import SessionMiddleware

        middleware = SessionMiddleware(lambda req: None)
        middleware.process_request(request)
        request.session.save()

        response = chatbot_response(request)

        events = list(response.streaming_content)

        messages = mock_stream.call_args[0][0]

        self.assertEqual(
            messages[-3]["content"],
            "My project name is BVM"
        )

        self.assertEqual(
            messages[-2]["content"],
            "Your project name is BVM."
        )

        self.assertEqual(
            messages[-1]["content"],
            "What is my project name?"
        )