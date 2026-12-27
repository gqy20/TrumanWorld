# 居民心智模型

## 1. 已实现的状态

- [情绪](../../product/FEATURE_MENTAL_STATE.md)根据事件和时间更新，日界反思提供 `mood`，记忆保留 `emotional_valence`。
- [需求](../../product/FEATURE_NEEDS.md)按较慢的节奏衰减，从经济事实读取调节量。两层都写入 `Agent.status.mental_state`。

## 2. 模型边界

以下结构来自 2026-03-21 的设计。字段与更新规则以对应专题为准。第三层 `CognitionState` 描述议题态度，实际信念和证据链见[居民架构](../AGENT_WORLD_ARCHITECTURE.md)。

## 3. 三层心智结构

### 3.1 架构总览

```
┌─────────────────────────────────────────────────────────────┐
│                    Mental State三层结构                         │
├─────────────────────────────────────────────────────────────┤
│                                                              │
│  ┌─────────────────────────────────────────────────────┐   │
│  │                    情感层 (Emotions)                    │   │
│  │   即时情绪反应，受事件触发，快速变化                      │   │
│  └─────────────────────────────────────────────────────┘   │
│                           ↓                                  │
│  ┌─────────────────────────────────────────────────────┐   │
│  │                    需求层 (Needs)                      │   │
│  │   马斯洛需求层次，满足度动态变化，较慢变化                │   │
│  └─────────────────────────────────────────────────────┘   │
│                           ↓                                  │
│  ┌─────────────────────────────────────────────────────┐   │
│  │                    认知层 (Cognition)                  │   │
│  │   社会态度、信念、价值观，长期稳定但可缓慢演化             │   │
│  └─────────────────────────────────────────────────────┘   │
│                           ↓                                  │
│  ┌─────────────────────────────────────────────────────┐   │
│  │                    人格层 (Personality)                │   │
│  │   静态人格特质，影响心智响应模式（已有）                  │   │
│  └─────────────────────────────────────────────────────┘   │
│                                                              │
└─────────────────────────────────────────────────────────────┘
```

### 3.2 情感层 (EmotionalState)

#### 3.2.1 数据结构

```python
class EmotionalState:
    # 维度模型
    valence: float        # [-1, 1] 效价：正面 vs 负面
    arousal: float       # [0, 1] 唤醒度：平静 vs 激活
    dominance: float     # [0, 1] 主控感：被支配 vs 主控

    # 基础情绪（Russell 环形模型）
    joy: float           # 快乐
    sadness: float       # 悲伤
    anger: float        # 愤怒
    fear: float         # 恐惧
    surprise: float     # 惊讶
    disgust: float      # 厌恶

    # 复合情绪
    anxiety: float      # 焦虑（fear + uncertainty）
    excitement: float   # 兴奋（joy + high_arousal）
    contentment: float  # 满足（joy + low_arousal）
    frustration: float  # 挫败（anger + helplessness）

    def get_dominant_emotion(self) -> str:
        """返回当前最强的情绪"""
        ...

    def decay(self, dt: float) -> None:
        """情绪随时间自然衰减"""
        ...
```

#### 3.2.2 情感更新规则

| 触发条件 | 情感变化 |
|---------|---------|
| 社交成功 | joy ↑, anxiety ↓ |
| 社交被拒 | sadness ↑, frustration ↑ |
| 被警告/拦截 | fear ↑, anxiety ↑ |
| 帮助他人 | joy ↑, contentment ↑ |
| 遇到危险 | fear ↑, anger ↑（如果愤怒主导） |
| 经历熟悉 Routine | contentment ↑（小幅） |

#### 3.2.3 情感对行为的影响

| 情感状态 | 行为倾向 |
|---------|---------|
| 高 joy | 更愿意社交、尝试新事物 |
| 高 sadness | 回避社交、偏好独处 |
| 高 anger | 激进行为增加、风险偏好上升 |
| 高 fear | 回避风险、寻求安全 |
| 高 anxiety | 犹豫增加、决策变慢 |

### 3.3 需求层 (NeedState)

#### 3.3.1 数据结构

```python
class NeedState:
    """马斯洛需求层次（简化版）"""

    # 底层需求（高优先级）
    physiological: float    # [0, 1] 生理需求（饥饿、口渴、健康）
    safety: float        # [0, 1] 安全需求（稳定、免受威胁）

    # 中层需求
    belonging: float       # [0, 1] 社交需求（友谊、亲密）
    esteem: float         # [0, 1] 尊重需求（成就、尊重）

    # 高层需求（低优先级）
    self_actualization: float  # [0, 1] 自我实现（创造力、意义）

    def get_dominant_need(self) -> str:
        """返回当前最迫切的需求名称"""
        ...

    def get_satisfaction_level(self, need: str) -> float:
        """返回某需求的满足程度"""
        ...

    def update_from_event(self, event: Event) -> None:
        """根据事件更新需求满足度"""
        ...
```

#### 3.3.2 需求与行为的映射

| 需求状态 | 驱动的行为 |
|---------|-----------|
| physiological ↓ | 寻找食物/餐厅、回家 |
| safety ↓ | 回避危险区域、寻求安全地点 |
| belonging ↓ | 主动找人聊天、参与社交 |
| esteem ↓ | 寻求表现机会、追求成就 |
| self_actualization ↓ | 探索新活动、创造性表达 |

#### 3.3.3 需求更新规则

| 事件 | 需求变化 |
|-----|---------|
| 吃饭/休息 | physiological ↑ |
| 睡眠恢复 | physiological ↑, safety ↑ |
| 社交成功 | belonging ↑ |
| 被尊重/赞扬 | esteem ↑ |
| 工作成就 | esteem ↑ |
| 创造性活动 | self_actualization ↑ |
| 长时间无社交 | belonging ↓ |
| 遭遇危险/冲突 | safety ↓, esteem ↓ |

### 3.4 认知层 (CognitionState)

#### 3.4.1 数据结构

```python
class CognitionState:
    """认知状态：信念、态度、价值观"""

    # 社会议题态度
    # 值域 [0, 1]，0.5 表示中立
    # < 0.5 偏向负面，> 0.5 偏向正面
    attitudes: dict[str, float]  # {
    #     "gun_control": 0.3,    # 反对枪支管控
    #     "ubi": 0.7,            # 支持UBI
    # }

    # 对特定群体的态度（偏见/刻板印象）
    # 值域 [-1, 1]，负数表示负面态度
    group_attitudes: dict[str, float]  # {
    #     "neighbors": 0.2,
    #     "authority": -0.3,
    # }

    # 对政府的信任度
    # 值域 [0, 1]
    government_trust: float

    # 信息茧房暴露度
    # 值域 [0, 1]，越高表示越只接触同质信息
    echo_chamber_exposure: float

    # 开放性（对新信息的接受度）
    # 值域 [0, 1]
    openness_to_new_ideas: float

    def update_attitude(self, topic: str, exposure: float, perspective: float) -> None:
        """更新议题态度

        Args:
            topic: 议题名称
            exposure: 信息暴露度 [0, 1]
            perspective: 信息立场 [0, 1]，0.5=中立，<0.5=负面，>0.5=正面
        """
        ...

    def calculate_persuasion(self, message_stance: float) -> float:
        """计算态度被说服的程度"""
        ...
```

#### 3.4.2 认知对行为的影响

| 认知状态 | 行为倾向 |
|---------|---------|
| 高 government_trust | 更服从规则、对政策响应更积极 |
| 低 openness_to_new_ideas | 更坚持己见、不易被说服 |
| 高 echo_chamber_exposure | 观点更极化、社交更同质 |
| 负面 group_attitude | 对特定群体更冷漠或敌意 |

#### 3.4.3 认知更新规则

| 触发条件 | 认知变化 |
|---------|---------|
| 接触异质观点 | openness_to_new_ideas ↑, echo_chamber_exposure ↓ |
| 持续接触同质观点 | echo_chamber_exposure ↑ |
| 政策有效体验 | government_trust ↑ |
| 政策负面体验 | government_trust ↓ |
| 成功说服他人 | esteem ↑（间接） |
| 被他人说服 | openness_to_new_ideas ↑（间接） |

## 4. 与现有组件的关系

### 4.1 在 Agent Context 中的位置

```
Agent Context
├── world_rules_summary     (已有)
├── relationships           (已有)
├── memories                (已有)
├── governance_attention    (已有，散落于 status / summary)
│
├── [新增] mental_state     (待实现)
│   ├── emotions            (情感)
│   ├── needs               (需求)
│   └── cognition           (认知)
```

### 4.2 心智状态如何影响决策

```
外部输入（事件）
       │
       ▼
┌──────────────────────────────────────────┐
│           心智状态更新                      │
│  events → emotional_update()             │
│         → need_update()                   │
│         → cognition_update()              │
└──────────────────────────────────────────┘
       │
       ▼
┌──────────────────────────────────────────┐
│           行为决策输入                      │
│  need = needs.get_dominant()             │
│  emotion = emotions.get_dominant()       │
│  attitude = cognition.get(topic)          │
│                                          │
│  context_builder.inject_mental_state(...)  │
└──────────────────────────────────────────┘
       │
       ▼
┌──────────────────────────────────────────┐
│           Planner / Reactor / Reflector   │
│  (考虑心智状态后生成行为意图)               │
└──────────────────────────────────────────┘
```

### 4.3 与其他层的交互

| 组件 | 关系 |
|-----|------|
| **Relationship** | 心智状态影响关系演化；关系状态影响心智（如被拒绝 → sadness） |
| **Memory** | 情绪影响记忆编码权重（负面事件记得更牢）；记忆影响认知更新 |
| **World Rules** | 认知状态影响对规则的态度（高 trust → 更遵守） |
| **Governance** | 高 anxiety/fear 时对治理干预更敏感 |
| **Agent Visible Summary** | 可暴露部分心智状态（如"你现在很焦虑"） |

## 5. 数据持久化

### 5.1 存储位置

正式落地后，心智状态建议存储在 `Agent.status` 中：

```python
# Agent.status 结构扩展
{
    # 现有字段
    "governance_attention_score": 0.3,
    "alert_metric": 0.5,
    "world_role": "subject",

    # 新增心智字段
    "mental_state": {
        "emotions": {
            "valence": 0.6,
            "arousal": 0.4,
            "joy": 0.7,
            "sadness": 0.1,
            "anger": 0.0,
            "fear": 0.2,
        },
        "needs": {
            "physiological": 0.8,    # 有点饿
            "safety": 0.9,
            "belonging": 0.4,       # 有点孤独
            "esteem": 0.6,
            "self_actualization": 0.3,
        },
        "cognition": {
            "attitudes": {
                "gun_control": 0.5,
                "ubi": 0.6,
            },
            "group_attitudes": {},
            "government_trust": 0.7,
            "echo_chamber_exposure": 0.3,
            "openness_to_new_ideas": 0.5,
        }
    }
}
```

### 5.2 持久化策略

- 心智状态在每个 tick 结束时更新
- 全部持久化太昂贵，采用**增量更新**
- 关键状态变化（如 dominant_need 切换）触发持久化

## 6. Agent Visible Summary 的扩展

正式落地后，建议新增心智相关摘要字段：

```yaml
world_rules_summary:
  available_actions: []
  blocked_constraints: []
  current_risks: []
  policy_notices: []
  recent_rule_feedback: []

  # 新增
  mental_state_summary:
    current_mood: "有点焦虑"           # 派生自 emotions
    dominant_need: "社交需求"          # 来自 needs.get_dominant()
    recent_emotion_change: "被拒绝后感到难过"  # 来自最近情感变化
```
