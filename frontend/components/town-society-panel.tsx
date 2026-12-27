"use client";

import { useState } from "react";
import type { TownSociety, WorldLocation } from "@/lib/types";

const sections = [
  ["businesses", "经营"],
  ["residents", "居民"],
  ["issues", "议题"],
  ["contracts", "契约"],
  ["organizations", "组织"],
  ["projects", "空间"],
] as const;

const labels: Record<string, string> = {
  open: "讨论中", voting: "表决中", passed: "已通过", rejected: "未通过",
  support: "支持", oppose: "反对", abstain: "弃权",
  loan: "借款", cooperation: "合作", employment: "雇佣",
  proposed: "待接受", active: "履行中", fulfilled: "已履行", breached: "已违约",
  compensated: "已补偿",
};

const projectLabels: Record<string, string> = {
  proposed: "待审议", revised: "已缩减", approved: "待施工", building: "施工中",
  active: "使用中", stored: "已收起", rejected: "未通过", removed: "已撤除",
};

function label(code: string) {
  return Object.hasOwn(labels, code) ? labels[code] : code;
}

function money(cents: number) {
  return Number.isSafeInteger(cents) ? `¥${(cents / 100).toFixed(2)}` : "—";
}

function Amounts({ values }: { values: Record<string, number> }) {
  return (
    <dl className="mt-2 grid grid-cols-2 gap-x-4 gap-y-2">
      {Object.entries(values).map(([name, amount]) => (
        <div key={name} className="flex flex-wrap justify-between gap-x-2">
          <dt className="text-slate-500">{name}</dt>
          <dd className={name === "欠薪" && amount > 0 ? "font-semibold text-amber-700" : "text-slate-800"}>
            {money(amount)}
          </dd>
        </div>
      ))}
    </dl>
  );
}

type Props = {
  society: TownSociety;
  locations: Pick<WorldLocation, "id" | "location_type">[];
  agentNames: Record<string, string>;
  tick?: number;
};

export function TownSocietyPanel({ society, locations, agentNames, tick }: Props) {
  const [selected, setSelected] = useState<keyof TownSociety>("businesses");
  const available = sections.filter(([key]) => Array.isArray(society[key]));
  if (!available.length) return null;

  const [section, title] = available.find(([key]) => key === selected) ?? available[0];
  const person = (id: string) => Object.hasOwn(agentNames, id) ? agentNames[id] : "未知居民";
  const employer = (id: string) => society.businesses?.find((shop) => shop.id === id)?.name ?? "未知雇主";

  return (
    <section aria-label="小镇社会" className="rounded-[28px] border border-slate-200 bg-white/80 p-4 shadow-xs">
      <div className="flex items-center justify-between">
        <h2 className="text-[15px] font-semibold text-ink">小镇社会</h2>
        {tick != null && <span className="text-xs text-slate-500">第 {tick} 步</span>}
      </div>
      <div className="mt-3 flex flex-wrap gap-1 rounded-xl bg-slate-100 p-1" role="group" aria-label="社会视图">
        {available.map(([key, name]) => (
          <button
            type="button"
            key={key}
            aria-pressed={section === key}
            onClick={() => setSelected(key)}
            className="flex-1 whitespace-nowrap rounded-lg px-1 py-2 text-xs font-medium text-slate-600 hover:text-moss aria-pressed:bg-white aria-pressed:text-moss aria-pressed:shadow-xs"
          >
            {name}
          </button>
        ))}
      </div>
      <div className="mt-3 space-y-2 text-xs leading-5 text-slate-600 tabular-nums [overflow-wrap:anywhere] [&>article]:rounded-2xl [&>article]:bg-slate-50 [&>article]:p-3 [&_h3]:text-[13px] [&_h3]:font-semibold [&_h3]:text-ink">
        {!society[section]?.length && <p>暂无{title}记录</p>}
        {section === "businesses" && society.businesses?.map((shop) => {
          const office = locations.find((place) => place.id === shop.location_id)?.location_type === "office";
          return (
            <article key={shop.id}>
              <h3>{shop.name}</h3>
              {office ? (
                <p>按工作时长结算 · 无库存</p>
              ) : (
                <p>
                  单价 {money(shop.price)} · 库存 {shop.stock ?? "—"}
                  {shop.closing_hour != null && ` · ${shop.closing_hour}:00 打烊`}
                </p>
              )}
              <Amounts values={{
                资金: shop.balance, [office ? "服务收入" : "销售额"]: shop.sales, 经营成本: shop.costs,
                工资: shop.wages, 欠薪: shop.arrears,
              }} />
              {!office && shop.visitors != null && (
                <div className="mt-2 border-t border-slate-200 pt-2">
                  <p className="flex flex-wrap gap-x-3 font-medium text-ink">
                    <span>到店 {shop.visitors}</span>
                    <span>接待 {shop.served ?? "—"}</span>
                    <span>流失 {shop.lost ?? "—"}</span>
                  </p>
                  <p>累计等候 {shop.wait_minutes ?? "—"} 分钟</p>
                  {!!shop.meal_sales && <p>其中配餐 {money(shop.meal_sales)}</p>}
                  {shop.outdoor_sales != null && <p>销售额中含外摆 {money(shop.outdoor_sales)}</p>}
                </div>
              )}
            </article>
          );
        })}
        {section === "residents" && society.residents?.map((resident) => (
          <article key={resident.id}>
            <h3>{person(resident.id)}</h3>
            <p>{resident.tier === "ordinary" ? "普通居民" : "核心居民"}</p>
            <Amounts values={{ 现金: resident.cash, 收入: resident.income, 支出: resident.spent, 欠薪: resident.arrears }} />
          </article>
        ))}
        {section === "issues" && society.issues?.map((issue) => (
          <article key={issue.id}>
            <h3>{issue.title} · {label(issue.status)}</h3>
            <p>{person(issue.proposer_id)} 提出 · 第 {issue.deadline} 步截止</p>
            <p className="my-2 flex flex-wrap gap-x-4 font-medium">
              <span className="text-emerald-700">支持 {issue.support}</span>
              <span className="text-amber-700">反对 {issue.oppose}</span>
              <span>弃权 {issue.abstain}</span>
            </p>
            <ul className="divide-y divide-slate-200">
              {issue.positions?.map((vote) => (
                <li key={vote.id} className="py-1">
                  <strong>{person(vote.id)}</strong> · {label(vote.stance)} {vote.reason}
                </li>
              ))}
            </ul>
            {issue.result && <p className="mt-2 text-moss">{label(issue.result)}</p>}
          </article>
        ))}
        {section === "contracts" && society.contracts?.slice().reverse()
          .sort((a, b) => Number(a.kind === "employment") - Number(b.kind === "employment"))
          .map((contract) => {
            const job = contract.kind === "employment";
            return (
              <article key={contract.id}>
                <h3>{label(contract.kind)} · {contract.status === "rejected" ? "已拒绝" : label(contract.status)}</h3>
                <p>
                  {job ? employer(contract.from_id) : person(contract.from_id)} → {person(contract.to_id)}
                  {" · "}第 {contract.due} 步到期
                </p>
                {job ? (
                  <p>工资 {money(contract.amount)} / 模拟分钟</p>
                ) : (
                  <Amounts values={{ 金额: contract.amount, 补偿: contract.compensation }} />
                )}
              </article>
            );
          })}
        {section === "projects" && society.projects?.map((p) => (
          <article key={p.id}>
            <h3>{p.name} · {Object.hasOwn(projectLabels, p.status) ? projectLabels[p.status] : "未知状态"}</h3>
            <p>{p.rights} · {person(p.proposer_id)} 提议</p>
            <p>第 {p.changed} 步 · {p.reason}</p>
            {p.decision && (
              <p className="my-2 rounded-lg bg-white px-2 py-1">
                <strong className="mr-2 text-moss">
                  {p.source === "llm" ? "模型建议" : p.source === "heuristic" ? "规则建议" : "公开建议"}
                </strong>
                {p.decision}
              </p>
            )}
            <p>{p.width} × {p.depth} cm · 通道 {p.clearance} cm</p>
            {(p.site === 0 || p.site === 1) && (
              <p>候选地 {p.site === 1 ? "B" : "A"} · 投诉 {p.complaints ?? "—"} 次 · 迁移 {p.moves ?? "—"} 次</p>
            )}
            <Amounts values={{ 预算: p.cost, 已付: p.paid, 其中人工: p.labor }} />
            {p.worker_id && <p>施工人 {person(p.worker_id)}</p>}
            {p.seats > 0 && (
              <p>座位 {p.users.length} / {p.seats} · 累计 {p.visits} 人次 {p.users.map(person).join("、")}</p>
            )}
            {p.until > (tick ?? 0) && <p>试用至第 {p.until} 步</p>}
            {p.positions.length > 0 && (
              <details>
                <summary>赞成 {p.support} · 反对 {p.oppose} · 弃权 {p.abstain}</summary>
                {p.positions.map((v) => (
                  <p key={v.id}>{person(v.id)} · {label(v.stance)} · {v.reason}</p>
                ))}
              </details>
            )}
          </article>
        ))}
        {section === "organizations" && society.organizations?.map((org) => (
          <article key={org.id}>
            <h3>{org.name} · {money(org.balance)}</h3>
            <p>{org.goal}</p>
            <ul className="mt-2 flex flex-wrap gap-2">
              {org.members?.map((member) => (
                <li key={member.id} className="rounded-lg bg-white px-2 py-1">
                  {person(member.id)} · {label(member.role)}
                </li>
              ))}
            </ul>
          </article>
        ))}
      </div>
    </section>
  );
}
