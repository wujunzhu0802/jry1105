# SPDX-License-Identifier: MIT
"""阶段2验证：知识库 / 版本规则 / schema / 模型客户端。"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.rules import compare_versions, has_unconfirmed, extract_version
from app.core.schema import validate_model_output, REQUIRED_TOP
from app.knowledge import store as kb
from app.knowledge.graph import get_contract_facts, resolve_by_link, in_pilot
from app.llm.ollama_client import build_payload, probe_model

n = 0
def check(cond, msg):
    global n
    assert cond, msg
    n += 1

# 版本规则
check(compare_versions("v3", "v3", "v3")["consistent"], "三版本一致")
check(not compare_versions("v3", "v2", "v3")["consistent"], "版本不一致")
check(not compare_versions("v3", None, "v3")["consistent"], "版本缺失")
check(extract_version("续签单版本：v3\n岗位：店员", "续签单版本") == "v3", "版本解析")
check(extract_version("", "续签单版本") is None, "空文本解析")
check(not has_unconfirmed([{"status": "已确认"}]), "全部已确认返回 False")
check(has_unconfirmed([{"status": "未确认"}]), "未确认检出")
check(has_unconfirmed([{"status": "非法"}]), "非法状态 fail-closed")

# schema
good = {"batch_id": "B", "contract_id": "CTR-2026-0001",
        "changes": [{"status": "未确认", "source_ref": "电话", "new_value": "夜班"}],
        "missing_items": [], "handover_draft": {"ready": False}}
check(validate_model_output(good)["valid"], "合规输出")
bad = dict(good, changes=[{"status": "未确认"}])
check(not validate_model_output(bad)["valid"], "缺字段/来源被拒")
dirty = dict(good, handover_draft={"ready": True, "unconfirmed_items": ["薪酬"]})
check(not validate_model_output(dirty)["valid"], "ready=true 带未确认被拒")
check("version_check" not in REQUIRED_TOP, "版本字段不由模型给")

# 知识库
check(kb.stats()["facts"] >= 3, "facts 数据")
check(kb.stats()["evidence"] >= 6, "evidence 数据")
f = get_contract_facts("CTR-2026-0001")
check(f is not None and f["rule_version"] == "v3", "合同事实查询")
check(get_contract_facts("NO-SUCH") is None, "未命中不猜")
check(resolve_by_link("LK-2001")["found"], "关联编号命中")
check(not resolve_by_link(None)["found"], "关联编号缺失")
check(not resolve_by_link("BAD")["found"], "关联编号无匹配")
check(in_pilot("CTR-2026-0001")["in_scope"], "试点命中")
check(not in_pilot("CTR-9999")["in_scope"], "试点外")
check(len(kb.search("口头改了岗位条件")) >= 1, "证据检索")

# 模型客户端
p = build_payload("hi", "sys")
check(p["model"] == "qwen2.5:0.5b" and p["think"] is False, "模型参数")
probe = probe_model()
check(isinstance(probe, dict) and "online" in probe, "模型探测结构")
print(f"stage2: {n} assertions passed | model online={probe['online']}")
