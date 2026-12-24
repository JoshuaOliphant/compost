# ABOUTME: A local stand-in for the model API: Claude Code itself runs for real against it, playing a fixed list of steps.
# ABOUTME: Proves what the engine does with compost's hooks and rules, with no key, no network and no cost.
import json
import os
import shutil
import subprocess
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from conftest import PLUGIN_ROOT

USAGE = {"input_tokens": 1, "output_tokens": 1, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}
# What a nested Claude Code would take from the session running the tests, such as its login and synced plugins.
INHERITED = ("CLAUDE", "ANTHROPIC", "CCR_", "AI_AGENT", "SESSION_INGRESS")

needs_claude = pytest.mark.skipif(
    shutil.which("claude") is None and not os.environ.get("CI"),
    reason="the engine tests run the claude CLI; CI installs it, so there a missing CLI fails instead",
)


def use(tool: str, **given) -> dict:
    return {"type": "tool_use", "name": tool, "input": given}


def say(text: str) -> dict:
    return {"type": "text", "text": text}


def events(number: int, block: dict) -> list[dict]:
    """The stream the Messages API sends for one assistant turn holding one block."""
    tool = block["type"] == "tool_use"
    opened = {**block, "id": f"toolu_{number:04d}", "input": {}} if tool else {"type": "text", "text": ""}
    delta = (
        {"type": "input_json_delta", "partial_json": json.dumps(block["input"])}
        if tool
        else {"type": "text_delta", "text": block["text"]}
    )
    message = {"id": f"msg_{number:04d}", "type": "message", "role": "assistant", "model": "scripted", "content": []}
    ended = {"stop_reason": "tool_use" if tool else "end_turn", "stop_sequence": None}
    return [
        {"type": "message_start", "message": {**message, "stop_reason": None, "stop_sequence": None, "usage": USAGE}},
        {"type": "content_block_start", "index": 0, "content_block": opened},
        {"type": "content_block_delta", "index": 0, "delta": delta},
        {"type": "content_block_stop", "index": 0},
        {"type": "message_delta", "delta": ended, "usage": {"output_tokens": 1}},
        {"type": "message_stop"},
    ]


@contextmanager
def serving(steps: list[dict]):
    """Answers each request that offers tools with the next step, by how many turns the conversation already holds, and
    keeps to the last step once they run out. Any other request (a title, a token count) gets a fixed answer."""

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["content-length"])))
            if self.path.split("?")[0].endswith("/count_tokens"):
                return self.reply("application/json", json.dumps({"input_tokens": 1}))
            turns = sum(message["role"] == "assistant" for message in body["messages"])
            block = steps[min(turns, len(steps) - 1)] if body.get("tools") else say("A title")
            stream = "".join(f"event: {event['type']}\ndata: {json.dumps(event)}\n\n" for event in events(turns, block))
            return self.reply("text/event-stream", stream)

        def reply(self, kind: str, text: str):
            self.send_response(200)
            self.send_header("content-type", kind)
            self.end_headers()
            self.wfile.write(text.encode())

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()


@dataclass
class Engine:
    """Claude Code with a throwaway home and the plugin under test, playing scripted steps in `home`'s sessions."""

    home: Path

    def play(self, cwd: Path, *steps: dict, args: tuple[str, ...] = (), prompt: str = "Go.") -> list[dict]:
        """One headless session's stream-json events."""
        uv_cache = subprocess.run(["uv", "cache", "dir"], capture_output=True, text=True, check=True).stdout.strip()
        with serving(list(steps)) as url:
            env = {key: value for key, value in os.environ.items() if not key.startswith(INHERITED)}
            env |= {
                "HOME": str(self.home),
                "CLAUDE_CONFIG_DIR": str(self.home / ".claude"),
                "UV_CACHE_DIR": uv_cache,
                "ANTHROPIC_BASE_URL": url,
                "ANTHROPIC_API_KEY": "scripted",
                "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
            }
            command = ["claude", "-p", prompt, "--output-format", "stream-json", "--verbose", "--include-hook-events"]
            done = subprocess.run(
                [*command, "--plugin-dir", str(PLUGIN_ROOT), *args],
                cwd=cwd,
                env=env,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=120,
                check=False,
            )
        events = [json.loads(line) for line in done.stdout.splitlines() if line.startswith("{")]
        assert events and events[-1].get("type") == "result", f"no result: {done.stdout[-2000:]}\n{done.stderr[-2000:]}"
        return events
