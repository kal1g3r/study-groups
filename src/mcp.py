"""Project MCP adapter. Start in the repo root with python -m src.mcp."""

import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit
import requests

LECTURES = json.loads(
    (Path(__file__).resolve().parents[1] / "mcp-server" / "lectures.json").read_text()
)
TOOLS = {
    "find_lecture": (
        "Find the course lecture with the specified number.",
        {"number": "integer"},
    ),
    "list_lectures": ("List the numbers and titles of all course lectures.", {}),
    "my_groups": ("List the study groups belonging to the current student.", {}),
    "upcoming_sessions": (
        "Read upcoming sessions in the current student’s groups.",
        {},
    ),
    "join_group": (
        "Join an existing open study group as the current student.",
        {"group_id": "string"},
    ),
    "schedule_session": (
        "Schedule a future session in a group you own.",
        {"group_id": "string", "topic": "string", "starts_at": "string"},
    ),
    "recommend_group": (
        "Find an open group that fits the student’s study goal.",
        {"goal": "string"},
    ),
}


def schemas():
    return [
        {
            "name": name,
            "description": desc,
            "inputSchema": {
                "type": "object",
                "properties": {k: {"type": v} for k, v in fields.items()},
                "required": list(fields),
                "additionalProperties": False,
            },
        }
        for name, (desc, fields) in TOOLS.items()
    ]


def call_tool(name, args, request=requests.request):
    expected = TOOLS[name][1]
    if (
        not isinstance(args, dict)
        or set(expected) != set(args)
        or any(
            type(args[k]) is not (int if t == "integer" else str)
            for k, t in expected.items()
        )
    ):
        raise ValueError("Невалидни аргументи.")
    if name == "list_lectures":
        return LECTURES
    if name == "find_lecture":
        for lecture in LECTURES:
            if lecture["number"] == args["number"]:
                return lecture
        raise ValueError("Няма такава лекция.")
    # The API authenticates a normal session and calls the same service as the browser.
    token = os.getenv("STUDY_SESSION_TOKEN")
    if not token:
        raise ValueError("Задайте STUDY_SESSION_TOKEN за своя акаунт.")
    gid = args.get("group_id", "")
    if "group_id" in args and not re.fullmatch("[a-f0-9]{32}", gid):
        raise ValueError("Невалиден идентификатор на група.")
    routes = {
        "my_groups": ("GET", "/api/groups?mine=1"),
        "upcoming_sessions": ("GET", "/api/sessions"),
        "join_group": ("POST", f"/api/groups/{gid}/join"),
        "schedule_session": ("POST", f"/api/groups/{gid}/sessions"),
        "recommend_group": ("POST", "/api/recommendations"),
    }
    method, path = routes[name]
    payload = (
        {k: v for k, v in args.items() if k != "group_id"} if method == "POST" else None
    )
    base = (os.getenv("STUDY_API_URL") or "http://127.0.0.1:8000").rstrip("/")
    url = urlsplit(base)
    local_http = url.scheme == "http" and url.hostname in ("localhost", "127.0.0.1", "::1")
    if not url.hostname or url.username or url.query or url.fragment or (
        url.scheme != "https" and not local_http
    ):
        raise ValueError("За отдалечен MCP достъп използвайте HTTPS.")
    response = request(
        method,
        base + path,
        headers={"Authorization": "Bearer " + token},
        json=payload,
        timeout=12,
        allow_redirects=False,
    )
    if response.status_code >= 300:
        raise ValueError(response.json().get("error", "Заявката бе отказана."))
    return response.json()


def handle(msg):
    if (
        not isinstance(msg, dict)
        or msg.get("jsonrpc") != "2.0"
        or not isinstance(msg.get("method"), str)
    ):
        return {
            "jsonrpc": "2.0",
            "id": None,
            "error": {"code": -32600, "message": "Invalid request"},
        }
    if "id" not in msg:
        return None
    base = {"jsonrpc": "2.0", "id": msg["id"]}
    method = msg["method"]
    params = msg.get("params", {})
    if not isinstance(params, dict):
        return dict(base, error={"code": -32602, "message": "Invalid params"})
    if method == "initialize":
        versions = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
        requested = params.get("protocolVersion")
        result = {
            "protocolVersion": requested if requested in versions else versions[0],
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "study-groups", "version": "1.0"},
        }
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": schemas()}
    elif method == "tools/call":
        name = params.get("name")
        if not isinstance(name, str) or name not in TOOLS:
            return dict(base, error={"code": -32602, "message": "Unknown tool"})
        try:
            value = call_tool(name, params.get("arguments", {}))
            result = {
                "content": [
                    {"type": "text", "text": json.dumps(value, ensure_ascii=False)}
                ]
            }
        except (ValueError, requests.RequestException) as exc:
            message = (
                str(exc) if isinstance(exc, ValueError) else "Услугата не отговаря."
            )
            result = {"content": [{"type": "text", "text": message}], "isError": True}
    else:
        return dict(base, error={"code": -32601, "message": "Method not found"})
    return dict(base, result=result)


def main():
    for line in sys.stdin:
        try:
            reply = handle(json.loads(line))
        except ValueError:
            reply = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": "Parse error"},
            }
        if reply is not None:
            print(json.dumps(reply, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
