import { fireEvent, render, screen } from "@testing-library/react";

import { AgentSignalsPanel } from "@/components/agent-signals-panel";
import type { AgentDetails } from "@/lib/types";

jest.mock("@/lib/event-utils", () => ({
  describeAgentEvent: (event: { event_type: string; payload: Record<string, unknown> }) =>
    String(event.payload.message ?? `${event.event_type} event`),
  getEventMeta: (type: string) => ({
    icon: "•",
    label: type,
    chip: "",
    color: "#64748b",
  }),
}));

describe("AgentSignalsPanel", () => {
  const agent: AgentDetails = {
    run_id: "run-1",
    agent_id: "alice",
    name: "Alice",
    world_rules_summary: {
      available_actions: ["move", "rest"],
      policy_notices: ["Cafe temporarily closed"],
      blocked_constraints: ["location_closed"],
      current_risks: ["你最近更容易受到注意，异常行为风险正在升高"],
      recent_rule_feedback: ["location_closed"],
    },
    recent_events: [
      {
        id: "event-speech",
        tick_no: 3,
        event_type: "speech",
        payload: { message: "Secret meeting tonight" },
      },
      {
        id: "event-move",
        tick_no: 2,
        event_type: "move",
        payload: { message: "Moved to cafe" },
      },
      {
        id: "event-work",
        tick_no: 1,
        event_type: "work",
        payload: { message: "Worked quietly" },
      },
    ],
    memories: [
      {
        id: "memory-secret",
        memory_type: "reflection",
        memory_category: "long_term",
        content: "Remembered Bob's secret plan.",
        importance: 0.9,
        related_agent_id: "bob",
        related_agent_name: "Bob",
      },
      {
        id: "memory-routine",
        memory_type: "episodic_short",
        memory_category: "short_term",
        content: "Worked during this tick.",
        importance: 0.1,
      },
    ],
    relationships: [],
  };

  it("filters events by type and hides routine events", () => {
    render(<AgentSignalsPanel agent={agent} />);

    expect(screen.getByText("Secret meeting tonight")).toBeInTheDocument();
    expect(screen.getByText("Moved to cafe")).toBeInTheDocument();
    expect(screen.getByText("Worked quietly")).toBeInTheDocument();

    fireEvent.click(screen.getAllByRole("button", { name: /筛选/ })[0]);
    fireEvent.change(screen.getByLabelText("事件类型"), {
      target: { value: "speech" },
    });

    expect(screen.getByText("Secret meeting tonight")).toBeInTheDocument();
    expect(screen.queryByText("Moved to cafe")).not.toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("事件类型"), {
      target: { value: "" },
    });
    fireEvent.click(screen.getByLabelText("隐藏例行事件"));

    expect(screen.queryByText("Worked quietly")).not.toBeInTheDocument();
    expect(screen.getByText("Moved to cafe")).toBeInTheDocument();
  });

  it("filters memories by category, query, and minimum importance", () => {
    render(<AgentSignalsPanel agent={agent} />);

    expect(screen.getByText("Remembered Bob's secret plan.")).toBeInTheDocument();
    expect(screen.getByText("Worked during this tick.")).toBeInTheDocument();

    fireEvent.click(screen.getAllByRole("button", { name: /筛选/ })[1]);
    fireEvent.change(screen.getByLabelText("层级"), {
      target: { value: "long_term" },
    });
    expect(screen.getByText("Remembered Bob's secret plan.")).toBeInTheDocument();
    expect(screen.queryByText("Worked during this tick.")).not.toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("搜索"), {
      target: { value: "bob" },
    });
    expect(screen.getByText("Remembered Bob's secret plan.")).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("最低重要性"), {
      target: { value: "0.95" },
    });
    expect(screen.getByText("暂无匹配记忆")).toBeInTheDocument();
  });

  it("renders world rules summary when available", () => {
    render(<AgentSignalsPanel agent={agent} />);

    expect(screen.getByText("制度摘要")).toBeInTheDocument();
    expect(screen.getByText("Cafe temporarily closed")).toBeInTheDocument();
    expect(screen.getAllByText("move").length).toBeGreaterThan(0);
    expect(screen.getByText("rest")).toBeInTheDocument();
    expect(screen.getAllByText("location_closed").length).toBeGreaterThan(0);
  });
  it("renders mental state card with emotion bars and last change", () => {
    const agentWithMentalState: AgentDetails = {
      ...agent,
      status: {
        mental_state: {
          emotions: { joy: 0.2, sadness: 0.1, fear: 0.4, anger: 0.05, arousal: 0.55 },
          last_change: { tick: 7, reason: "talk_rejected" },
        },
      },
    };

    render(<AgentSignalsPanel agent={agentWithMentalState} />);

    expect(screen.getByTestId("mental-state-card")).toBeInTheDocument();
    expect(screen.getByText("心智状态")).toBeInTheDocument();
    expect(screen.getByText("快乐")).toBeInTheDocument();
    expect(screen.getByText("恐惧")).toBeInTheDocument();
    expect(screen.getByText("效价 0.02")).toBeInTheDocument();
    expect(screen.getByText("0.40")).toBeInTheDocument();
    expect(screen.getByText("最近情绪变化：tick 7 的 talk_rejected")).toBeInTheDocument();
  });

  it("hides mental state card when the agent has no mental_state", () => {
    render(<AgentSignalsPanel agent={agent} />);

    expect(screen.queryByTestId("mental-state-card")).not.toBeInTheDocument();
  });

  it("shows memory emotional valence badge when present", () => {
    const agentWithValenceMemory: AgentDetails = {
      ...agent,
      memories: [
        ...agent.memories,
        {
          id: "memory-reflection",
          memory_type: "daily_reflection",
          memory_category: "long_term",
          content: "A tense day by the harbor.",
          summary: "Tense day",
          importance: 0.7,
          emotional_valence: -0.5,
        },
      ],
    };

    render(<AgentSignalsPanel agent={agentWithValenceMemory} />);

    expect(screen.getAllByTestId("memory-emotional-valence").length).toBe(1);
    expect(screen.getByText("情绪 -0.5")).toBeInTheDocument();
  });
});
