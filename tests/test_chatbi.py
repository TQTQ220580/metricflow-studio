import json
import unittest
from unittest.mock import patch

from agent.pipeline import EcommerceDataAgent
from backend.main import app


class LiveChatBITests(unittest.IsolatedAsyncioTestCase):
    async def test_live_query_returns_real_warehouse_data_and_model_insight(self):
        body = json.dumps({"question": "What was the November MAU?", "api_key": "test-placeholder"}).encode()
        path = "/api/chatbi/query"
        messages = []

        async def receive():
            return {"type": "http.request", "body": body, "more_body": False}

        async def send(message):
            messages.append(message)

        scope = {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.4"},
            "method": "POST",
            "scheme": "http",
            "root_path": "",
            "path": path,
            "raw_path": path.encode(),
            "query_string": b"",
            "headers": [(b"content-type", b"application/json")],
            "client": ("127.0.0.1", 12345),
            "server": ("testserver", 80),
        }
        with patch.object(EcommerceDataAgent, "_chat") as model:
            model.side_effect = [
                ("SELECT active_users FROM kpi_monthly WHERE month = DATE '2019-11-01'", 10, 10),
                ("November MAU was 3,696,117.", 10, 10),
            ]
            await app(scope, receive, send)

        status = next(message["status"] for message in messages if message["type"] == "http.response.start")
        response = json.loads(b"".join(message.get("body", b"") for message in messages if message["type"] == "http.response.body"))
        self.assertEqual(status, 200, response)
        self.assertEqual(response["mode"], "llm_live")
        self.assertTrue(response["ok"])
        self.assertEqual(response["columns"], ["active_users"])
        self.assertEqual(response["rows"], [[3696117]])
        self.assertEqual(response["insight"], "November MAU was 3,696,117.")
        self.assertEqual(model.call_count, 2)
