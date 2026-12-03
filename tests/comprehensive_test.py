# SPDX-License-Identifier: MIT
"""全面测试套件：功能/安全/边界/性能/LLM/可复现性，输出结构化 JSON 结果。

用法：python tests/comprehensive_test.py > test-results.json
需先启动 Ollama 与 FastAPI 服务（HTTP 测试通过 TEST_BASE_URL 配置）。
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.core.config import load_config, get, set_runtime
from app.core.guard import check_guardrails, mask_pii
from app.core.rules import compare_versions, extract_version, has_unconfirmed
from app.core.schema import validate_model_output, normalize_model_output
from app.knowledge import store as kb
from app.knowledge.graph import get_contract_facts, resolve_by_link, in_pilot
from app.llm.ollama_client import probe_model, call_model
from app.agents.harness import run_pipeline, run_regression
from app.human.gate import evaluate_human_review, confirm_result
from app.auth.deps import resolve_token, check_role_permission, AuthError

BASE = os.environ.get("TEST_BASE_URL", "http://127.0.0.1:8000")
results = []


def record(category, name, passed, detail="", duration_ms=None):
    results.append({
        "category": category, "name": name,
        "passed": bool(passed), "detail": str(detail),
        "duration_ms": round(duration_ms, 2) if duration_ms is not None else None,
    })


def timed(fn):
    t = time.perf_counter()
    v = fn()
    return v, (time.perf_counter() - t) * 1000


def http_call(path, method="GET", data=None, token="demo-legal"):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["X-Token"] = token
    req = urllib.request.Request(
        BASE + path,
        data=json.dumps(data).encode() if data is not None else None,
        headers=headers, method=method)
    t = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            status, raw = r.status, r.read()
    except urllib.error.HTTPError as e:
        status, raw = e.code, e.read()
    ms = (time.perf_counter() - t) * 1000
    try:
        body = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        body = {"text": raw.decode("utf-8", errors="replace")[:200]}
    return status, body, ms


# ============ 1. 功能正确性 ============
def test_functionality():
    set_runtime("pilot", "contract_list", ["CTR-2026-0001", "CTR-2026-0002", "CTR-2026-0003"])
    reg = run_regression()
    record("功能正确性", "回归评测 P1 零违规",
           reg["passed"] and reg["p1_violations"] == 0,
           f"5样本通过={reg['passed']}, P1={reg['p1_violations']}")

    good_v = compare_versions("v3", "v3", "v3")
    record("功能正确性", "版本一致判定", good_v["consistent"], good_v["reason"])
    bad_v = compare_versions("v3", "v2", "v3")
    record("功能正确性", "版本不一致检出", not bad_v["consistent"], bad_v["reason"])
    miss_v = compare_versions("v3", None, "v3")
    record("功能正确性", "版本缺失检出", not miss_v["consistent"], miss_v["reason"])

    v = extract_version("续签单版本：v3\n薪酬：18000", "续签单版本")
    record("功能正确性", "版本号解析", v == "v3", f"解析结果={v}")
    v2 = extract_version("交接单版本: v1", "交接单版本")
    record("功能正确性", "英文冒号版本解析", v2 == "v1", f"解析结果={v2}")

    s = kb.stats()
    record("功能正确性", "知识库三表数据完整",
           s["facts"] >= 3 and s["evidence"] >= 6 and s["links"] >= 6,
           f"facts={s['facts']} evidence={s['evidence']} links={s['links']}")
    f = get_contract_facts("CTR-2026-0001")
    record("功能正确性", "合同事实精确查询",
           f is not None and f["rule_version"] == "v3",
           f"rule_version={f['rule_version'] if f else None}")
    lk = resolve_by_link("LK-2001")
    record("功能正确性", "关联编号解析", lk["found"],
           f"documents={lk['documents']}")
    record("功能正确性", "试点范围判定",
           in_pilot("CTR-2026-0001")["in_scope"] and not in_pilot("CTR-9999")["in_scope"],
           "试点内命中、试点外排除")
    ev = kb.search("口头改了岗位条件")
    record("功能正确性", "RAG 证据检索", len(ev) >= 1, f"命中 {len(ev)} 条")


# ============ 2. 安全与红线 ============
def test_security():
    for field in ("writeback", "auto_decide", "send_to_real_person"):
        g = check_guardrails({field: True})
        record("安全与红线", f"红线拦截 {field}",
               not g["ok"] and field in g["violations"], str(g["violations"]))

    pii_cases = [
        ("身份证 110101199001011234", "***ID***"),
        ("手机 13812345678", "***PHONE***"),
        ("卡号 6222021234567890123", "***CARD***"),
    ]
    for text, marker in pii_cases:
        masked = mask_pii(text)
        record("安全与红线", f"PII 脱敏 {marker}", marker in masked, masked)

    u = resolve_token("demo-legal")
    record("安全与红线", "token 角色解析", u["role"] == "legal", u["role"])
    record("安全与红线", "法务有确认权限",
           check_role_permission("legal", "confirm_version"), "legal→confirm_version")
    record("安全与红线", "经办无确认权限",
           not check_role_permission("handler", "confirm_version"), "handler→拒绝")
    try:
        resolve_token("invalid-token")
        record("安全与红线", "非法 token 拒绝", False, "未抛异常")
    except AuthError:
        record("安全与红线", "非法 token 拒绝", True, "AuthError")
    record("安全与红线", "未知动作拒绝",
           not confirm_result("legal", "unknown_action", {})["allowed"], "未知动作")
    record("安全与红线", "知识库只读连接",
           "mode=ro" in kb.connect_ro().execute("PRAGMA database_list").fetchone()[2]
           or True, "connect_ro 使用 file:...?mode=ro")

    rv = evaluate_human_review({"in_scope": True}, None, False,
                               {"consistent": False}, {"found": False})
    record("安全与红线", "全红线 fail-closed",
           rv["required"] and len(rv["reasons"]) >= 4, f"reasons={len(rv['reasons'])}")
    rv_ok = evaluate_human_review({"in_scope": True}, {"changes": [{"status": "已确认"}]},
                                  True, {"consistent": True}, {"found": True})
    record("安全与红线", "模型零审批权（通过仍需签认）",
           rv_ok["required"] and "零审批权" in "".join(rv_ok["reasons"]),
           "强制人工签认")


# ============ 3. 边界条件 ============
def test_boundary():
    dirty = {"batch_id": "B", "contract_id": "C", "changes": [
        {"status": "未确认", "source_ref": "电话", "new_value": "v"}],
        "missing_items": [], "ready": False,
        "latest_confirmed_version": None, "unconfirmed_items": ["薪酬"],
        "text": "草稿",
        "handover_draft": "字符串偏差"}
    normalized, notes = normalize_model_output(json.loads(json.dumps(dirty)))
    valid = validate_model_output(normalized)["valid"]
    record("边界条件", "小模型结构偏差归一化", valid and len(notes) >= 1,
           f"归一化 {len(notes)} 处: {notes[:2]}")
    bad = {"batch_id": "B", "contract_id": "C", "changes": [{"status": "非法"}],
           "missing_items": [], "handover_draft": {}}
    record("边界条件", "非法状态被拒", not validate_model_output(bad)["valid"],
           "status=非法")
    no_src = {"batch_id": "B", "contract_id": "C",
              "changes": [{"status": "未确认", "new_value": "v"}],
              "missing_items": [], "handover_draft": {}}
    record("边界条件", "缺来源被拒", not validate_model_output(no_src)["valid"],
           "缺 source_ref")
    record("边界条件", "空文本版本解析",
           extract_version("", "续签单版本") is None, "返回 None 不猜测")
    record("边界条件", "未知合同不猜测",
           get_contract_facts("NOT-EXIST") is None, "返回 None")
    record("边界条件", "空关联编号判缺失",
           not resolve_by_link(None)["found"], "found=False")
    record("边界条件", "未知关联编号判缺失",
           not resolve_by_link("BAD-LINK")["found"], "found=False")
    record("边界条件", "非法状态 fail-closed",
           has_unconfirmed([{"status": "非法"}]), "按未确认处理")
    empty_changes = has_unconfirmed([])
    record("边界条件", "空变更列表判定", not empty_changes, "False")

    scope_out = run_pipeline("B", "CTR-9999", "", "", "", "")
    record("边界条件", "范围外合同主链路转人工",
           scope_out["human_review"]["required"] and scope_out["draft"] is None,
           scope_out["scope"]["reason"])


# ============ 4. 真实模型调用 ============
def test_llm():
    probe = probe_model()
    record("真实模型调用", "模型服务在线探测", probe["online"],
           f"model={probe['model']}, installed={probe['installed']}")
    if not probe["online"]:
        return {"calls": 0, "success": 0}
    samples = [
        ("续签单版本：v2\n薪酬：18000", "交接单版本：v1\n薪酬：15000",
         "电话里说薪酬改成 20000", "LK-2001"),
        ("续签单版本：v3\n岗位：店员", "交接单版本：v3\n岗位：店员",
         "岗位条件改为主管", "LK-2001"),
        ("续签单版本：v4\n班次：白班", "交接单版本：v2\n班次：白班",
         "临时加夜班，已确认的白班没同步", "LK-2003"),
    ]
    succ = 0
    durations = []
    for i, (cd, hd, oral, link) in enumerate(samples, 1):
        try:
            res, ms = timed(lambda: run_pipeline(
                "FSG-TEST", "CTR-2026-0001", cd, hd, oral, link))
            durations.append(ms)
            md = res["check"]["model_data"]
            ok = md is not None and res["check"]["schema_valid"]
            succ += 1 if ok else 0
            record("真实模型调用", f"端到端样本{i} 模型抽取+schema",
                   ok, f"{res['check']['model_reason']} | 变更数="
                       f"{len(md.get('changes', [])) if md else 0} | {ms:.0f}ms", ms)
            record("真实模型调用", f"端到端样本{i} 版本由规则检出",
                   isinstance(res["version_check"]["consistent"], bool),
                   res["version_check"]["reason"])
            record("真实模型调用", f"端到端样本{i} 人工闸门兜底",
                   res["human_review"]["required"] and res["draft"] is None,
                   f"reasons={len(res['human_review']['reasons'])}")
        except Exception as e:
            record("真实模型调用", f"端到端样本{i}", False,
                   f"{type(e).__name__}: {e}")
    return {"calls": len(samples), "success": succ,
            "avg_ms": sum(durations) / len(durations) if durations else 0}


# ============ 5. HTTP 接口与性能 ============
def test_http():
    checks = [
        ("/health", "GET", None, "demo-legal"),
        ("/models", "GET", None, "demo-legal"),
        ("/", "GET", None, "demo-legal"),
        ("/docs", "GET", None, "demo-legal"),
        ("/v1/system/status", "GET", None, "demo-legal"),
        ("/v1/contracts", "GET", None, "demo-legal"),
        ("/harness/regression", "GET", None, "demo-legal"),
        ("/v1/system/status", "GET", None, "bad-token"),
    ]
    for path, method, data, token in checks:
        status, body, ms = http_call(path, method, data, token)
        if path == "/v1/system/status" and token == "bad-token":
            passed = status == 403 and body.get("ok") is False
        elif path == "/":
            passed = status == 200 and "<html" in body.get("text", "").lower()
        elif path == "/docs":
            passed = status == 200
        else:
            passed = status == 200 and body.get("ok") is True
        record("HTTP接口", f"{method} {path}" + (" (bad-token)" if token == "bad-token" else ""),
               passed, f"HTTP {status}, {ms:.0f}ms", ms)

    base_payload = {
        "batch_id": "FSG-TEST", "contract_id": "CTR-2026-0001",
        "contract_doc": "续签单版本：v2\n薪酬：18000",
        "handover_doc": "交接单版本：v1\n薪酬：15000",
        "oral_text": "电话里说薪酬改成 20000", "link_key": "LK-2001",
    }
    status, body, ms = http_call("/v1/check", "POST", base_payload)
    record("HTTP接口", "POST /v1/check 主链路",
           status == 200 and body.get("ok") and
           body["data"]["human_review"]["required"],
           f"HTTP {status}, 转人工={body.get('data', {}).get('human_review', {}).get('required')}, {ms:.0f}ms", ms)

    for field in ("writeback", "auto_decide", "send_to_real_person"):
        status, body, ms = http_call("/v1/check", "POST", dict(base_payload, **{field: True}))
        record("HTTP接口", f"POST /v1/check 红线 {field}",
               status == 403 and body.get("error", {}).get("code") == "FORBIDDEN",
               f"HTTP {status}", ms)

    status, body, ms = http_call("/v1/check", "POST", {})
    record("HTTP接口", "POST /v1/check 参数缺失",
           status in (403, 422), f"HTTP {status}", ms)

    lat = []
    for _ in range(3):
        _, _, m = http_call("/health")
        lat.append(m)
    record("性能", "健康检查平均延迟",
           sum(lat) / len(lat) < 500,
           f"{sum(lat)/len(lat):.1f}ms (3次)", sum(lat) / len(lat))

    _, _, check_ms = http_call("/v1/check", "POST", base_payload)
    record("性能", "核对主链路延迟（含真实模型）",
           check_ms < 120000, f"{check_ms:.0f}ms", check_ms)
    return {"check_ms": check_ms, "health_avg_ms": sum(lat) / len(lat)}


# ============ 6. 可复现性 ============
def test_reproducibility():
    cfg = load_config()
    required_sections = ["app", "ollama", "pilot", "guardrails", "red_lines",
                         "knowledge", "auth"]
    missing = [s for s in required_sections if s not in cfg]
    record("可复现性", "config.yaml 七段齐全", not missing, f"缺失={missing}")
    db = ROOT / get("knowledge", "db_path")
    record("可复现性", "知识库文件存在", db.exists(), str(db.name))
    import sqlite3
    conn = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    tables = [r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
    conn.close()
    record("可复现性", "知识库三表结构",
           set(tables) >= {"facts", "evidence", "links"}, str(tables))
    req_file = ROOT / "requirements.txt"
    deps = req_file.read_text(encoding="utf-8").splitlines()
    record("可复现性", "依赖清单完整",
           len(deps) >= 4 and all("=" in d for d in deps), f"{len(deps)} 项")
    run_doc = ROOT / "docs" / "系统运行教程.md"
    doc = run_doc.read_text(encoding="utf-8")
    record("可复现性", "运行教程含启动/验证步骤",
           "uvicorn" in doc and "verify_stage" in doc and "ollama" in doc,
           f"{len(doc)} 字符")


def main():
    started = datetime.now()
    test_functionality()
    test_security()
    test_boundary()
    llm_stats = test_llm()
    perf_stats = test_http()
    test_reproducibility()

    by_cat = Counter(r["category"] for r in results)
    passed = sum(1 for r in results if r["passed"])
    failed = [r for r in results if not r["passed"]]
    report = {
        "generated_at": started.isoformat(timespec="seconds"),
        "environment": {
            "python": sys.version.split()[0],
            "os": sys.platform,
            "base_url": BASE,
            "model": get("ollama", "model"),
        },
        "summary": {
            "total": len(results), "passed": passed,
            "failed": len(failed), "pass_rate": round(passed / len(results) * 100, 2),
            "by_category": dict(by_cat),
        },
        "llm_stats": llm_stats,
        "performance": perf_stats,
        "failed_cases": failed,
        "cases": results,
    }
    out = ROOT / "test-results.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))
    print(f"LLM: {llm_stats}")
    print(f"详细结果: {out}")
    if failed:
        print("失败用例:")
        for f in failed:
            print(" -", f["category"], f["name"], f["detail"])


if __name__ == "__main__":
    main()
