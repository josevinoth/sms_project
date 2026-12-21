from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase, RequestFactory
from django.contrib.auth.models import AnonymousUser
import json

from chatbot_api.views import chatbot_response

from chatbot_api.services.llm_agent import run_agent
from chatbot_api.tools.registry import execute_tool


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