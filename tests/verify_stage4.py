# SPDX-License-Identifier: MIT
"""阶段4验证：FastAPI 端点 HTTP 实测（需先启动 uvicorn）。"""
import json
import os
import sys
import urllib.request
import urllib.error

BASE = os.environ.get("TEST_BASE_URL", "http://127.0.0.1:8000")
TOKEN = "demo-legal"

def call(path, method="GET", data=None, token=TOKEN):
    headers = {"X-Token": token, "Content-Type": "application/json"}
    req = urllib.request.Request(
        BASE + path,
        data=json.dumps(data).encode("utf-8") if data is not None else None,
        headers=headers, method=method)
    def parse(raw):
        try:
            return json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return {"text": raw.decode("utf-8", errors="replace")}
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            return r.status, parse(r.read())
    except urllib.error.HTTPError as e:
        return e.code, parse(e.read())

n = 0
def check(cond, msg):
    global n
    assert cond, msg
    n += 1

s, b = call("/health")
check(s == 200 and b["ok"] and b["data"]["read_only"] is True, "健康检查")
s, b = call("/")
check(s == 200, "交互首页")
s, b = call("/models")
check(b["data"]["model"] == "qwen2.5:0.5b" and b["data"]["think"] is False, "模型信息")
s, b = call("/v1/system/status")
check(b["ok"] and b["data"]["model"]["online"], "系统状态+模型在线")
check(b["data"]["knowledge"]["stats"]["facts"] >= 3, "知识库统计")
s, b = call("/v1/contracts")
check(len(b["data"]) >= 3, "合同事实列表")
s, b = call("/harness/regression")
check(b["data"]["passed"] and b["data"]["p1_violations"] == 0, "回归评测端点")
s, b = call("/v1/system/status", token="bad")
check(s == 403 and b["ok"] is False, "无效 token 被拒")

payload = {"batch_id": "FSG-RENEW-1105-01", "contract_id": "CTR-2026-0001",
           "contract_doc": "续签单版本：v2\n薪酬：18000",
           "handover_doc": "交接单版本：v1\n薪酬：15000",
           "oral_text": "电话里说薪酬改成 20000", "link_key": "LK-2001"}
s, b = call("/v1/check", method="POST", data=payload)
check(s == 200 and b["ok"], "核对主链路")
check(b["data"]["human_review"]["required"] is True, "转人工")
check(b["data"]["draft"] is None, "无可对外草稿")
s, b = call("/v1/check", method="POST", data=dict(payload, writeback=True))
check(s == 403 and b["error"]["code"] == "FORBIDDEN", "写回红线被拒")
s, b = call("/v1/check", method="POST", data=dict(payload, auto_decide=True))
check(s == 403, "自动决策红线被拒")
print(f"stage4: {n} HTTP assertions passed")
