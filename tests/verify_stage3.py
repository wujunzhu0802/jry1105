# SPDX-License-Identifier: MIT
"""阶段3验证：三能力编排 / 人工闸门 / 回归 / 主链路。"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import set_runtime
from app.agents.harness import (
    capability_scope, capability_check, capability_handover, run_pipeline, run_regression
)
from app.human.gate import evaluate_human_review, confirm_result

n = 0
def check(cond, msg):
    global n
    assert cond, msg
    n += 1

# 回归评测 P1 零容忍
reg = run_regression()
check(reg["passed"] and reg["p1_violations"] == 0, "回归 P1 零违规")
check(reg["total"] == 5, "回归样本 5 条")

# 人工闸门 fail-closed
rv = evaluate_human_review({"in_scope": True}, None, False,
                           {"consistent": False}, {"found": False})
check(rv["required"] and len(rv["reasons"]) >= 4, "全红线转人工")
rv_ok = evaluate_human_review({"in_scope": True},
    {"changes": [{"status": "已确认"}]}, True,
    {"consistent": True}, {"found": True})
check(rv_ok["required"] and "零审批权" in "".join(rv_ok["reasons"]), "通过也需人工签认")
check(confirm_result("handler", "confirm", rv_ok)["allowed"] is False, "经办无权确认")
check(confirm_result("legal", "confirm", rv_ok)["allowed"] is True, "法务有权确认")
check(confirm_result("legal", "bad", rv_ok)["allowed"] is False, "未知动作拒绝")

# 三能力
set_runtime("pilot", "contract_list", ["CTR-2026-0001", "CTR-2026-0002", "CTR-2026-0003"])
scope = capability_scope("B", "CTR-2026-0001")
check(scope["in_scope"] and scope["facts"]["rule_version"] == "v3", "能力1 范围核对")
scope_out = capability_scope("B", "CTR-9999")
check(not scope_out["in_scope"], "能力1 范围外")
check_result = capability_check(
    "B", "CTR-2026-0001",
    "续签单版本：v2\n薪酬：18000", "交接单版本：v1\n薪酬：15000",
    "电话里说薪酬改成 20000，续签单未回写", "LK-2001")
check(check_result["version_result"]["consistent"] is False, "能力2 版本不一致检出")
check(check_result["link_result"]["found"] is True, "能力2 关联命中")
ho = capability_handover(check_result, scope)
check(ho["draft"] is None and ho["human_review"]["required"], "能力3 转人工无草稿")

# 主链路
result = run_pipeline("FSG-RENEW-1105-01", "CTR-2026-0001",
    "续签单版本：v2\n薪酬：18000", "交接单版本：v1\n薪酬：15000",
    "电话里说薪酬改成 20000", "LK-2001")
check(result["human_review"]["required"], "主链路转人工")
check(result["draft"] is None, "主链路不产可对外草稿")
check(len(result["evidence_ids"]) >= 5, "证据编号")
print(f"stage3: {n} assertions passed")
