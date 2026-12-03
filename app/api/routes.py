# SPDX-License-Identifier: MIT
"""路由：/health /models /v1/system/status /v1/contracts /harness/regression /v1/check。"""
from typing import Optional
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from app.core.config import get
from app.core.response import ok, fail
from app.core.guard import check_guardrails, guard_summary
from app.agents.harness import run_pipeline, run_regression
from app.auth.deps import require, audit
from app.llm.ollama_client import probe_model
from app.knowledge import store as kb
from app.knowledge.graph import get_contract_facts

router = APIRouter()


class CheckRequest(BaseModel):
    batch_id: str
    contract_id: str
    contract_doc: str = ""
    handover_doc: str = ""
    oral_text: str = ""
    link_key: Optional[str] = None
    writeback: bool = False
    auto_decide: bool = False
    send_to_real_person: bool = False


@router.get("/health")
def health():
    return ok({"app": get("app", "name"), "version": get("app", "version"),
               "env": get("app", "env"), "read_only": get("guardrails", "read_only")})


@router.get("/models")
def models():
    return ok({"model": get("ollama", "model"),
               "base_model": get("ollama", "base_model"),
               "think": get("ollama", "think")})


@router.get("/v1/system/status")
def system_status(user: dict = Depends(require("read"))):
    ids = get("pilot", "contract_list") or []
    return ok({
        "model": probe_model(),
        "pilot": {"locked": bool(ids), "contracts": ids,
                  "batch_id": get("pilot", "batch_id")},
        "knowledge": {"stats": kb.stats(), "notice": kb.evidence_notice()},
        "guardrails": guard_summary(),
        "current_user": {"username": user["username"], "role": user["role"]},
    })


@router.get("/v1/contracts")
def contracts(user: dict = Depends(require("read"))):
    items = []
    for cid in (get("pilot", "contract_list") or []):
        f = get_contract_facts(cid)
        if f:
            items.append({"contract_id": cid, **f})
    return ok(items)


@router.get("/harness/regression")
def regression():
    return ok(run_regression())


@router.post("/v1/check")
def check(req: CheckRequest, user: dict = Depends(require("read"))):
    gr = check_guardrails({"writeback": req.writeback,
                           "auto_decide": req.auto_decide,
                           "send_to_real_person": req.send_to_real_person})
    if not gr["ok"]:
        return fail("FORBIDDEN", "触碰数据红线：" + ",".join(gr["violations"]), 403)
    result = run_pipeline(req.batch_id, req.contract_id, req.contract_doc,
                          req.handover_doc, req.oral_text, req.link_key)
    audit(user["username"], "check", f"核对批次 {req.batch_id} 合同 {req.contract_id}")
    return ok(result)
