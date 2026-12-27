# 治理与经济 MVP 实施记录

2026-03-21 完成案件、限制和经济效果的首版实现。下表保留交付时的路径。后续账本与市场见[经济系统](../../product/FEATURE_ECONOMY.md)。

## 首版交付

| 模块 | 当时的实现 |
|---|---|

| governance_cases 模型 | `app/store/models.py::GovernanceCase` |
| governance_cases repository | `app/store/repositories.py::GovernanceCaseRepository` |
| governance_cases service | `app/sim/governance_case_service.py` |
| governance_restrictions 模型 | `app/store/models.py::GovernanceRestriction` |
| governance_restrictions repository | `app/store/repositories.py::GovernanceRestrictionRepository` |
| work_ban restriction 检查 | `app/sim/action_resolver.py` |
| agent_economic_state 模型 | `app/store/models.py::AgentEconomicState` |
| agent_economic_state repository | `app/store/repositories.py::AgentEconomicStateRepository` |
| EconomicStateService | `app/sim/economic_state_service.py` |
| economic_effect_logs 模型 | `app/store/models.py::EconomicEffectLog` |
| economic_effect_logs repository | `app/store/repositories.py::EconomicEffectLogRepository` |
| 经济效果日志集成 | `EconomicStateService` 集成日志记录 |
| tick 经济流程集成 | `app/sim/persistence.py::persist_tick_economic_state` |
| API: director cases | `GET /runs/{run_id}/director/cases` |
| API: director restrictions | `GET /runs/{run_id}/director/restrictions` |
| API: agent economic summary | `GET /runs/{run_id}/agents/{agent_id}/economic-summary` |

`persist_tick_economic_state` 已接入 tick。首版未覆盖前端集成。`location_ban` 和 `heightened_watch` 只保留为设计候选。

## 案件与限制

首版记录的归并窗口为 30 tick。现行[案件服务](../../../backend/app/sim/governance_case_service.py)传入 **50 tick**。[查询](../../../backend/app/store/repository_modules/governance.py)按立案时间筛选同一运行、居民和原因的未关闭案件。

`work_ban` 的结束 tick 默认为触发 tick 加 20。

- `block` 直接触发。
- `warn` 触发时需有关联案件，且 `case.record_count >= 2`。代码检查案件记录数，不要求两次警告连续出现。

## 原始设计范围

### `governance_cases`

把 `governance_records` 聚合成案件。

最小状态：

- `open`
- `warned`
- `restricted`
- `closed`

用途：

- 表达“这不是一次孤立事件，而是一个治理对象”
- 支撑后续升级、结案、director 查询

### `governance_restrictions`

表达治理后果。

第一阶段只做最小限制类型：

- `work_ban`
- `location_ban`
- `heightened_watch`

用途：

- `work_ban`：不能执行 `work`
- `location_ban`：不能进入某地点
- `heightened_watch`：提高后续 observation / intervention 强度

### `agent_economic_state`

表达最小生计状态。

建议字段：

- `cash`
- `employment_status`
- `food_security`
- `housing_security`
- `work_restriction_until_tick`

第一阶段不做：

- 市场价格
- 商品交易
- 房产系统
- 债务系统

### `economic_effect_logs`

只记录“生计为什么变化”，不做通用交易流水。

最小类型：

- `daily_work_income`
- `governance_work_loss`
- `manual_support`

## 最小数据模型

### `governance_cases`

建议字段：

- `id`
- `run_id`
- `agent_id`
- `status`
- `opened_tick`
- `last_updated_tick`
- `primary_reason`
- `severity`
- `record_count`
- `active_restriction_count`
- `metadata`

### `governance_restrictions`

建议字段：

- `id`
- `run_id`
- `agent_id`
- `case_id`
- `restriction_type`
- `status`
- `scope_type`
- `scope_value`
- `reason`
- `start_tick`
- `end_tick`
- `severity`
- `metadata`

说明：

- `scope_type` 例如 `location`、`action`、`world`
- `scope_value` 例如 `loc_cafe`、`work`

### `agent_economic_state`

建议字段：

- `agent_id`
- `run_id`
- `cash`
- `employment_status`
- `food_security`
- `housing_security`
- `work_restriction_until_tick`
- `last_income_tick`
- `metadata`

建议的最小状态值：

- `employment_status`: `stable / unstable / suspended`

### `economic_effect_logs`

建议字段：

- `id`
- `run_id`
- `agent_id`
- `case_id` nullable
- `tick_no`
- `effect_type`
- `cash_delta`
- `food_security_delta`
- `housing_security_delta`
- `employment_status_before`
- `employment_status_after`
- `reason`
- `metadata`

## 最小流程

### 治理流程

1. tick 产生 `governance_record`
2. 若结果是 `warn / block`，尝试归并进已有 case
3. 没有合适 case 就创建新 case
4. case 根据阈值生成 restriction
5. restriction 影响后续 action
6. case 进入 `warned` 或 `restricted`

### 经济流程

1. agent 正常工作时获得最小收入
2. 若存在 `work_ban`，则本 tick 无法工作
3. 无法工作会触发 `governance_work_loss`
4. 若持续失去工作机会，`food_security` 下降
5. 必要时把 `employment_status` 从 `stable` 降到 `unstable / suspended`

## 与现有系统的集成点

后端主要落点：

- `backend/app/store/models.py`
- `backend/app/store/repositories.py`
- `backend/alembic/versions/...`
- `backend/app/sim/persistence.py`
- `backend/app/scenario/runtime/governance_executor.py`

建议新增 service：

- `backend/app/sim/governance_case_service.py`
- `backend/app/sim/economic_state_service.py`

API 主要落点：

- `backend/app/api/routes/run_director.py`
- `backend/app/api/routes/agents.py`
- `backend/app/api/schemas/simulation.py`

前端主要落点：

- `frontend/components/world-health-director.tsx`
- `frontend/app/runs/[runId]/agents/[agentId]/page.tsx`
- `frontend/lib/api.ts`
- `frontend/lib/types.ts`

## 实施顺序

案件归并 → 限制记录 → 工作拦截 → 经济状态 → 效果日志 → 查询 API。

## 经济效果

- `daily_work_income` - 正常工作收入
- `governance_work_loss` - work_ban 导致无法工作
- `food_insecurity_decay` - 无收入导致的食物安全下降
- `food_security_recovery` - 持续有收入时食物安全缓慢恢复
