# SPDX-License-Identifier: MIT
"""阶段1验证：配置 / 响应 / 红线 / 鉴权 / 脱敏。"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import get, load_config
from app.core.response import ok
from app.core.guard import check_guardrails, mask_pii, guard_summary
from app.auth.deps import resolve_token, check_role_permission, AuthError

n = 0

def check(cond, msg):
    global n
    assert cond, msg
    n += 1

cfg = load_config()
check(cfg.get("app", {}).get("name") == "fsg-contract-handover-assistant", "配置应用名")
check(get("guardrails", "read_only") is True, "只读标志")
r = ok({"x": 1})
check(r["ok"] and r["data"]["x"] == 1, "统一成功响应")
check(check_guardrails({})["ok"], "空请求不触红线")
for f in ("writeback", "auto_decide", "send_to_real_person"):
    g = check_guardrails({f: True})
    check(not g["ok"] and f in g["violations"], f"红线 {f} 被拦截")
check("***ID***" in mask_pii("身份证 110101199001011234 尾号"), "身份证脱敏")
check("***PHONE***" in mask_pii("手机 13812345678"), "手机号脱敏")
u = resolve_token("demo-legal")
check(u["role"] == "legal", "token 解析角色")
check(check_role_permission("legal", "confirm_version"), "法务有确认权限")
check(not check_role_permission("handler", "confirm_version"), "经办无确认权限")
try:
    resolve_token("bad-token")
    check(False, "未知 token 应拒绝")
except AuthError:
    check(True, "未知 token 被拒绝")
gs = guard_summary()
check(all(gs.values()), "红线摘要全开")
print(f"stage1: {n} assertions passed")
