"use client";

import type { ReactNode } from "react";

interface EventLineProps {
  icon: ReactNode;
  color?: string;
  typeLabel?: string;
  description: string;
  timeLabel?: string;
  message?: string;
  badges?: ReactNode;
  muted?: boolean;
  className?: string;
}

/** 紧凑事件行：第一行主信息（图标+描述+时间），第二行仅放句中未含的增量。 */
export function EventLine({
  icon,
  color,
  typeLabel,
  description,
  timeLabel,
  message,
  badges,
  muted = false,
  className,
}: EventLineProps) {
  const hasSecondLine = Boolean(message || badges);
  return (
    <div
      className={`min-w-0 ${className ?? ""}`}
      style={color ? { borderLeft: `2px solid ${color}${muted ? "55" : ""}` } : undefined}
    >
      <div
        className="flex min-w-0 items-center gap-2 pl-2"
        title={typeLabel ? `${typeLabel} · ${description}` : description}
      >
        <span className="shrink-0 text-sm" aria-hidden>
          {icon}
        </span>
        <p
          className={`min-w-0 flex-1 truncate text-[13px] leading-5 ${
            muted ? "text-slate-500" : "text-slate-700"
          }`}
        >
          {description}
        </p>
        {timeLabel && (
          <span className="shrink-0 text-[11px] tabular-nums text-slate-500">{timeLabel}</span>
        )}
      </div>
      {hasSecondLine && (
        <div className="mt-0.5 flex min-w-0 flex-wrap items-center gap-1.5 pl-7">
          {message && (
            <p
              className="min-w-0 flex-1 truncate text-xs italic leading-4 text-slate-500"
              title={message}
            >
              「{message}」
            </p>
          )}
          {badges}
        </div>
      )}
    </div>
  );
}
