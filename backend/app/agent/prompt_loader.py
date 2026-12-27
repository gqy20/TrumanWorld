from __future__ import annotations

import json
import re
from pathlib import Path

from app.scenario.run_snapshot import prompt_path

PLANNER_PROMPT_PATH = Path(__file__).with_name("prompts") / "planner.md"
REFLECTOR_PROMPT_PATH = Path(__file__).with_name("prompts") / "reflector.md"


class PromptLoader:
    """Loads prompt.md and prepares prompt text for runtime use."""

    def load(self, path: Path) -> str:
        return path.read_text(encoding="utf-8").strip()

    def render(self, base_prompt: str, context: dict[str, object] | None = None) -> str:
        if not context:
            return base_prompt

        lines = [base_prompt, "", "# 运行上下文", "```json", self._to_pretty_json(context), "```"]
        return "\n".join(lines)

    def render_decision_prompt(
        self,
        base_prompt: str,
        context: dict[str, object],
        allowed_actions: list[str],
    ) -> str:
        action_names = ", ".join(allowed_actions)
        embodied_action_lines = (
            [
                "- start_activity: 开始具身活动（payload.activity_type 必须来自 world.available_activities，并使用其 target_location_ids）",
                "- interrupt_activity: 中断当前具身活动（payload.reason 可说明原因）",
            ]
            if "start_activity" in allowed_actions
            else []
        )
        embodied_constraint_lines = (
            [
                "- 当 `action_type=start_activity` 时，必须在 payload 中提供 `activity_type`，并从 world.available_activities 选择有效活动和地点",
                "- 已说要做的事，条件具备时优先用 start_activity 执行，需前往时先移动；不要反复用台词替代行动。",
                "- world.recent_activity_completions 仅含本人近期已完成的活动及完成 Tick。计划、交谈、排队、开始或中断均不代表完成。无对应完成证据不可声称已做完或虚构产物，不要重复刚完成的活动。",
            ]
            if "start_activity" in allowed_actions
            else []
        )
        rule_proposal_lines = (
            [
                "- propose_rule: 提议一条有范围和期限的动态世界规则，只在重复冲突、持续风险或明确的集体需求出现时使用",
                "- propose_rule 的 payload 必须包含 template_id、parameters、scope、reason、risk_level、duration_ticks，可选 priority",
                "- 只能使用 location_shutdown、power_outage、action_restriction 三种 template_id，提案不会立即生效，会由导演自动审核",
                "- 如果 world_rules_summary 中同一 blocked_constraints 或 recent_rule_feedback 已重复出现，优先评估是否提出一条解决该问题的临时规则",
            ]
            if "propose_rule" in allowed_actions
            else []
        )
        lines = [
            base_prompt,
            "",
            "# 决策任务",
            "基于你的角色和上述对话历史，决定下一步动作。",
            "优先保持当前情境一致，不要因为不确定就默认选择 work 或 rest。",
            "不要把普通停留、等待、整理或在家活动表述成 `work`。",
            f"本场景允许的动作类型：{action_names}。",
            "",
            "## 上下文使用原则",
            "- 根据 world.daily_schedule 与 world.time_period 主动执行当前时段计划",
            "- 存在 world.pending_reply 时，若对方仍在附近且双方空闲，可回应；已有明确行动时优先行动，不要持续打断忙碌的对方",
            "- 存在 world.encounter_opportunity 时，只在人物关系和当前任务值得时与 other_agent_id 交谈；否则保持原任务",
            "- 使用 world.conversation_state 和 conversation_diagnostics 推进话题，避免重复",
            "- recent_events 按事件历史理解，只引入与当前决策相关的信息",
            "- 如果出现 rule_proposal_opportunity，先判断提案是否能解决重复制度问题；只有理由和模板匹配时才提出规则",
            "",
            "## 标准动作",
            "- move: 移动到指定地点（需提供 target_location_id，使用真实存在的地点 ID）",
            "- talk: 与附近的 agent 对话（需提供 target_agent_id 和 message，30-200 字自然发言）",
            "- work: 在当前地点工作（仅在合理工作场景中使用）",
            "- rest: 休息/等待/日常活动",
            *embodied_action_lines,
            *rule_proposal_lines,
            "",
            "# 输出约束",
            "- 只能返回一个 JSON 对象",
            "- 标准动作 JSON 仅可包含字段：`action_type`、`target_location_id`、`target_agent_id`、`message`、`payload`",
            "- `action_type` 只能使用本场景允许的动作，不得发明新动作类型",
            "- 当 `action_type=move` 时，只能使用运行上下文中真实存在的地点 ID，不要编造别名、英文变体或不存在的地点",
            "- 当 `action_type=talk` 时，必须提供 `target_agent_id` 与 `message`（30-200 字的自然发言；会在执行层映射为 speech 事件）",
            *embodied_constraint_lines,
            "- 选择最符合角色、日程和当前情境的低风险动作；仅在确实没有合理动作时返回 `rest`",
            "- **重要**：对话要延续之前的内容，不要重复已说过的话",
            "",
            "# 计划更新（可选）",
            "如果遇到以下情况，可以考虑更新今日计划：",
            "- 遇到了重要的人，想多交流",
            "- 突发世界事件（如停电、活动、广播）",
            "- 有意外的社交机会",
            "如果需要更新计划，在 JSON 中添加 `plan_update` 字段：",
            """```json
{
  "action_type": "talk",
  "target_agent_id": "bob",
  "message": "嗨 Bob!",
  "plan_update": {
    "reason": "遇到重要的人",
    "new_daytime": "和 Bob 聊天"
  }
}
```""",
            "",
            "# 动态决策上下文",
            *self._render_decision_context_hints(context),
            "",
            "# 运行上下文",
            "```json",
            self._to_pretty_json(context),
            "```",
        ]
        return "\n".join(lines)

    @staticmethod
    def _render_decision_context_hints(context: dict[str, object]) -> list[str]:
        world = context.get("world")
        if not isinstance(world, dict):
            return []

        lines: list[str] = []
        mental_state = world.get("self_mental_state")
        if isinstance(mental_state, dict):
            lines.extend(
                [
                    "# 当前心理状态",
                    "你的内部情绪状态影响行为倾向，参考它做选择，但不要在回复文本中播报数值。",
                ]
            )
            lines.append(f"- 心情倾向: {mental_state.get('mood_label', 'neutral')}")
            dominant = mental_state.get("dominant_emotion")
            if isinstance(dominant, str) and dominant:
                lines.append(f"- 主导情绪: {dominant}")
            valence = mental_state.get("valence")
            if isinstance(valence, int | float):
                lines.append(f"- 情绪效价: {valence}")
            arousal = mental_state.get("arousal")
            if isinstance(arousal, int | float):
                lines.append(f"- 唤醒度: {arousal}")
            last_change = mental_state.get("last_change")
            if isinstance(last_change, dict) and last_change.get("reason"):
                lines.append(
                    f"- 最近情绪变化: tick {last_change.get('tick', '?')} 的 {last_change['reason']}"
                )
            dominant_need = mental_state.get("dominant_need")
            if isinstance(dominant_need, str) and dominant_need:
                need_line = f"- 最迫切需求: {dominant_need}"
                satisfaction = mental_state.get("dominant_need_satisfaction")
                if isinstance(satisfaction, int | float):
                    need_line += f"（满足度 {satisfaction}）"
                if mental_state.get("need_pressure"):
                    need_line += "，已匮乏；能满足该需求的行动对你更有吸引力"
                lines.append(need_line)
            lines.append("")

        market_summary = world.get("market_summary")
        if isinstance(market_summary, dict):
            lines.extend(
                [
                    "# 市场",
                    "资产可以挂牌出售或购买；价格由居民自主设定，你的现金有限，交易前先核对余额。",
                ]
            )
            my_cash = market_summary.get("my_cash")
            if isinstance(my_cash, int | float):
                lines.append(f"- 你的现金: {my_cash}")
            my_assets = market_summary.get("my_assets")
            if isinstance(my_assets, list) and my_assets:
                owned = ", ".join(
                    f"{item.get('name')}({item.get('kind')})"
                    for item in my_assets[:5]
                    if isinstance(item, dict)
                )
                lines.append(f"- 你的资产: {owned}")
            open_listings = market_summary.get("open_listings")
            if isinstance(open_listings, list) and open_listings:
                lines.append(f"- 当前在售 {len(open_listings)} 项:")
                for item in open_listings[:3]:
                    if isinstance(item, dict):
                        label = item.get("asset_name") or item.get("asset_kind") or "资产"
                        lines.append(
                            f"  - {label}: {item.get('asking_price')} (卖方 {item.get('seller_agent_id')}, 挂牌 {item.get('listing_id')})"
                        )
            recent_sales = market_summary.get("recent_sales")
            if isinstance(recent_sales, list) and recent_sales:
                sales = "; ".join(
                    f"{item.get('asset_name') or item.get('asset_kind')} 成交 {item.get('price')}"
                    for item in recent_sales[:3]
                    if isinstance(item, dict)
                )
                lines.append(f"- 近期成交: {sales}")
            lines.append("")

        pending_reply = world.get("pending_reply")
        if isinstance(pending_reply, dict):
            lines.extend(
                [
                    "# 待回应对话",
                    "有人刚刚直接对你说话。如果对方还在附近，优先延续这段对话。",
                    f"- 发言人: {pending_reply.get('from_agent_name', '对方')}",
                    f"- 优先级: {pending_reply.get('priority', 'medium')}",
                ]
            )
            message = pending_reply.get("message")
            if isinstance(message, str) and message:
                lines.append(f'- 对方刚才说: "{message}"')
            lines.append("")

        encounter = world.get("encounter_opportunity")
        if isinstance(encounter, dict):
            lines.extend(
                [
                    "# 偶遇判断",
                    "后端空间系统确认你刚刚遇到另一位角色。只有这一次决策会唤醒你判断是否回应。",
                    f"- 对方 ID: {encounter.get('other_agent_id', '未知')}",
                    f"- 距离: {encounter.get('distance_meters', '未知')} 米",
                    "- 想回应时返回 talk 并把对方 ID 作为 target_agent_id；不回应时返回原本会做的动作。",
                    "",
                ]
            )

        diagnostics = world.get("conversation_diagnostics")
        if isinstance(diagnostics, dict):
            lines.extend(["# 当前对话判断线索", "用这些线索推进话题，不要机械重复上一句。"])
            fields = (
                ("conversation_focus", "当前话题"),
                ("other_party_latest_new_info", "对方上一轮新增信息"),
                ("other_party_latest_intent", "对方最近意图"),
                ("conversation_phase", "当前阶段"),
                ("unresolved_item", "仍待处理的问题"),
            )
            for key, label in fields:
                value = diagnostics.get(key)
                if isinstance(value, str) and value:
                    lines.append(f"- {label}: {value}")
            repetition = diagnostics.get("self_recent_repetition")
            if isinstance(repetition, dict) and repetition.get("is_repeating") is True:
                repeat_type = repetition.get("type") or "表达"
                repeat_span = repetition.get("repeat_span")
                suffix = f"（连续 {repeat_span} 轮）" if isinstance(repeat_span, int) else ""
                lines.append(f"- 你最近可能在重复: {repeat_type}{suffix}")

        return lines

    def _format_event(self, evt: dict[str, object]) -> str:
        """格式化单个事件为可读文本"""
        event_type = evt.get("event_type", "unknown")
        actor_name = evt.get("actor_name", "某人")
        target_name = evt.get("target_name", "")
        tick_no = evt.get("tick_no", "?")

        if event_type in {"talk", "speech"}:
            message = evt.get("message", "...")
            if target_name:
                return f'[Tick {tick_no}] {actor_name} → {target_name}: "{message}"'
            return f'[Tick {tick_no}] {actor_name}: "{message}"'
        elif event_type == "listen":
            if target_name:
                return f"[Tick {tick_no}] {actor_name} 正在听 {target_name} 说话"
            return f"[Tick {tick_no}] {actor_name} 正在倾听"
        elif event_type == "conversation_started":
            if target_name:
                return f"[Tick {tick_no}] {actor_name} 与 {target_name} 开始了一段对话"
            return f"[Tick {tick_no}] {actor_name} 开始了一段对话"
        elif event_type == "conversation_joined":
            if target_name:
                return f"[Tick {tick_no}] {actor_name} 加入了 {target_name} 主导的对话"
            return f"[Tick {tick_no}] {actor_name} 加入了一段对话"
        elif event_type == "move":
            location = evt.get("location_name", "某地")
            return f"[Tick {tick_no}] {actor_name} 移动到了 {location}"
        elif event_type == "work":
            return f"[Tick {tick_no}] {actor_name} 正在工作"
        elif event_type == "rest":
            return f"[Tick {tick_no}] {actor_name} 正在休息"
        else:
            return f"[Tick {tick_no}] {actor_name} 执行了 {event_type}"

    def render_planner_prompt(self, agent_name: str, context: dict[str, object]) -> str:
        """Render the daily planning prompt for a given agent."""
        base = prompt_path(PLANNER_PROMPT_PATH).read_text(encoding="utf-8").strip()
        base = base.replace("{agent_name}", agent_name)
        lines = [base, ""]

        # 如果有昨日计划执行情况，单独展示
        yesterday_execution = context.get("yesterday_plan_execution")
        if yesterday_execution:
            lines.extend(
                [
                    "# 昨日计划执行情况",
                    yesterday_execution,
                    "",
                ]
            )

        # 近期记忆
        recent_memories = context.get("recent_memories", [])
        if recent_memories:
            lines.extend(
                [
                    "# 近期记忆",
                    "以下是你近期记得的一些事情：",
                    "",
                ]
            )
            for mem in recent_memories[-3:]:  # 只显示最近3条
                content = mem.get("content", "")[:100]
                if content:
                    lines.append(f"- {content}")
            lines.append("")

        lines.extend(
            [
                "# 运行上下文",
                "```json",
                self._to_pretty_json(context),
                "```",
            ]
        )
        return "\n".join(lines)

    def render_reflector_prompt(
        self,
        agent_name: str,
        context: dict[str, object],
        daily_events: list[dict[str, object]],
    ) -> str:
        """Render the daily reflection prompt for a given agent."""
        base = prompt_path(REFLECTOR_PROMPT_PATH).read_text(encoding="utf-8").strip()
        base = base.replace("{agent_name}", agent_name)
        lines = [base, ""]
        if daily_events:
            lines.append("# 今日事件回顾")
            lines.append("以下是今天发生的事情：")
            lines.append("")
            for evt in daily_events:
                source = f"[event_id={evt['event_id']}] " if evt.get("event_id") else ""
                lines.append(source + self._format_event(evt))
            lines.append("")
        lines.extend(
            [
                "# 运行上下文",
                "```json",
                self._to_pretty_json(context),
                "```",
            ]
        )
        return "\n".join(lines)

    @staticmethod
    def extract_json_from_text(text: str) -> dict | None:
        """Extract the first JSON object from LLM text output."""
        text = text.strip()
        if text.startswith("```"):
            text = re.sub(r"^```json?\n?", "", text)
            text = re.sub(r"\n?```$", "", text)
        text = text.strip()
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            start = text.find("{")
            end = text.rfind("}")
            if start != -1 and end > start:
                try:
                    return json.loads(text[start : end + 1])
                except json.JSONDecodeError:
                    return None
        return None

    def _to_pretty_json(self, payload: dict[str, object]) -> str:
        return json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True, default=str)
