# SPDX-License-Identifier: MIT
"""端到端演示：真实调用本地 qwen2.5:0.5b，展示一次完整核对产出。

用法：先启动 Ollama 与 API 服务，再 python scripts/demo_e2e.py
本脚本只做只读核对，不写回任何单据、不向真人发安排。
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import set_runtime
from app.agents.harness import run_pipeline
from app.llm.ollama_client import probe_model

set_runtime("pilot", "contract_list", ["CTR-2026-0001", "CTR-2026-0002", "CTR-2026-0003"])

print("=== 模型状态 ===")
print(" ", probe_model())

contract = "续签单版本：v2\n岗位条件：门店店员\n薪酬结构：18000 元/月（脱敏）"
handover = "交接单版本：v1\n岗位条件：门店店员\n薪酬结构：15000 元/月（脱敏）"
oral = "电话里说薪酬改成 20000，岗位条件加夜班；续签单未回写，交接单还是旧版。"

result = run_pipeline("FSG-RENEW-1105-01", "CTR-2026-0001",
                      contract, handover, oral, "LK-2001")

print("\n=== 一、范围核对 ===")
print("  在试点范围：", result["scope"]["in_scope"], "|", result["scope"]["reason"])
print("\n=== 二、模型抽取的口头变更（草稿，非结论）===")
print("  调用说明：", result["check"]["model_reason"])
md = result["check"]["model_data"]
if md:
    for ch in md.get("changes", []):
        print("  - 字段:", ch.get("field"), "| 新值:", ch.get("new_value"),
              "| 状态:", ch.get("status"), "| 来源:", ch.get("source_ref"))
    print("  schema 合规：", result["check"]["schema_valid"])
else:
    print("  （模型不可用/输出为空，已转人工）")
print("\n=== 三、确定性规则复核（版本结论不交给模型）===")
print("  版本一致：", result["version_check"]["consistent"], "|", result["version_check"]["reason"])
print("  关联命中：", result["link_check"]["found"])
print("  检索证据：", [e["source"] for e in result["check"]["evidence"]])
print("\n=== 四、人工闸门 ===")
hr = result["human_review"]
print("  是否转人工：", hr["required"])
for r in hr["reasons"][:8]:
    print("   ·", r)
print("  可对外草稿：", result["draft"])
print("\n=== 五、结论 ===")
print("  系统把口头变更抽成草稿并检出版本不一致；因存在未确认项，")
print("  不自动生成交接、不写回续签单，转人工由业务负责人确认。")
print("  证据编号：", ",".join(result["evidence_ids"]))
