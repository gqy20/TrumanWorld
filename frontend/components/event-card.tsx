"use client";

import { motion, useReducedMotion } from "framer-motion";
import {
  EVENT_CONVERSATION_JOINED,
  EVENT_CONVERSATION_STARTED,
  EVENT_SPEECH,
  EVENT_TALK,
} from "@/lib/simulation-protocol";
import type { WorldEvent } from "@/lib/types";
import { describeWorldEvent, getEventExplanations, getEventMeta } from "@/lib/event-utils";
import { EventLine } from "@/components/event-line";

interface EventCardProps {
  event: WorldEvent;
  index: number;
  isLatest: boolean;
  agentNameMap: Record<string, string>;
  locationNameMap: Record<string, string>;
  simTime?: string; // formatted HH:MM simulation time for this event's tick
}

export function EventCard({
  event,
  index,
  isLatest,
  agentNameMap,
  locationNameMap,
  simTime,
}: EventCardProps) {
  const config = getEventMeta(event.event_type);
  const isConversationStructure =
    event.event_type === EVENT_CONVERSATION_STARTED ||
    event.event_type === EVENT_CONVERSATION_JOINED;

  const description = describeWorldEvent(event, agentNameMap, locationNameMap);
  const explanations = getEventExplanations(event);
  const messageText = event.payload.message;
  const importance = event.importance;
  const hasMessage = typeof messageText === "string" && messageText.length > 0;
  const showTalkHint =
    (event.event_type === EVENT_TALK || event.event_type === EVENT_SPEECH) && !hasMessage;
  const targetName = event.target_agent_id
    ? agentNameMap[event.target_agent_id] || event.target_agent_id
    : null;
  // 描述句已含主体/地点/动作，chips 只补句中未出现的增量实体
  const showTargetTag = Boolean(targetName) && !description.includes(targetName as string);
  const isLowImportance = event.event_type === "work" || event.event_type === "rest";
  const reduceMotion = useReducedMotion();

  const badges =
    showTargetTag || explanations.length > 0 || (importance != null && importance >= 0.8) ? (
      <>
        {showTargetTag && (
          <span className="shrink-0 rounded-full border border-rose-100 bg-rose-50 px-2 py-0.5 text-[10px] text-rose-700">
            → {targetName}
          </span>
        )}
        {explanations.map((item, idx) => (
          <ExplanationBadge key={`${item.kind}-${idx}`} item={item} />
        ))}
        {importance != null && importance >= 0.8 && (
          <span className="shrink-0 rounded-full bg-amber-100 px-1.5 py-0.5 text-[10px] text-amber-700">
            ⭐ {importance}
          </span>
        )}
      </>
    ) : undefined;

  return (
    <motion.div
      layout
      initial={reduceMotion ? false : { opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      exit={reduceMotion ? undefined : { opacity: 0, y: -8 }}
      transition={
        reduceMotion
          ? { duration: 0 }
          : {
              delay: index * 0.03,
              type: "spring",
              stiffness: 400,
              damping: 28,
            }
      }
      className={`
        relative rounded-xl border px-3 py-2 text-sm
        transition-shadow hover:shadow-xs
        ${
          isConversationStructure
            ? "border-slate-100 bg-slate-50/70"
            : "border-slate-200 bg-white"
        }
        ${isLatest ? "ring-1 ring-offset-1" : ""}
      `}
      style={{
        boxShadow:
          isLatest && !isConversationStructure ? `0 4px 14px ${config.color}18` : undefined,
      }}
    >
      <EventLine
        icon={config.icon}
        color={isConversationStructure ? `${config.color}88` : config.color}
        typeLabel={config.label}
        description={description}
        timeLabel={`T${event.tick_no}${simTime ? ` · ${simTime}` : ""}`}
        message={hasMessage ? (messageText as string) : showTalkHint ? "正在交谈中..." : undefined}
        badges={badges}
        muted={isLowImportance}
      />
    </motion.div>
  );
}

function ExplanationBadge({
  item,
}: {
  item: { kind: "relationship" | "risk"; text: string; tone: "rose" | "amber" | "sky" };
}) {
  const toneClasses = {
    rose: "bg-rose-50 text-rose-700 border border-rose-100",
    amber: "bg-amber-50 text-amber-700 border border-amber-100",
    sky: "bg-sky-50 text-sky-700 border border-sky-100",
  };

  return (
    <span className={`shrink-0 rounded-full px-2 py-0.5 text-[10px] ${toneClasses[item.tone]}`}>
      {item.text}
    </span>
  );
}
