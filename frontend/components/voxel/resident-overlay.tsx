"use client";

import { AnimatePresence, motion, useIsPresent } from "framer-motion";
import { Fragment, type ComponentProps, useEffect, useRef, useState } from "react";
import type { SceneBubble, SceneWorld } from "@/lib/world-scene-adapter";
import { PAGE_DURATION_MS, speechPages } from "./use-stage-events";

type Anchor = { id: string; x: number; y: number };
export type Projection = { points: Anchor[]; width: number; height: number; zoom: number };
export type DisplayMode = "电影" | "沉浸" | "观察" | "导演";
type Props = {
  projection: Projection;
  world: SceneWorld;
  bubbles: SceneBubble[];
  selected?: string | null;
  mode: DisplayMode;
  prefersReducedMotion?: boolean;
  onAgentClick?: (id: string) => void;
};

const actions = {
  idle: "闲暇", working: "工作", talking: "交谈", resting: "休息", moving: "行走",
};

type Box = { left: number; top: number; width: number; height: number };

function layout({ projection, world, bubbles, selected, mode }: Props) {
  const { width, height, points, zoom } = projection;
  // The whole island fits at zoom 1. Agent and location presets start at 1.38.
  const overview = zoom <= 1.1;
  const limit = overview ? Math.max(2, Math.min(5, Math.floor(width / 220), Math.floor(height / 115))) : Infinity;
  const candidates = points.flatMap((point) => {
    const agent = world.agents.find((a) => a.id === point.id);
    const turn = bubbles.find((b) => (agent ? b.speakerAgentId : b.id) === point.id);
    if (!agent && !turn) return [];
    const focus = point.id === selected;
    const listens = bubbles.some((b) => b.listenerId === point.id);
    const reaction = agent?.reaction?.label;
    const note = mode === "导演" && world.directorAccess ? agent?.directorNote : undefined;
    const priority = focus ? 6 : turn ? 5 : reaction ? 4 : listens ? 3 : agent?.activity ? 2 : 1;
    if (mode === "电影" || (mode === "沉浸" && priority < 3)) return [];
    const compact = overview && !focus;
    const speech = turn && !compact;
    const name = agent?.name ?? turn?.speakerName;
    const status = turn ? "交谈" : reaction ?? (listens ? "倾听" : undefined) ??
      agent?.activity?.label ?? (agent && actions[agent.status]);
    const progress = !turn && !listens && !reaction ? agent?.activity?.progress : undefined;
    return [{
      point, name, priority, focus, turn, speech, note: compact ? undefined : note, status, progress, listens, reaction, compact,
      marker: agent?.activity?.marker,
      width: Math.min(width - 16, compact ? 100 : speech ? 226 : note ? 194 : listens && !reaction ? 116 : 146),
      height: compact ? 28 : (speech ? 94 : 34) + (note ? 19 : 0),
    }];
  }).sort((a, b) => b.priority - a.priority);

  const placed: Box[] = [];
  return candidates.flatMap((item) => {
    if (placed.length >= limit) return [];
    const { point, width: w, height: h } = item;
    // Keep the bottom toolbar and other residents' faces clear.
    for (const lift of [0, 42, 102, -h - 56]) {
      for (const offset of [0, -w * 0.65, w * 0.65]) {
        const left = Math.max(8, Math.min(width - w - 8, point.x - w / 2 + offset));
        const top = Math.min(height - h - 58, Math.max(8, point.y - h - 14 - lift));
        if (top < 8 || (left < 340 && top < 56) || placed.some((box) =>
          left < box.left + box.width + 5 && left + w + 5 > box.left &&
          top < box.top + box.height + 5 && top + h + 5 > box.top
        )) continue;
        if (points.some((p) => p.x > left - 9 && p.x < left + w + 9 &&
          p.y + 30 > top && p.y < top + h)) continue;
        placed.push({ left, top, width: w, height: h });
        return [{ ...item, left, top, pin: Math.max(left + 18, Math.min(left + w - 18, point.x)) }];
      }
    }
    return [];
  });
}

function Speech({ text }: { text: string }) {
  const pages = speechPages(text);
  const [page, setPage] = useState(0);
  useEffect(() => {
    if (page + 1 >= pages.length) return;
    const timer = setTimeout(() => setPage(page + 1), PAGE_DURATION_MS);
    return () => clearTimeout(timer);
  }, [page, pages.length]);
  return (
    <>
      {pages.length > 1 && <span className="absolute top-2 right-4 text-xs">{page + 1}/{pages.length}</span>}
      <span className="block break-all text-sm leading-[19px] font-medium">{pages[page]}</span>
    </>
  );
}

function ResidentButton({ onClick, style, ...props }: ComponentProps<typeof motion.button>) {
  const present = useIsPresent();
  return <motion.button {...props} disabled={!present} aria-hidden={!present}
    onClick={present ? onClick : undefined}
    style={{ ...style, pointerEvents: present ? "auto" : "none", zIndex: present ? 1 : 0 }}
    initial={{ opacity: 0, y: 5, scale: 0.97 }}
    animate={{ opacity: 1, y: 0, scale: 1 }}
    transition={{ duration: 0.18, ease: "easeOut" }}
    exit={{ opacity: 0, y: -4, transition: { duration: 0.14, ease: "easeIn" } }}
  />;
}

export function ResidentOverlay(props: Props) {
  const { world, onAgentClick, prefersReducedMotion } = props;
  const Presence = prefersReducedMotion ? Fragment : AnimatePresence;
  const Tag = prefersReducedMotion ? "button" : ResidentButton;
  const [history, setHistory] = useState<SceneBubble[]>([]);
  const dialog = useRef<HTMLDialogElement>(null);
  const items = layout(props);
  return (
    <div className="pointer-events-none absolute inset-0">
      <svg className="absolute h-full w-full" aria-hidden="true">
        {items.map(({ point, pin, top, height }) => (
          <g key={point.id} fill="#f3d18b">
            <path d={`M ${pin} ${top > point.y ? top : top + height} L ${point.x} ${point.y}`} stroke="#f3d18b" strokeWidth="1.5" />
            <circle cx={point.x} cy={point.y} r="2.5" />
          </g>
        ))}
      </svg>
      <Presence key={`${world.runId}:${props.mode}:${!!world.directorAccess}`}>
      {items.map(({ point, turn, speech, name, status, progress, listens, focus, compact,
        note, marker, reaction, left, top, width, height, pin }) => {
        const light = speech || focus;
        const label = [name, turn?.text ?? status, turn && reaction, note,
          progress != null && `进度 ${Math.round(progress * 100)}%`].filter(Boolean).join("，");
        return (
          <Tag key={turn ? `turn:${turn.id}` : `agent:${point.id}`} type="button" aria-label={label} title={label}
            className={`pointer-events-auto absolute flex cursor-pointer flex-col justify-center border border-[#e3c17f] shadow-lg hover:brightness-110 focus-visible:outline-2 focus-visible:outline-white ${compact ? "px-2" : "px-3"} ${
              speech ? "items-start rounded-2xl text-left" : "items-center rounded-full"
            } ${light ? "bg-[#fff5da] text-[#113c3c]" : "bg-[#103c40]/95 text-[#fff6df]"}`}
            style={{ left, top, width, height }}
            onClick={() => {
              if (!turn) return onAgentClick?.(point.id);
              setHistory(turn.conversationId
                ? world.bubbles.filter((b) => b.conversationId === turn.conversationId).reverse()
                : [turn]);
              dialog.current?.showModal();
            }}>
            <span className={`flex max-w-full items-center gap-2 ${speech ? "pr-9 text-sm" : "text-xs"}`}>
              {!turn && !listens && !reaction && marker && <span aria-hidden="true">{marker}</span>}
              <b className="truncate">{name}</b>
              {turn && reaction && !compact && <span className="truncate text-xs">{reaction}</span>}
              {!speech && <span className={`max-w-20 truncate ${light ? "text-[#79501d]" : "text-[#ffdb91]"}`}>
                {turn || (listens && !reaction) ? "•••" : compact ? reaction?.[0] : status}
              </span>}
            </span>
            {speech && turn && <Speech text={turn.text} />}
            {note && <span className="block w-full truncate text-xs">{note}</span>}
            {progress != null && (
              <span className="absolute inset-x-5 bottom-1 h-0.5 bg-[#ad9255]/40">
                <span className="block h-full bg-[#efb442]" style={{ width: `${Math.min(1, Math.max(0, progress)) * 100}%` }} />
              </span>
            )}
            {speech && <span aria-hidden="true" className={`absolute size-3 rotate-45 border-[#e3c17f] bg-[#fff5da] ${
              top > point.y ? "-top-1.5 border-l border-t" : "-bottom-1.5 border-r border-b"}`}
              style={{ left: pin - left - 6 }} />}
          </Tag>
        );
      })}
      </Presence>
      <dialog ref={dialog} aria-label="公开对话" onClose={() => setHistory([])}
        className="pointer-events-auto m-auto max-h-[70vh] w-[min(26rem,90vw)] rounded-2xl bg-[#fff5da] p-5 text-[#113c3c] shadow-xl backdrop:bg-black/40">
        <form method="dialog" className="flex items-center justify-between">
          <strong>公开对话</strong><button className="p-2 text-sm underline">关闭</button>
        </form>
        {history.map((turn) => (
          <p key={turn.id} className="my-3 text-sm leading-6 break-words">
            <button className="mr-2 font-bold underline" disabled={!turn.speakerAgentId}
              onClick={() => {
                dialog.current?.close();
                if (turn.speakerAgentId) onAgentClick?.(turn.speakerAgentId);
              }}>{turn.speakerName}</button>{turn.text}
          </p>
        ))}
      </dialog>
    </div>
  );
}
