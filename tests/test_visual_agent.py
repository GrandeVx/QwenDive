import base64
import io
import json
import os
import unittest
from unittest.mock import patch

from PIL import Image

from lab.visual_agent import next_action, parse_action, split_intent, verify_completion


def screenshot(size):
    buffer = io.BytesIO()
    Image.new("RGB", size).save(buffer, "PNG")
    return buffer.getvalue()


class VisualAgentTests(unittest.TestCase):
    def test_parse(self):
        for kind in "WFB":
            self.assertEqual(parse_action(kind), (kind, None, None))
        self.assertEqual(parse_action("C 0 1000"), ("C", 0, 1000))
        self.assertEqual(parse_action("C 999 1"), ("C", 999, 1))

    def test_intent_format(self):
        self.assertEqual(split_intent("C Salva modifiche|120 560"), ("C 120 560", "Salva modifiche"))
        for token in "WFB":
            self.assertEqual(split_intent(token), (token, None))
        for bad in ("C |5 6", "C  |1 2", "C x|5 1001", "C x|B", "C x|1 2|3", "C x\ny|0 1"):
            with self.subTest(reply=bad), self.assertRaises(ValueError):
                split_intent(bad)

    def test_intent_request(self):
        self.reply("C Menu|412 220")
        raw = next_action(screenshot((10, 10)), "goal", [], intent=True)
        self.assertEqual(split_intent(raw), ("C 412 220", "Menu"))
        body = json.loads(self.connection.request.call_args.args[2])
        self.assertIn('"|"', body["grammar"])
        self.assertEqual(body["max_tokens"], 48)

    def test_invalid(self):
        for text in ("", None, "w", " W", "F\n", "B reason", "C", "C 1", "C 1 2 3",
                     "C 1  2", "C 01 2", "C -1 0", "C 1.5 2", "C 1001 0", "C 0 1001",
                     "C 1 ２", "C 1 2\nW"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse_action(text)

    def setUp(self):
        client = patch("lab.visual_agent.HTTPConnection")
        self.addCleanup(client.stop)
        self.client = client.start()
        self.connection = self.client.return_value
        self.response = self.connection.getresponse.return_value
        self.response.status = 200
        self.reply("C 20 1000")

    def reply(self, text):
        self.response.read.return_value = json.dumps({"choices": [{"message": {"content": text}}]})

    @patch.dict(os.environ, {"QWENDIVE_API_KEY": "test"})
    def test_request(self):
        png = screenshot((50, 80))
        history = ["C 1 2", "W", "W"]
        self.assertEqual(next_action(png, "A free-form goal", history), "C 20 1000")
        self.client.assert_called_once_with("127.0.0.1", 18895, timeout=30)
        method, path, data, headers = self.connection.request.call_args.args
        self.assertEqual((method, path), ("POST", "/v1/chat/completions"))
        self.assertEqual(headers["Authorization"], "Bearer test")
        body = json.loads(data)
        self.assertEqual(body["model"], "Qwen4-35B-A3B")
        self.assertFalse(body["stream"])
        self.assertEqual(body["top_k"], 1)
        self.assertEqual(body["reasoning_effort"], "off")
        self.assertFalse(body["chat_template_kwargs"]["enable_thinking"])
        system, user = body["messages"]
        self.assertEqual((system["role"], user["role"]), ("system", "user"))
        image, prompt = user["content"]
        self.assertEqual(image["image_url"]["url"], "data:image/png;base64," + base64.b64encode(png).decode())
        self.assertIn("A free-form goal", prompt["text"])
        self.assertIn(json.dumps(history), prompt["text"])

    @patch.dict(os.environ, {}, clear=True)
    def test_resize(self):
        for size, expected in [((400, 200), (100, 50)), ((60, 120), (50, 100))]:
            next_action(screenshot(size), "goal", [], max_edge=100)
            _, _, data, headers = self.connection.request.call_args.args
            self.assertNotIn("Authorization", headers)
            url = json.loads(data)["messages"][1]["content"][0]["image_url"]["url"]
            with Image.open(io.BytesIO(base64.b64decode(url.split(",")[1]))) as image:
                self.assertEqual((image.format, image.size), ("PNG", expected))

    def test_reject_bad_reply(self):
        self.reply("C 1001 4")
        with self.assertRaises(ValueError):
            next_action(screenshot((10, 10)), "goal", [])

    def test_independent_verifier(self):
        png = screenshot((50, 80))
        for answer in ("Y", "N"):
            self.reply(answer)
            self.assertEqual(verify_completion(png, "goal"), answer)
        body = json.loads(self.connection.request.call_args.args[2])
        self.assertEqual(body["model"], "Qwen4-35B-A3B")
        self.assertEqual(body["grammar"], 'start: "Y" | "N"')
        system, user = body["messages"]
        self.assertIn("visible evidence", system["content"])
        image, prompt = user["content"]
        self.assertEqual(prompt["text"], "Goal: goal")
        self.assertEqual(base64.b64decode(image["image_url"]["url"].split(",")[1]), png)
        for invalid in ("F", "Yes", "Y\n", None):
            self.reply(invalid)
            with self.assertRaises(ValueError):
                verify_completion(png, "goal")

    def test_context_with_check_first(self):
        next_action(screenshot((10, 10)), "goal", ["C 1 2 -> unchanged"],
                    check_first=True, context="Current screen: A")
        system, user = json.loads(self.connection.request.call_args.args[2])["messages"]
        self.assertIn("Before every action", system["content"])
        prompt = user["content"][1]["text"]
        self.assertIn("unchanged", prompt)
        self.assertIn("Current screen: A", prompt)

    def test_no_redirect(self):
        self.response.status = 307
        with self.assertRaises(RuntimeError):
            next_action(screenshot((10, 10)), "goal", [])
        self.connection.request.assert_called_once()
        self.connection.close.assert_called_once()
