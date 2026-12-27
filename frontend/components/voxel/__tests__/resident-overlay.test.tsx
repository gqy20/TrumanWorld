import { fireEvent, render, renderHook, screen } from "@testing-library/react";
import { buildSceneWorld } from "@/lib/world-scene-adapter";
import { makeWorldSnapshot } from "@/test-utils/app/fixtures";
import { ResidentOverlay } from "../resident-overlay";
import { speechPages, useActiveVoxelStageEvents } from "../use-stage-events";

const snapshot = makeWorldSnapshot();
const base = buildSceneWorld(snapshot);
const projection = {
  width: 340, height: 380, zoom: 1.38,
  points: [{ id: "agent-1", x: 160, y: 220 }, { id: "bob", x: 170, y: 220 }],
};

it("filters private, duplicate and future speech while preserving full public turns", () => {
  const text = "早饭已经准备好了，趁热吃点吧。今天周一，你几点去办公室？";
  const turn = { ...snapshot.recent_events[0], target_agent_id: "bob",
    payload: { message: text, conversation_id: "chat", relationship_impact: { applied: true, affinity_delta: 0.03 } } };
  const world = buildSceneWorld({ ...snapshot, recent_events: [
    turn, turn, { ...turn, id: "private", visibility: "private" },
    { ...turn, id: "future", tick_no: 1000 },
  ] });
  expect(world.bubbles).toEqual([expect.objectContaining({ text, listenerId: "bob", conversationId: "chat" })]);
  expect(world.agents[0].reaction).toBeUndefined();
  expect(speechPages(text)).toEqual(["早饭已经准备好了，趁热吃点吧。", "今天周一，你几点去办公室？"]);
});

it("shows applied positive speech feedback on the listener in place of listening dots", () => {
  const turn = { ...snapshot.recent_events[0], event_type: "speech" as const, target_agent_id: "bob" };
  const agents = [...snapshot.agents!, { id: "bob", name: "Bob", current_location_id: "cafe" }];
  const impact = { applied: true, affinity_delta: 0.03 };
  const speech = { ...turn, payload: { message: "你好", relationship_impact: impact } };
  const world = buildSceneWorld({ ...snapshot, agents, recent_events: [speech] });
  render(<ResidentOverlay mode="沉浸" world={world} bubbles={world.bubbles} projection={projection} />);
  const listener = screen.getByRole("button", { name: "Bob，♥ 好感提升" });
  expect(listener.textContent).toContain("♥ 好感提升");
  expect(listener.textContent).not.toContain("•••");
  expect(screen.getByRole("button", { name: /你好/ }).textContent).not.toContain("♥");
  for (const event of [
    { ...speech, visibility: "private" }, { ...speech, event_type: "talk" as const },
    { ...speech, tick_no: 20 }, { ...speech, target_agent_id: undefined },
    ...[{ ...impact, applied: false }, { ...impact, affinity_delta: "1" }, { ...impact, affinity_delta: 0 }]
      .map((value) => ({ ...turn, payload: { relationship_impact: value } })),
  ]) {
    const scene = buildSceneWorld({ ...snapshot, agents, recent_events: [event] });
    expect(scene.agents.some((agent) => agent.reaction)).toBe(false);
  }
});

it("keeps old turns in dialogue history but never replays them on tick advance or pause", () => {
  const { result, rerender } = renderHook(useActiveVoxelStageEvents, { initialProps: base });
  const current = { ...base.bubbles[0], id: "current" };
  rerender({ ...base, bubbles: [current] });
  expect(result.current.bubbles).toEqual([current]);
  const next = { ...base, tick: 25, bubbles: [current, { ...current, id: "late", speakerAgentId: "bob" }] };
  rerender(next);
  expect(result.current.bubbles).toEqual([]);
  rerender({ ...next, isRunning: false });
  expect(result.current.bubbles).toEqual([]);
});

it("shows only the latest speaker per conversation, including parallel conversations", () => {
  const { result, rerender } = renderHook(useActiveVoxelStageEvents, { initialProps: base });
  rerender({ ...base, bubbles: ["a", "b", "c", "d"].map((id, index) => ({
    ...base.bubbles[0], id, speakerAgentId: id, conversationId: index > 1 ? "shared" : id,
  })) });
  expect(result.current.bubbles.map((b) => b.id)).toEqual(["a", "b", "c"]);
});

it("budgets overview tags by viewport and keeps the selection and speaker clickable", () => {
  const agents = Array.from({ length: 8 }, (_, index) => ({
    ...base.agents[0], id: String(index), name: `Agent ${index}`,
  }));
  const turn = { ...base.bubbles[0], speakerAgentId: "6", text: "咖啡好了" };
  const world = { ...base, agents, bubbles: [turn] };
  const props = { world, selected: "7", bubbles: [turn], mode: "观察" as const, prefersReducedMotion: true };
  const view = { width: 1280, height: 720, zoom: 1,
    points: agents.map(({ id }, i) => ({ id, x: 90 + i * 150, y: 330 })) };
  const { rerender } = render(<ResidentOverlay {...props} projection={view} />);
  expect(screen.getAllByRole("button")).toHaveLength(5);
  expect(screen.getByRole("button", { name: /Agent 6，咖啡好了/ }).textContent).toContain("•••");
  expect(screen.queryByText("咖啡好了")).toBeNull();
  rerender(<ResidentOverlay {...props} projection={{ ...view, width: 440,
    points: view.points.map((p) => ({ ...p, x: p.x / 3 })) }} />);
  expect(screen.getAllByRole("button")).toHaveLength(2);
  expect(screen.getByRole("button", { name: /Agent 7/ })).toBeEnabled();
  expect(screen.getByRole("button", { name: /Agent 6/ })).toBeEnabled();
  rerender(<ResidentOverlay {...props} projection={{ ...view, zoom: 1.38 }} />);
  expect(screen.getByText("咖啡好了")).toBeVisible();
});

it("disables departing bubbles immediately and skips exit animation for reduced motion", () => {
  const props = { world: base, projection, mode: "沉浸" as const };
  const { rerender } = render(<ResidentOverlay {...props} bubbles={base.bubbles} />);
  const speaker = screen.getByRole("button", { name: /Good morning/ });
  const dialog = document.querySelector("dialog")!;
  dialog.showModal = jest.fn();
  rerender(<ResidentOverlay {...props} bubbles={[]} />);
  expect(speaker).toBeDisabled();
  expect(speaker).toHaveAttribute("aria-hidden", "true");
  fireEvent.click(speaker);
  expect(dialog.showModal).not.toHaveBeenCalled();
  rerender(<ResidentOverlay {...props} bubbles={base.bubbles} prefersReducedMotion />);
  const still = screen.getByRole("button", { name: /Good morning/ });
  rerender(<ResidentOverlay {...props} bubbles={[]} prefersReducedMotion />);
  expect(still).not.toBeInTheDocument();
});

it("separates nearby speakers, opens only the public thread and gates director notes", () => {
  const turn = { ...base.bubbles[0], listenerId: "bob", conversationId: "chat" };
  const agent = { ...base.agents[0], directorNote: "喜悦 78%" };
  const world = {
    ...base, agents: [agent, { ...agent, id: "bob", name: "Bob" }],
    bubbles: [turn, { ...turn, id: "other", conversationId: "other", text: "别的话题" }],
  };
  const props = { world, projection, bubbles: [turn], onAgentClick: jest.fn() };
  const { rerender } = render(<ResidentOverlay {...props} mode="沉浸" />);
  const speaker = screen.getByRole("button", { name: /Good morning/ });
  const listener = screen.getByRole("button", { name: /Bob，倾听/ });
  expect(Math.abs(parseFloat(speaker.style.top) - parseFloat(listener.style.top))).toBeGreaterThan(34);
  fireEvent.click(listener);
  expect(props.onAgentClick).toHaveBeenCalledWith("bob");
  const dialog = document.querySelector("dialog")!;
  dialog.showModal = jest.fn();
  fireEvent.click(speaker);
  expect(dialog.showModal).toHaveBeenCalled();
  expect(dialog.textContent).toContain("Good morning");
  expect(dialog.textContent).not.toContain("别的话题");
  rerender(<ResidentOverlay {...props} mode="导演" />);
  expect(screen.queryByText("喜悦 78%")).toBeNull();
  rerender(<ResidentOverlay {...props} world={{ ...world, directorAccess: true }} mode="导演" />);
  expect(screen.getAllByText("喜悦 78%").length).toBeGreaterThan(0);
  rerender(<ResidentOverlay {...props} mode="电影" />);
  expect(screen.queryByRole("button")).toBeNull();
});
