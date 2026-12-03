# SPDX-License-Identifier: MIT
"""Ollama 客户端：全工程唯一模型出口。任何失败都降级转人工，不重试不静默通过。"""
import json
import urllib.request
import urllib.error
from app.core.config import get


def build_payload(user_text, system_text=None):
    messages = []
    if system_text:
        messages.append({"role": "system", "content": system_text})
    messages.append({"role": "user", "content": user_text})
    return {
        "model": get("ollama", "model"),
        "stream": False,
        "format": get("ollama", "format"),
        "think": get("ollama", "think"),
        "options": {
            "temperature": get("ollama", "temperature"),
            "num_ctx": get("ollama", "num_ctx"),
            "num_predict": get("ollama", "num_predict"),
        },
        "messages": messages,
    }


def probe_model():
    """探测模型服务在线状态（只查 /api/tags，短超时）。"""
    url = get("ollama", "base_url").rstrip("/") + "/api/tags"
    timeout = get("ollama", "probe_timeout_seconds", 3)
    try:
        with urllib.request.urlopen(
            urllib.request.Request(url, method="GET"), timeout=timeout
        ) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        names = [m.get("name", "") for m in body.get("models", [])]
        target = get("ollama", "model")
        hit = any(n.split(":")[0] == target.split(":")[0] for n in names)
        return {"online": True, "model": target, "installed": hit,
                "reason": "模型服务在线" if hit else "服务在线但未发现目标模型"}
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, OSError) as e:
        return {"online": False, "model": get("ollama", "model"),
                "installed": False,
                "reason": f"模型服务离线（{type(e).__name__}），抽取步骤将降级转人工"}


def call_model(user_text, system_text=None):
    """调用本地模型。返回 {"ok", "data", "reason"}；失败一律 ok=False。"""
    payload = build_payload(user_text, system_text)
    url = get("ollama", "base_url").rstrip("/") + "/api/chat"
    timeout = get("ollama", "timeout_seconds", 90)
    req = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return {"ok": False, "data": None, "reason": f"模型 HTTP 错误：{e.code}"}
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        return {"ok": False, "data": None, "reason": f"模型不可用：{type(e).__name__}"}
    except (ValueError, UnicodeDecodeError) as e:
        return {"ok": False, "data": None, "reason": f"模型响应损坏：{type(e).__name__}"}

    content = (body.get("message") or {}).get("content", "")
    if not content or not content.strip():
        return {"ok": False, "data": None, "reason": "模型输出为空"}
    try:
        parsed = json.loads(content)
    except (ValueError, TypeError):
        return {"ok": False, "data": None, "reason": "模型输出不是合法 JSON"}
    return {"ok": True, "data": parsed, "reason": "模型输出已解析，待 schema 校验"}
