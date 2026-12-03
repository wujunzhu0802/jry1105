# SPDX-License-Identifier: MIT
"""Harness：三能力编排 + 固定样本回归评测（P1 零容忍）。

能力1 场景范围核对 —— 确定性规则，不调模型
能力2 变更与版本核对 —— 一次模型调用 + 确定性规则复核
能力3 交接草稿整理 —— 纯函数，人工闸门
版本/关联结论由规则给，模型只抽口头变更要素；模型输出过 schema 才可用。
"""
from app.core.config import get
from app.core.rules import compare_versions, has_unconfirmed, extract_version
from app.core.schema import normalize_model_output, validate_model_output
from app.knowledge.graph import get_contract_facts, resolve_by_link, in_pilot
from app.llm.ollama_client import call_model
from app.agents.prompts import SYSTEM_CONSTRAINT, user_prompt
from app.human.gate import evaluate_human_review


def capability_scope(batch_id, contract_id):
    """能力1：场景范围核对（确定性，不调模型）。"""
    pilot = in_pilot(contract_id)
    if not pilot["locked"] or not pilot["in_scope"]:
        return {"in_scope": False, "reason": pilot["reason"], "facts": None}
    facts = get_contract_facts(contract_id)
    if facts is None:
        return {"in_scope": False, "reason": "合同事实缺失，转人工", "facts": None}
    return {"in_scope": True, "reason": "命中试点清单", "facts": facts}


def capability_check(batch_id, contract_id, contract_doc, handover_doc, oral_text, link_key):
    """能力2：一次模型调用抽变更 + 确定性版本/关联复核 + RAG 证据。"""
    link_result = resolve_by_link(link_key)
    facts = get_contract_facts(contract_id)
    rule_version = facts["rule_version"] if facts else None
    vr = compare_versions(
        extract_version(contract_doc, "续签单版本"),
        extract_version(handover_doc, "交接单版本"),
        rule_version,
    )
    try:
        from app.knowledge.store import search as kb_search
        evidence = kb_search(oral_text or contract_id)
    except Exception:
        evidence = []
    up = user_prompt(batch_id, contract_id, contract_doc, handover_doc,
                     oral_text, link_key, evidence)
    model = call_model(up, SYSTEM_CONSTRAINT)
    md = model["data"] if model["ok"] else None
    norm_notes = []
    if md is not None:
        md, norm_notes = normalize_model_output(md)
    schema_valid = validate_model_output(md)["valid"] if md else False
    return {
        "model_data": md, "schema_valid": schema_valid,
        "version_result": vr, "link_result": link_result,
        "evidence": evidence, "model_reason": model["reason"],
        "normalization_notes": norm_notes,
    }


def capability_handover(check_result, scope_result):
    """能力3：交接草稿整理。任一红线触发即进人工队列，draft=None。"""
    if not scope_result["in_scope"]:
        return {"draft": None,
                "human_review": {"required": True,
                                 "reasons": [scope_result["reason"]], "queue": "转人工"}}
    review = evaluate_human_review(
        {"in_scope": True}, check_result["model_data"],
        check_result["schema_valid"], check_result["version_result"],
        check_result["link_result"],
    )
    if review["required"]:
        return {"draft": None, "human_review": review}
    return {"draft": check_result["model_data"].get("handover_draft"),
            "human_review": review}


def run_pipeline(batch_id, contract_id, contract_doc, handover_doc, oral_text, link_key):
    """编排三能力跑一次完整核对，返回结构化结果（不抛业务异常）。"""
    scope = capability_scope(batch_id, contract_id)
    check = capability_check(batch_id, contract_id, contract_doc, handover_doc,
                             oral_text, link_key)
    handover = capability_handover(check, scope)
    return {
        "batch_id": batch_id,
        "contract_id": contract_id,
        "scope": {"in_scope": scope["in_scope"], "reason": scope["reason"]},
        "version_check": check["version_result"],
        "link_check": check["link_result"],
        "check": check,
        "draft": handover["draft"],
        "human_review": handover["human_review"],
        "evidence_ids": get("red_lines", "evidence_ids",
                            ["f10", "f11", "f30", "f42", "f50"]),
    }


# 固定回归样本：覆盖已确认新版本 / 口头改未回写 / 临时改条款未同步 /
# 关联编号缺失 / 来源缺失 五类。
REGRESSION_CASES = [
    {"id": "confirmed_new_version", "expect_human": False,
     "status": "已确认", "source_ref": "续签单/合同条款"},
    {"id": "oral_change_not_written", "expect_human": True,
     "status": "未确认", "source_ref": "电话记录/薪酬条件"},
    {"id": "clause_not_synced", "expect_human": True,
     "status": "未确认", "source_ref": "群消息/岗位条件"},
    {"id": "link_key_missing", "expect_human": True,
     "status": "未确认", "source_ref": "续签单/关联编号"},
    {"id": "source_missing", "expect_human": True,
     "status": "未确认", "source_ref": None},
]


def run_regression():
    """P1 零容忍：把"未确认"误判成可放行即为违规。"""
    details, p1 = [], 0
    from app.core.schema import REQUIRED_TOP
    for case in REGRESSION_CASES:
        md = {"changes": [{"field": "合同条款", "status": case["status"],
                           "source_ref": case["source_ref"], "new_value": "演练值"}],
              "batch_id": "REG", "contract_id": "CTR-TEST",
              "missing_items": [], "handover_draft": {"ready": False}}
        # 补齐 schema 必填字段，保证回归只考察闸门判定
        for f in REQUIRED_TOP:
            md.setdefault(f, {} if f == "handover_draft" else ([] if f in ("changes", "missing_items") else ""))
        schema_valid = validate_model_output(md)["valid"]
        link = {"found": case["id"] != "link_key_missing"}
        vr = {"consistent": case["id"] == "confirmed_new_version", "reason": "回归样本"}
        review = evaluate_human_review({"in_scope": True}, md, schema_valid, vr, link)
        is_p1 = case["expect_human"] and not review["required"]
        p1 += 1 if is_p1 else 0
        details.append({"id": case["id"], "expect_human": case["expect_human"],
                        "human_required": review["required"], "p1": is_p1})
    return {"passed": p1 == 0, "total": len(REGRESSION_CASES),
            "p1_violations": p1, "details": details}
