import { render, screen, fireEvent, waitFor } from "@testing-library/react";

import { AppSettingsButton } from "@/components/app-settings-modal";
import { getAppSettingsResult, updateAppSettingsResult } from "@/lib/api";

jest.mock("@/lib/api", () => ({
  getAppSettingsResult: jest.fn(),
  updateAppSettingsResult: jest.fn(),
}));

jest.mock("framer-motion", () => ({
  useReducedMotion: () => false,
  motion: {
    div: ({ children, className, style, onClick }: { children?: React.ReactNode; className?: string; style?: React.CSSProperties; onClick?: () => void }) => (
      <div className={className} style={style} onClick={onClick}>
        {children}
      </div>
    ),
    span: ({ children, className, style }: { children?: React.ReactNode; className?: string; style?: React.CSSProperties }) => (
      <span className={className} style={style}>
        {children}
      </span>
    ),
  },
  AnimatePresence: ({ children }: { children?: React.ReactNode }) => <>{children}</>,
}));

jest.mock("@/lib/hooks", () => ({
  useModal: () => ({ handleBackdropClick: () => {} }),
}));

const mockGet = getAppSettingsResult as jest.Mock;
const mockUpdate = updateAppSettingsResult as jest.Mock;

const settingsFixture = {
  llm_provider: "anthropic",
  llm_api_key: "",
  llm_base_url: "",
  llm_model: "",
  scheduler_interval_seconds: 1,
  file_path: "C:/settings.json",
};

describe("AppSettingsButton", () => {
  beforeEach(() => {
    jest.clearAllMocks();
    mockGet.mockResolvedValue({ data: settingsFixture, error: null });
    mockUpdate.mockImplementation(async (payload) => ({ data: { ...payload, file_path: "x" }, error: null }));
  });

  it("opens the modal and loads settings on click", async () => {
    render(<AppSettingsButton />);
    fireEvent.click(screen.getByTitle("设置"));
    await waitFor(() => expect(screen.getByText("AI 服务类型")).toBeInTheDocument());
    expect(mockGet).toHaveBeenCalled();
  });

  it("saves settings and shows restart hint", async () => {
    render(<AppSettingsButton />);
    fireEvent.click(screen.getByTitle("设置"));
    await waitFor(() => expect(screen.getByText("保存")).toBeInTheDocument());

    fireEvent.click(screen.getByText("保存"));
    await waitFor(() => expect(screen.getByText("已保存，重启应用后生效。")).toBeInTheDocument());
    expect(mockUpdate).toHaveBeenCalledWith(
      expect.objectContaining({ llm_provider: "anthropic", llm_api_key: "" }),
    );
  });
});
