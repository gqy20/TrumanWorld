import { fireEvent, render, screen } from "@testing-library/react";

import { DirectorEventForm } from "@/components/director-event-form";
import { DirectorInterventionModal } from "@/components/world-health-director";
import { getDirectorMemoriesResult, injectDirectorEventResult } from "@/lib/api";
import type { WorldSnapshot } from "@/lib/types";

jest.mock("@/lib/api", () => ({
  injectDirectorEventResult: jest.fn(),
  getDirectorMemoriesResult: jest.fn(),
  getDirectorObservationResult: async () => ({ data: null }),
  getDirectorGovernanceRecordsResult: async () => ({ data: { records: [] } }),
}));
jest.mock("@/components/demo-access-provider", () => ({
  useDemoAccess: () => ({ adminAuthorized: true }),
}));

const inject = jest.mocked(injectDirectorEventResult);
const queued = {
  data: { run_id: "run", status: "queued" },
  error: null, errorCode: null, errorDetail: null, status: 200,
};

function setup() {
  const refresh = jest.fn();
  render(
    <DirectorEventForm
      compact runId="run" onInjected={refresh}
      locations={[{ id: "place-id", name: "广场", location_type: "plaza" }]}
      participants={[
        { id: "resident-a", name: "Alice" },
        { id: "resident-b", name: "Bob" },
        { id: "resident-c", name: "邻居" },
      ]}
    />
  );
  fireEvent.click(screen.getByText("活动"));
  fireEvent.click(screen.getByText("广场"));
  fireEvent.click(screen.getByLabelText("Alice"));
  return refresh;
}

it("sends two runtime IDs and reports queue acceptance separately from execution", async () => {
  inject.mockResolvedValueOnce(queued);
  const refresh = setup();
  expect(screen.getByText("注入事件")).toBeDisabled();
  fireEvent.click(screen.getByLabelText("邻居"));
  expect(screen.getByLabelText("Bob")).toBeDisabled();
  fireEvent.click(screen.getByText("注入事件"));
  expect(await screen.findByRole("status")).toHaveTextContent("活动已入队");
  expect(inject).toHaveBeenLastCalledWith("run", {
    event_type: "activity", location_id: "place-id", importance: 0.8,
    payload: { message: "临时花市，来看看吧。", target_agent_ids: ["resident-a", "resident-c"] },
  });
  expect(refresh).toHaveBeenCalledTimes(1);
});

it.each([["停电", "power_outage"], ["地点关闭", "shutdown"]])(
  "%s sends duration without carrying over participants",
  async (label, type) => {
    inject.mockResolvedValueOnce(queued);
    setup();
    fireEvent.click(screen.getByText(label));
    fireEvent.change(screen.getByLabelText("持续时间步"), { target: { value: "4" } });
    fireEvent.click(screen.getByText("注入事件"));
    await screen.findByRole("status");
    expect(inject).toHaveBeenLastCalledWith("run", {
      event_type: type, location_id: "place-id", importance: 0.8,
      payload: { message: expect.any(String), duration_ticks: 4 },
    });
  },
);

it("retains automatic selection and displays a rejection from the backend", async () => {
  inject.mockResolvedValueOnce({ ...queued, data: null, status: 422, errorDetail: "配角正在忙" });
  const refresh = setup();
  fireEvent.click(screen.getByLabelText("Alice"));
  fireEvent.click(screen.getByText("注入事件"));
  expect(await screen.findByRole("alert")).toHaveTextContent("配角正在忙");
  expect(inject.mock.lastCall?.[1].payload).not.toHaveProperty("target_agent_ids");
  expect(refresh).not.toHaveBeenCalled();
});

it("refreshes delivery and current attendance separately when the world advances", async () => {
  const records = (state: string) => ({ data: { memories: [{
    id: "plan", scene_goal: "activity", location_hint: "plaza", tick_no: 0,
    target_agent_ids: ["a", "b"], target_agent_names: ["Alice", "Bob"],
    delivery_status: state, was_executed: true, created_at: "2026-01-01T00:00:00Z",
  }] } });
  (getDirectorMemoriesResult as jest.Mock)
    .mockResolvedValueOnce(records("active"))
    .mockResolvedValueOnce(records("succeeded"));
  const modal = (tick: number) => {
    const world: WorldSnapshot = {
      run: { id: "run", name: "小镇", status: "running" }, tick, locations: [],
      subject_agent_id: "subject",
      agents: [
        { id: "subject", name: "主角" },
        { id: "a", name: "Alice", current_location_id: "plaza" },
        { id: "b", name: "Bob", current_location_id: tick === 1 ? "cafe" : "plaza" },
      ],
      recent_events: [{
        id: "e", tick_no: 1, event_type: "director_power_outage",
        location_name: "咖啡馆", payload: { message: "灯光熄灭" },
      }],
    };
    return <DirectorInterventionModal isOpen onClose={jest.fn()} runId="run"
      onInjected={jest.fn()} stats={{ total: 1, executed: 1, executionRate: 100 }} world={world} />;
  };
  const { rerender } = render(modal(1));
  expect(await screen.findByText("执行中")).toBeInTheDocument();
  expect(screen.getByText(/当前在场 1\/2 Alice/)).toBeInTheDocument();
  expect(screen.getByText(/灯光熄灭/)).toBeInTheDocument();
  fireEvent.click(screen.getByText("活动"));
  expect(screen.queryByLabelText("主角")).not.toBeInTheDocument();
  rerender(modal(2));
  expect(await screen.findByText("已成功")).toBeInTheDocument();
  expect(screen.getByText(/当前在场 2\/2 Alice、Bob/)).toBeInTheDocument();
});
