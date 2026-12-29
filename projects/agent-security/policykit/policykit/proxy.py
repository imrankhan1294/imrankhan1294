"""Loopback text-only reverse proxy for non-streaming Chat Completions clients."""
import http.client
import ipaddress
import json
import os
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import BoundedSemaphore
from urllib.parse import urlsplit

from .content import inspect_text

LIMIT = 256 * 1024


class Blocked(ValueError):
    pass


def filtered(text):
    if not isinstance(text, str):
        raise ValueError("expected text")
    result = inspect_text(text)
    if result["flags"]:
        raise Blocked("directive_marker")
    return result["text"]


def admit(body, models):
    if not isinstance(body, dict) or set(body) - {"model", "messages", "temperature", "max_tokens", "stream"}:
        raise ValueError("unsupported request shape")
    if body.get("stream", False) is not False or body["model"] not in models:
        raise Blocked("model_or_stream_policy")
    messages = body["messages"]
    if not isinstance(messages, list) or not 1 <= len(messages) <= 128:
        raise ValueError("invalid messages")
    clean = []
    for msg in messages:
        if set(msg) != {"role", "content"} or msg["role"] not in {"user", "system", "developer", "assistant"}:
            raise ValueError("invalid text message")
        clean.append({"role": msg["role"], "content": filtered(msg["content"])})
    out = {"model": body["model"], "messages": clean}
    if "temperature" in body:
        t = body["temperature"]
        if type(t) not in (int, float) or not 0 <= t <= 2:
            raise ValueError("invalid temperature")
        out["temperature"] = t
    tokens = body.get("max_tokens", 1024)
    if type(tokens) is not int or not 1 <= tokens <= 4096:
        raise ValueError("invalid completion budget")
    out["max_tokens"] = tokens
    return out


def completion(raw, expected_model):
    choices = raw["choices"]
    if not isinstance(choices, list) or len(choices) != 1:
        raise ValueError("expected one text completion")
    choice = choices[0]
    msg = choice["message"]
    if msg.get("tool_calls") or msg.get("function_call") or choice.get("finish_reason") not in {"stop", "length"}:
        raise Blocked("nontext_completion")
    # Reconstruct response fields from a narrow contract. Upstream metadata is untrusted.
    return {"id": "chatcmpl-"+uuid.uuid4().hex, "created": int(time.time()), "object": "chat.completion", "model": expected_model, "choices": [{"index": 0,
            "message": {"role": "assistant", "content": filtered(msg["content"])},
            "finish_reason": choice["finish_reason"]}]}


class LocalProxy(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, upstream, models, key_env=None):
        url = urlsplit(upstream)
        if url.scheme not in ("http", "https") or not url.hostname or url.username or url.password or url.query or url.fragment:
            raise ValueError("invalid upstream")
        if url.scheme == "http" and url.hostname not in {"127.0.0.1", "::1", "localhost"}:
            raise ValueError("remote upstream requires HTTPS")
        if not ipaddress.ip_address(address[0]).is_loopback or not models:
            raise ValueError("loopback address and approved model required")
        self.target, self.models = url, set(models)
        self.token = os.environ[key_env] if key_env else None
        self.slots = BoundedSemaphore(16)
        super().__init__(address, Handler)

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        request.settimeout(15)
        try:
            super().process_request(request, client_address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, *args):
        try:
            super().process_request_thread(*args)
        finally:
            self.slots.release()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # Never emit request targets, credentials or prompt text.

    def reply(self, code, body):
        data = json.dumps(body, allow_nan=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        if self.path != "/v1/chat/completions":
            return self.reply(404, {"error": "unknown_route"})
        lengths = self.headers.get_all("Content-Length") or []
        if self.headers.get("Transfer-Encoding") or len(lengths) != 1 or not lengths[0].isdecimal():
            return self.reply(400, {"error": "content_length_required"})
        if len(lengths[0]) > 7 or int(lengths[0]) > LIMIT:
            return self.reply(413, {"error": "request_too_large"})
        try:
            body = admit(json.loads(self.rfile.read(int(lengths[0]))), self.server.models)
        except Blocked:
            return self.reply(403, {"error": "request_policy"})
        except (ValueError, KeyError, TypeError, RecursionError):
            return self.reply(400, {"error": "invalid_request"})
        url = self.server.target
        factory = http.client.HTTPSConnection if url.scheme == "https" else http.client.HTTPConnection
        conn = factory(url.hostname, url.port, timeout=15)
        try:
            headers = {"Content-Type": "application/json", "Accept-Encoding": "identity"}
            if self.server.token:
                headers["Authorization"] = "Bearer "+self.server.token
            conn.request("POST", url.path or "/v1/chat/completions", json.dumps(body), headers)
            response = conn.getresponse()
            if response.status != 200:
                return self.reply(502, {"error": "upstream_status", "status": response.status})
            data = response.read(LIMIT+1)
            if len(data) > LIMIT:
                raise ValueError("response too large")
            out = completion(json.loads(data), body["model"])
        except Blocked:
            return self.reply(403, {"error": "response_policy"})
        except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError, RecursionError):
            return self.reply(502, {"error": "invalid_upstream_response"})
        finally:
            conn.close()
        return self.reply(200, out)
