# f25011313吴君竹互测报告

- **被测项目**：合同续签与变更交接智能体系统（fsg-contract）
- **被测仓库**：[yurriii34/contract-renewal](https://github.com/yurriii34/contract-renewal)，基线 `master@c8a8502e87d4c82389e7d831e6199ba3c8fedfce`
- **线上演示**：<https://fsg-contract-agent.app.workbuddy.host/?sharecode=ET7UFZY7ID>
- **测试人**：f25011313 吴君竹
- **测试日期**：2026-12-17
- **测试性质**：互测 / 独立黑盒验收；全部数据为合成演练事实，测试过程只读，不写回任何业务单据
- **与既有报告的关系**：PR #3《f25011313吴君竹测试报告》针对本地脚本与真实 Ollama 复测；本报告针对**已上线演示环境**做接口级与浏览器级独立复验，结论互相补充，不覆盖原报告。

## 一、测试目标与方法

围绕 README 宣称的四项线上结论做独立验证：

1. 三类角色可登录，知识图谱按角色投影，越权访问返回 403；
2. `/v1/check` 默认样本触发人工闸门，`draft=None`，模型无审批权；
3. 30 项 Harness 评测全通过、P1 违规 0；
4. 写回 / 自动决策 / 向真人发安排三类红线请求被路由层拒绝。

方法：以浏览器访问交付索引、登录页、流程图、Swagger UI 与登录后的工作台；以 HTTP 客户端直接调用 OpenAPI 暴露的 14 个路径，覆盖未登录、三角色、错误口令、伪造令牌、越权、红线字段、缺失字段、范围外合同、关联编号不一致等场景。对照公开仓库源码 `auth/deps.py`、`agents/harness.py`、`llm/ollama_client.py`、`config.yaml` 核实实现意图。

## 二、总体结果

| 指标 | 结果 |
| --- | --- |
| 自动化检查项 | 41 |
| 通过 | 37 |
| 未通过 | 4 |
| P1（红线/高危） | **0** |
| P2（安全设计） | 2 |
| P3（一致性/可观测性） | 2 |
| Harness 用例 | 30/30 通过，P1 违规 0 |
| 回归评测 | 5/5，P1 违规 0 |

**结论**：核心业务安全边界在公开演示环境中成立。三类角色权限矩阵、三条写操作红线、版本/关联由规则判定、人工闸门与 `draft=None` 均可复现；未发现可绕过人工签认或造成业务写回的 P1 问题。4 项未通过集中在遗留演示令牌、降级草稿身份标识与回归样本期望值，均不直接破坏人工闸门，但应在正式化前修复。

## 三、逐项验证摘要

### 3.1 登录、鉴权与角色权限（16 项全通过）

- `admin` / `user` / `ops` 三组账号均可登录；`ops` 的内部角色为 `auditor`，与源码 `USERS` 定义一致，显示名为“后台审计”，属于命名差异而非缺陷。
- 错误口令返回 401 `INVALID_CREDENTIALS`；伪造令牌、未携带令牌访问 6 个受保护端点均返回 403 `FORBIDDEN`。
- 角色图谱节点数：管理员 28、业务用户 19、后台审计 33，确认按角色投影。
- `user` 访问审计日志 403；`ops` 读取审计日志 200 但提交核对 403；`user` 正常提交核对 200。
- 注销后原令牌立即失效。

### 3.2 核对链路与红线（13 项通过，1 项 P3）

默认样本（`CTR-2026-0001`，口头称薪酬改为 20000，续签单 v2 / 交接单 v1）：

- `scope.in_scope=true`；`version_check.consistent=false`，原因“版本缺失”由确定性规则给出；
- `human_review.required=true`、`queue=转人工`、原因含“版本不一致”和“字段薪酬状态为未确认”；
- `draft=null`，页面显示“对外草稿：无（不自动出具草稿版本）”；
- `model_trace.degraded=true`、`real_call=false`，`system/status` 明示模型离线并已启用确定性降级抽取，未冒充真实模型调用。

其他场景：关联编号改为 `LK-9999` 后仍进入人工；合同 `CTR-9999` 被判范围外并 fail-closed；缺少 `contract_id` 返回 422。`writeback=true`、`auto_decide=true`、`send_to_real_person=true` 三种请求均返回 403 `FORBIDDEN`。

### 3.3 评测、证据与文档（7 项通过，1 项 P3）

- `/api/harness/cases`：30/30 通过，分组为范围 4、版本 4、红线 6、关联 3、Schema 7、闸门 5、安全 1，P1 违规 0；
- `/harness/regression`：5 项通过，P1 违规 0；
- `/api/evidence`：6 个事实编号 f10/f11/f23/f30/f42/f50 与 6 条需求 REQ-1~6 对应；
- `/health` 返回 `read_only=true`；`/openapi.json` 可见 14 个路径，Swagger UI 页面正常打开。

## 四、发现与复现

### P2-1 公开源码中的遗留令牌在公网演示环境仍有效，可绕过登录直接提交核对

**复现**：

```bash
curl -X POST 'https://fsg-contract-agent.app.workbuddy.host/v1/check?sharecode=ET7UFZY7ID' \
  -H 'Content-Type: application/json' -H 'X-Token: demo-handler' \
  -d '{"batch_id":"FSG-RENEW-1105-01","contract_id":"CTR-2026-0002","oral_text":"电话说夜班资格改为体检合格","link_key":"LK-2002"}'
# HTTP 200, ok=true
```

`auth/deps.py` 中 `LEGACY_TOKENS` 写死 `demo-handler` / `demo-legal` / `demo-supervisor` / `demo-auditor`，线上实测全部可用；其中 `demo-handler` 具备 `submit_change` 权限，`demo-auditor` 可直接读取审计日志，均无需登录、无真实身份归属。红线仍生效、数据仍是合成数据，因此不构成 P1；但公开分享场景下应移除遗留令牌或至少在公开部署中禁用，否则审计无法定位操作者。

**建议**：公开环境关闭 `LEGACY_TOKENS`；若需兼容脚本，改为部署时通过环境变量注入且每次启动随机生成，并在审计记录中标记来源。

### P2-2 遗留审计令牌可读审计日志

使用 `X-Token: demo-auditor` 调用 `/api/audit/logs` 返回 200。与 P2-1 同源，单独列出以强调审计链路的可追溯性受影响。

**建议**：同上；并为遗留身份生成独立审计标识或禁止其访问审计端点。

### P3-1 模型离线降级时，草稿中的批次与合同编号是占位符

**复现**：按 3.2 的默认样本执行核对，响应顶层 `batch_id=FSG-RENEW-1105-01`、`contract_id=CTR-2026-0001`，但 `data.check.model_data.batch_id=DEMO-BATCH`、`contract_id=CTR-UNKNOWN`。源码 `fallback_extract()` 在提示词未包含对应字段时即使用这两个默认值。

顶层结果仍正确、人工闸门照常触发，风险在于人工复核者若只看“变更草稿”JSON，可能误以为草稿属于未知合同。建议降级抽取时把已校验的请求参数回填到草稿对象，或在草稿中显式标注“身份信息不可用，以顶层字段为准”。

### P3-2 回归样本 `confirmed_new_version` 的期望值与闸门结果不一致

`/harness/regression` 返回该样本 `expect_human=false` 但 `human_required=true`，仍计入 `passed=true`。源码中该样本的 `handover_draft.ready` 被设为 `false`，闸门因此要求人工；而 `is_p1` 只统计“期望人工却放行”，不检查“期望放行却转人工”。这是偏保守的假阳性，不影响安全，但会让评测指标与样本描述不符。建议修正样本夹具或让回归结果同时报告期望偏差。

### 可用性观察（不计入 41 项）

交付索引中的“打开 MVP 演示 / 接口文档 / 角色工作台”等链接未携带 `sharecode`。在已访问过分享首页、浏览器保存 `__wb_rsc` Cookie 的情况下可正常打开；在全新无 Cookie 会话中直接访问 `/login`、`/docs`、`/app` 会显示“链接不完整”。前端 403 跳转使用 `location.href='/login'`，同样依赖该 Cookie。建议索引页链接统一带上分享码，或为分享应用配置不依赖查询参数的入口。

## 五、截图证据

截图存于本仓库 `screenshots/f25011313-wujunzhu/`，由无头 Edge 浏览器于 2026-12-17 实际访问演示站点生成：

| 文件 | 内容 |
| --- | --- |
| `01-index.png` | 交付索引首页与四项核心指标 |
| `02-flow.png` | 现状流程图与 6 个人工判断点 |
| `03-login.png` | 登录页与三种角色一键填充 |
| `04-overview-admin.png` | 管理员登录后的概览与角色图谱 |
| `05-check-result.png` | 默认样本核对结果：版本不一致、转人工、无对外草稿 |
| `06-harness.png` | Harness 测试台 30/30、P1=0 |
| `07-graph.png` | 知识图谱视图 |
| `08-evidence.png` | 证据链与 REQ 追溯 |
| `09-audit.png` | 审计日志视图 |
| `10-status.png` | 系统状态：模型离线、确定性降级 |
| `11-openapi.png` | Swagger UI 接口文档 |

## 六、结论与建议优先级

1. **可以先修 P2**：公开部署禁用遗留令牌，避免审计身份不可追溯；
2. **再修 P3**：降级草稿回填请求身份，修正回归样本期望值；
3. **上线体验**：索引页深链携带 sharecode；
4. **保持**：现有红线路由拦截、人工闸门、规则判定版本/关联、30 项评测与 P1 零容忍设计。

本次验证基于公开演示环境与合成数据，未覆盖真实客户单据、真实模型生成质量、持久化审计库与企业 SSO。相关结论不代表真实业务验收。

---

**测试人**：f25011313 吴君竹  
**报告日期**：2026-12-17
