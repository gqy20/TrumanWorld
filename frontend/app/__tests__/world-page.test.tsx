import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";

import {
  fetchApiResult,
  getDemoAccessStatusResult,
  getWorldPulseResult,
  listScenariosResult,
  pauseRunResult,
} from "@/lib/api";
import type { DemoAccessStatus, ScenarioSummary, WorldSnapshot } from "@/lib/types";
import type { VoxelCameraFocusRequest } from "@/components/voxel/camera-controller";

import { makeScenarioSummary, makeWorldSnapshot } from "@/test-utils/app/fixtures";
import { errorResult, okResult, renderWorldPage } from "@/test-utils/app/render";

jest.mock("framer-motion", () => {
  const React = jest.requireActual("react");
  const AnimatePresence = ({ children }: { children?: ReactNode }) => <>{children}</>;

  return {
    AnimatePresence,
    useReducedMotion: () => false,
    motion: new Proxy(
      {},
      {
        get: (_target, tag: string) =>
          ({
            animate: _animate,
            exit: _exit,
            initial: _initial,
            transition: _transition,
            whileHover: _whileHover,
            whileTap: _whileTap,
            children,
            ...props
          }: {
            animate?: unknown;
            exit?: unknown;
            initial?: unknown;
            transition?: unknown;
            whileHover?: unknown;
            whileTap?: unknown;
            children?: ReactNode;
          }) => React.createElement(tag, props, children),
      },
    ),
  };
});

jest.mock("@/components/agent-avatar", () => ({
  AgentAvatar: ({ name }: { name: string }) => <span aria-hidden="true">{name.slice(0, 1)}</span>,
}));

jest.mock("@/components/world-view-toggle", () => ({
  isWorldView: (value: string | null) => ["director", "stage", "3d"].includes(value ?? ""),
  WorldViewToggle: ({
    currentView,
    onToggle,
  }: {
    currentView: "director" | "stage" | "3d";
    onToggle: (view: "director" | "stage" | "3d") => void;
  }) => (
    <div>
      <span>当前视图 {currentView}</span>
      <button type="button" onClick={() => onToggle("director")}>
        导演地图
      </button>
      <button type="button" onClick={() => onToggle("stage")}>
        舞台视图
      </button>
      <button type="button" onClick={() => onToggle("3d")}>
        3D 世界
      </button>
    </div>
  ),
}));

jest.mock("@/components/godot/godot-world-host", () => ({
  GodotWorldHost: ({
    focusEntity,
    onSelectionChange,
  }: {
    focusEntity?: { kind: string; id: string } | null;
    onSelectionChange?: (selection: { kind: "agent" | "location"; id: string }) => void;
  }) => (
    <div data-testid="godot-world-host">
      <span data-testid="godot-focus">
        {focusEntity ? `${focusEntity.kind}:${focusEntity.id}` : "none"}
      </span>
      <button
        type="button"
        onClick={() => onSelectionChange?.({ kind: "location", id: "library" })}
      >
        Godot Library
      </button>
      <button
        type="button"
        onClick={() => onSelectionChange?.({ kind: "agent", id: "agent-1" })}
      >
        Godot Mei
      </button>
    </div>
  ),
}));

jest.mock("@/components/voxel-world-renderer", () => ({
  VoxelWorldRenderer: ({
    cameraFocusRequest,
    onAgentClick,
    onLocationClick,
  }: {
    cameraFocusRequest?: VoxelCameraFocusRequest | null;
    onAgentClick?: (agentId: string) => void;
    onLocationClick?: (locationId: string) => void;
  }) => (
    <div data-testid="voxel-stage-container">
      <span data-testid="voxel-camera-focus">
        {cameraFocusRequest
          ? `${cameraFocusRequest.kind}:${cameraFocusRequest.id}:${cameraFocusRequest.revision}`
          : "none"}
      </span>
      <button type="button" onClick={() => onLocationClick?.("library")}>
        Voxel Library
      </button>
      <button type="button" onClick={() => onAgentClick?.("agent-1")}>
        Voxel Mei
      </button>
    </div>
  ),
}));

jest.mock("@/components/town-map", () => ({
  TownMap: ({
    onAgentClick,
    onLocationClick,
  }: {
    onAgentClick?: (agentId: string) => void;
    onLocationClick?: (locationId: string) => void;
  }) => (
    <div data-testid="town-map">
      <button type="button" onClick={() => onLocationClick?.("cafe")}>
        SVG Cafe
      </button>
      <button type="button" onClick={() => onAgentClick?.("agent-1")}>
        SVG Mei
      </button>
    </div>
  ),
}));

jest.mock("@/components/location-detail-modal", () => ({
  LocationDetailModal: ({ isOpen, locationId }: { isOpen: boolean; locationId: string }) =>
    isOpen ? <div role="dialog">Location modal {locationId}</div> : null,
}));

jest.mock("@/components/agent-detail-modal", () => ({
  AgentDetailModal: ({ isOpen, agentId }: { isOpen: boolean; agentId: string }) =>
    isOpen ? <div role="dialog">Agent modal {agentId}</div> : null,
}));

jest.mock("@/components/timeline-modal", () => ({
  TimelineModal: ({ isOpen }: { isOpen: boolean }) =>
    isOpen ? <div role="dialog">Timeline modal</div> : null,
}));

jest.mock("@/components/intelligence-stream-modal", () => ({
  IntelligenceStreamModal: ({ isOpen }: { isOpen: boolean }) =>
    isOpen ? <div role="dialog">Stream modal</div> : null,
}));

jest.mock("@/components/world-health-director", () => ({
  DirectorInterventionModal: ({ isOpen }: { isOpen: boolean }) =>
    isOpen ? <div role="dialog">Director modal</div> : null,
  DirectorStats: () => <button type="button">导演干预</button>,
}));

jest.mock("@/components/world-health-system", () => ({
  SystemStatusModal: ({ isOpen }: { isOpen: boolean }) =>
    isOpen ? <div role="dialog">System modal</div> : null,
  SystemStatusPanel: () => <button type="button">系统状态</button>,
}));

jest.mock("@/lib/api", () => {
  const actual = jest.requireActual("@/lib/api");

  return {
    ...actual,
    fetchApiResult: jest.fn(),
    getDemoAccessStatusResult: jest.fn(),
    getSystemMetrics: jest.fn().mockResolvedValue(null),
    getSystemOverview: jest.fn().mockResolvedValue(null),
    getWorldPulseResult: jest.fn(),
    listScenariosResult: jest.fn(),
    pauseRunResult: jest.fn(),
    startRunResult: jest.fn(),
  };
});

const world = makeWorldSnapshot();

describe("WorldPage", () => {
  beforeEach(() => {
    jest.clearAllMocks();
    window.sessionStorage.clear();
    (getDemoAccessStatusResult as jest.MockedFunction<typeof getDemoAccessStatusResult>)
      .mockResolvedValue(okResult<DemoAccessStatus>({
        write_protected: false,
        admin_authorized: false,
      }));
    (listScenariosResult as jest.MockedFunction<typeof listScenariosResult>)
      .mockResolvedValue(okResult<ScenarioSummary[]>([
        makeScenarioSummary(),
      ]));
    (fetchApiResult as jest.MockedFunction<typeof fetchApiResult>).mockResolvedValue(okResult(world));
    (getWorldPulseResult as jest.MockedFunction<typeof getWorldPulseResult>)
      .mockResolvedValue(okResult({ run: world.run, world_clock: world.world_clock }));
  });

  it("renders the world snapshot and opens location and agent flows", async () => {
    renderWorldPage({ initialWorld: world });

    expect(await screen.findByRole("heading", { name: "Campus Morning" })).toBeInTheDocument();
    expect(screen.getByText("Narrative World")).toBeInTheDocument();
    expect(screen.getByText("第1天 周一 08:00")).toBeInTheDocument();
    expect(screen.getByText("时间步 24")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "舞台视图" }));
    expect(screen.getByTestId("voxel-stage-container")).toBeInTheDocument();
    expect(screen.getAllByText("Cafe").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Mei Lin").length).toBeGreaterThan(0);
    await waitFor(() => expect(getWorldPulseResult).toHaveBeenCalledWith("run-1"));

    fireEvent.click(screen.getByRole("button", { name: "Voxel Library" }));

    expect(screen.getByTestId("world-inspector")).not.toHaveClass("hidden");
    expect(screen.getByRole("button", { name: "折叠世界信息面板" })).toBeInTheDocument();
    expect(screen.getByTestId("voxel-camera-focus")).toHaveTextContent("location:library:1");
    expect(window.location.search).toBe("?view=stage&loc=library&modal=location");

    fireEvent.click(screen.getByTitle("放大查看地点详情"));
    expect(await screen.findByText("Location modal library")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Voxel Mei" }));

    expect(await screen.findByText("Agent modal agent-1")).toBeInTheDocument();
    expect(screen.getByTestId("voxel-camera-focus")).toHaveTextContent("agent:agent-1:2");
    expect(window.location.search).toBe("?view=stage&loc=library&modal=agent&agent=agent-1");
  });

  it("defaults to the director map and keeps SVG click flows wired", async () => {
    renderWorldPage({ initialWorld: world });

    expect(await screen.findByText("当前视图 director")).toBeInTheDocument();
    expect(screen.getByTestId("town-map")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "舞台视图" }));
    expect(screen.getByText("当前视图 stage")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "导演地图" }));

    expect(screen.getByText("当前视图 director")).toBeInTheDocument();
    expect(screen.getByTestId("town-map")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "SVG Cafe" }));

    expect(screen.getByTestId("world-inspector")).not.toHaveClass("hidden");
    expect(window.location.search).toBe("?view=director&loc=cafe&modal=location");
  });

  it("opens the official 3D world and keeps Godot selections in shared URL state", async () => {
    renderWorldPage({ initialWorld: world });

    fireEvent.click(await screen.findByRole("button", { name: "3D 世界" }));

    expect(screen.getByText("当前视图 3d")).toBeInTheDocument();
    expect(screen.getByTestId("godot-world-host")).toBeInTheDocument();
    expect(window.location.search).toBe("?view=3d");

    fireEvent.click(screen.getByRole("button", { name: "Godot Library" }));
    expect(screen.getByTestId("world-inspector")).not.toHaveClass("hidden");
    expect(screen.getByTestId("godot-focus")).toHaveTextContent("location:library");
    expect(window.location.search).toBe("?view=3d&loc=library&modal=location");

    fireEvent.click(screen.getByRole("button", { name: "Godot Mei" }));
    expect(await screen.findByText("Agent modal agent-1")).toBeInTheDocument();
    expect(screen.getByTestId("godot-focus")).toHaveTextContent("agent:agent-1");
    expect(window.location.search).toBe("?view=3d&loc=library&modal=agent&agent=agent-1");
  });

  it("shows the current run's society in the director inspector", async () => {
    renderWorldPage({ initialWorld: { ...world, town_society: {
      residents: [{ id: "agent-1", cash: 1999, spent: 200, income: 0, arrears: 100 }],
    } } });
    fireEvent.click(await screen.findByRole("button", { name: "打开世界信息" }));
    const panel = await screen.findByRole("region", { name: "小镇社会" });
    expect(panel).toHaveTextContent("Mei Lin");
    expect(panel).toHaveTextContent("现金¥19.99");
    expect(panel).toHaveTextContent("欠薪¥1.00");
  });

  it("keeps the world full width and toggles its contextual inspector", async () => {
    renderWorldPage({ initialWorld: world });

    await screen.findByTestId("town-map");
    const layout = screen.getByTestId("world-stage-layout");
    const inspector = screen.getByTestId("world-inspector");
    const inspectorButton = screen.getByRole("button", { name: "打开世界信息" });

    expect(inspectorButton).toHaveAttribute("aria-expanded", "false");
    expect(layout).toHaveClass("grid-cols-1");
    expect(inspector).toHaveClass("hidden");

    fireEvent.click(inspectorButton);

    expect(screen.getByRole("button", { name: "收起世界信息" })).toHaveAttribute(
      "aria-expanded",
      "true",
    );
    expect(inspector).not.toHaveClass("hidden");
    expect(screen.queryByRole("region", { name: "小镇社会" })).not.toBeInTheDocument();

    fireEvent.keyDown(window, { key: "Escape" });

    expect(screen.getByRole("button", { name: "打开世界信息" })).toHaveAttribute(
      "aria-expanded",
      "false",
    );
    expect(inspector).toHaveClass("hidden");
  });

  it("shows the world load error when the backend is unavailable", async () => {
    (fetchApiResult as jest.MockedFunction<typeof fetchApiResult>)
      .mockResolvedValue(errorResult<WorldSnapshot>("network_error"));

    renderWorldPage({
      initialWorld: null,
    });

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "世界加载失败" })).toBeInTheDocument();
    });
    expect(screen.getByText("后端当前不可达，请确认 API 服务已启动。")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "重试" })).toBeInTheDocument();
  });

  it("shows one accessible town loading state while the first snapshot is pending", async () => {
    (fetchApiResult as jest.MockedFunction<typeof fetchApiResult>)
      .mockReturnValue(new Promise(() => {}));

    renderWorldPage({ initialWorld: null });

    const status = screen.getByRole("status");
    expect(status).toHaveAttribute("aria-busy", "true");
    expect(screen.getByText("正在准备小镇")).toBeInTheDocument();
    expect(screen.getByText("同步道路、居民与最近事件")).toBeInTheDocument();
    expect(screen.queryByText("楚门世界")).not.toBeInTheDocument();

    // Flush the providers' resolved startup requests before the test unmounts.
    // The world request intentionally remains pending to preserve the loading state.
    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
    });
  });

  it("keeps the last world visible when a refresh fails", async () => {
    (fetchApiResult as jest.MockedFunction<typeof fetchApiResult>)
      .mockResolvedValue(errorResult<WorldSnapshot>("network_error"));

    renderWorldPage({ initialWorld: world });

    expect(await screen.findByRole("heading", { name: "Campus Morning" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "刷新" }));
    expect(await screen.findByText("刷新失败")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "世界加载失败" })).not.toBeInTheDocument();
  });

  it("applies a paused run response immediately without waiting for pulse polling", async () => {
    (pauseRunResult as jest.MockedFunction<typeof pauseRunResult>).mockResolvedValue(
      okResult({
        ...world.run,
        status: "paused",
        started_at: null,
        elapsed_seconds: 147,
      }),
    );
    renderWorldPage({ initialWorld: world });

    fireEvent.click(await screen.findByRole("button", { name: "暂停" }));

    expect(await screen.findByRole("button", { name: "启动" })).toBeInTheDocument();
    expect(screen.getByText("2:27")).toBeInTheDocument();
  });
});
