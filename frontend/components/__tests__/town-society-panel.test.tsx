import { fireEvent, render, screen } from "@testing-library/react";
import { TownSocietyPanel } from "@/components/town-society-panel";
import type { TownSociety } from "@/lib/types";

const names = { a: "Alice", b: "Bob" };
const locations = [{ id: "cafe", location_type: "cafe" }, { id: "loc", location_type: "office" }];
const society: TownSociety = {
  businesses: [{
    id: "shop", name: "街角咖啡馆", location_id: "cafe", balance: 12000, price: 150,
    stock: 4, sales: 2400, costs: 100, wages: 300, arrears: 0, closing_hour: 21,
  }],
  issues: [{
    id: "i", title: "延长营业", status: "open", proposer_id: "a", deadline: 48, result: "",
    support: 1, oppose: 1, abstain: 0, positions: [{ id: "b", stance: "oppose", reason: "怕吵" }],
  }],
  contracts: [{
    id: "c", kind: "loan", from_id: "a", to_id: "b", status: "breached",
    amount: 1000, compensation: 250, due: 42,
  }],
  organizations: [{
    id: "group", name: "互助组", goal: "周转", balance: 1500,
    members: [{ id: "a", role: "负责人" }],
  }],
};

it("keeps the selected view across snapshot updates and drops stale data", () => {
  const { rerender } = render(<TownSocietyPanel society={society} locations={locations} agentNames={names} tick={32} />);
  expect(screen.getByText(/单价 ¥1.50/)).toHaveTextContent("库存 4 · 21:00 打烊");
  expect(screen.getByText("经营成本").parentElement).toHaveTextContent("¥1.00");
  expect(screen.getByText("工资").parentElement).toHaveTextContent("¥3.00");
  expect(screen.queryByText(/累计等候/)).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "议题" }));
  expect(screen.getByText("反对 1")).toBeVisible();
  expect(screen.getByText(/怕吵/)).toHaveTextContent("Bob · 反对");
  rerender(<TownSocietyPanel society={{ ...society, issues: [] }} locations={locations} agentNames={names} tick={55} />);
  expect(screen.getByText("第 55 步")).toBeVisible();
  expect(screen.getByText("暂无议题记录")).toBeVisible();
  expect(screen.queryByText(/怕吵/)).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "契约" }));
  expect(screen.getByText("借款 · 已违约")).toBeVisible();
  expect(screen.getByText(/Alice → Bob/)).toBeVisible();
  expect(screen.getByText("补偿").parentElement).toHaveTextContent("¥2.50");
  fireEvent.click(screen.getByRole("button", { name: "组织" }));
  expect(screen.getByText("Alice · 负责人")).toBeVisible();
  rerender(<TownSocietyPanel society={{}} locations={locations} agentNames={names} />);
  expect(screen.queryByRole("region")).not.toBeInTheDocument();
});

it("distinguishes service revenue and wages from retail inventory and mutual agreements", () => {
  const records: TownSociety = {
    businesses: [{
      id: "office", name: "小镇办公室", location_id: "loc", balance: 15000,
      price: 0, stock: 0, closing_hour: 24, sales: 2000, costs: 0, wages: 50, arrears: 0,
    }],
    contracts: [
      { id: "job", kind: "employment", from_id: "office", to_id: "a", status: "active", amount: 2, compensation: 0, due: 150 },
      ...society.contracts!,
      { id: "coop", kind: "cooperation", from_id: "b", to_id: "a", status: "proposed", amount: 125, compensation: 0, due: 56 },
    ],
  };
  const { rerender } = render(<TownSocietyPanel society={records} locations={locations} agentNames={names} />);
  expect(screen.getByText("服务收入").parentElement).toHaveTextContent("¥20.00");
  expect(screen.queryByText(/单价|库存 0|打烊/)).not.toBeInTheDocument();
  rerender(<TownSocietyPanel society={records} locations={[{ id: "loc", location_type: "cafe" }]} agentNames={names} />);
  expect(screen.getByText("销售额").parentElement).toHaveTextContent("¥20.00");
  expect(screen.getByText(/单价 ¥0.00/)).toHaveTextContent("库存 0");
  fireEvent.click(screen.getByRole("button", { name: "契约" }));
  expect(screen.getAllByRole("heading", { level: 3 }).map((h) => h.textContent))
    .toEqual(["合作 · 待接受", "借款 · 已违约", "雇佣 · 履行中"]);
  expect(screen.getByText(/小镇办公室 → Alice/)).toBeVisible();
  expect(screen.getByText("工资 ¥0.02 / 模拟分钟")).toBeVisible();
  expect(records.contracts?.[0].id).toBe("job");
});

it("keeps outdoor receipts within sales and limits traffic to retail locations", () => {
  const shop = {
    ...society.businesses![0], visitors: 17, served: 16, lost: 1, wait_minutes: 32, outdoor_sales: 450, meal_sales: 700,
  };
  const records = { businesses: [shop, { ...shop, id: "office", location_id: "loc", name: "办公室" }] };
  const { rerender } = render(<TownSocietyPanel society={records} locations={locations} agentNames={names} />);
  expect(screen.getByText("销售额").parentElement).toHaveTextContent("¥24.00");
  expect(screen.getByText("其中配餐 ¥7.00")).toBeVisible();
  expect(screen.getByText("销售额中含外摆 ¥4.50")).toBeVisible();
  expect(screen.getByText("累计等候 32 分钟")).toBeVisible();
  expect(screen.getByText("到店 17")).toBeVisible();
  expect(screen.getByText("接待 16")).toBeVisible();
  expect(screen.getByText("流失 1")).toBeVisible();
  rerender(<TownSocietyPanel society={{ businesses: [{ ...shop, visitors: 0, served: 0, lost: 0, wait_minutes: 0, outdoor_sales: 0 }] }} locations={locations} agentNames={names} />);
  expect(screen.getByText("到店 0")).toBeVisible();
  expect(screen.getByText("销售额中含外摆 ¥0.00")).toBeVisible();
});

it("distinguishes project outlays from labor and shows votes and use", () => {
  const project = {
    id: "terrace", name: "咖啡馆外摆", status: "active", location_id: "cafe", proposer_id: "a",
    worker_id: "b", reason: "布置完成", rights: "限时经营", x: 725, y: 175, width: 200, depth: 200,
    clearance: 175, cost: 1200, paid: 1200, labor: 240, seats: 2, users: ["b"], visits: 3,
    changed: 20, until: 300, support: 1, oppose: 0, abstain: 0,
    positions: [{ id: "a", stance: "support", reason: "增加座位" }],
  };
  const { rerender } = render(<TownSocietyPanel society={{ ...society, projects: [project] }} locations={locations} agentNames={names} tick={20} />);
  fireEvent.click(screen.getByRole("button", { name: "空间" }));
  expect(screen.getByText(/咖啡馆外摆 · 使用中/)).toBeInTheDocument();
  expect(screen.getByText(/累计 3 人次 Bob/)).toBeInTheDocument();
  expect(screen.getByText("¥2.40")).toBeInTheDocument();
  fireEvent.click(screen.getByText(/赞成 1/));
  expect(screen.getByText(/Alice · 支持 · 增加座位/)).toBeVisible();
  expect(screen.queryByText(/候选地/)).not.toBeInTheDocument();
  const moved = { ...project, site: 1, complaints: 2, moves: 1, source: "llm", decision: "向东移一米" };
  rerender(<TownSocietyPanel society={{ projects: [moved] }} locations={locations} agentNames={names} />);
  expect(screen.getByText("候选地 B · 投诉 2 次 · 迁移 1 次")).toBeVisible();
  expect(screen.getByText("模型建议").parentElement).toHaveTextContent("向东移一米");
  const initial = { ...project, site: 0, complaints: 0, moves: 0, source: "heuristic", decision: "原位通行充足" };
  rerender(<TownSocietyPanel society={{ projects: [initial] }} locations={locations} agentNames={names} />);
  expect(screen.getByText("候选地 A · 投诉 0 次 · 迁移 0 次")).toBeVisible();
  expect(screen.getByText("规则建议").parentElement).toHaveTextContent("原位通行充足");
  expect(screen.queryByText("模型建议")).not.toBeInTheDocument();
});
