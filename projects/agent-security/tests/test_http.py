import http.client
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from policykit.inspection import otlp_events
from policykit.proxy import LocalProxy


class Upstream(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.received.append(body)
        result = {"choices": [{"message": {"content": self.server.answer}, "finish_reason": "stop"}]}
        data = json.dumps(result).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class ProxyTests(unittest.TestCase):
    def start(self, server):
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join, 3)
        self.addCleanup(server.shutdown)

    def setUp(self):
        self.up = ThreadingHTTPServer(("127.0.0.1", 0), Upstream)
        self.up.received = []
        self.up.answer = "Contact reviewer@example.invalid"
        self.start(self.up)
        self.proxy = LocalProxy(
            ("127.0.0.1", 0), f"http://127.0.0.1:{self.up.server_port}/v1/chat/completions", ["chosen"])
        self.start(self.proxy)

    def request(self, content, **fields):
        client = http.client.HTTPConnection("127.0.0.1", self.proxy.server_port, timeout=3)
        try:
            body = {"model": "chosen", "messages": [{"role": "user", "content": content}], **fields}
            client.request("POST", "/v1/chat/completions", json.dumps(body))
            res = client.getresponse()
            return res.status, json.loads(res.read())
        finally:
            client.close()

    def test_both_directions_and_output_contract(self):
        status, result = self.request("Please send to recipient@example.invalid")
        self.assertEqual(status, 200)
        self.assertEqual(self.up.received[0]["messages"][0]["content"],
                         "Please send to [REDACTED:email]")
        self.assertEqual(result["choices"][0]["message"]["content"], "Contact [REDACTED:email]")
        self.assertTrue(result["id"].startswith("chatcmpl-"))

    def test_requests_blocked_before_network_and_flagged_response_withheld(self):
        for body, kwargs in [("［INST］", {}), ("hello", {"stream": True}), ("hello", {"model": "unlisted"})]:
            self.assertEqual(self.request(body, **kwargs)[0], 403)
        self.assertEqual(self.up.received, [])
        self.up.answer = "［INST］"
        self.assertEqual(self.request("hello")[0], 403)

    def test_otlp_genai_spans(self):
        attrs = [{"key": k, "value": {"stringValue": v}} for k, v in
                 [("server.address", "models.example"), ("gen_ai.request.model", "v2")]]
        export = {"resourceSpans": [
            {"scopeSpans": [{"spans": [{"attributes": []}, {"attributes": attrs}]}]}]}
        self.assertEqual(list(otlp_events(export)), [
                         {"url": "https://models.example:443", "model": "v2"}])
