"use client";

import { useEffect, useMemo, useRef, useState } from "react";

import type {
  SceneBubble,
  SceneMoveTrail,
  SceneWorld,
} from "@/lib/world-scene-adapter";

export type ActiveVoxelStageEvents = {
  bubbles: SceneBubble[];
  moveTrails: SceneMoveTrail[];
};

export const VOXEL_BUBBLE_TTL_MS = 9000;
export const VOXEL_MOVE_TRAIL_TTL_MS = 7000;

const MAX_ACTIVE_BUBBLES = 4;
export const PAGE_DURATION_MS = 3500;

export function speechPages(text: string) {
  const pages: string[] = [];
  let line = "";
  for (const char of text.replace(/\s+/g, " ")) {
    line += char;
    if (line.length >= 26 || (line.length >= 10 && /[。？！.!?]/.test(char))) {
      pages.push(line.trim());
      line = "";
    }
  }
  if (line.trim()) pages.push(line.trim());
  return pages;
}

function latestTurns({ bubbles, tick }: SceneWorld) {
  const speakers = new Set<string>();
  const conversations = new Set<string>();
  return bubbles.filter(({ speakerAgentId, conversationId, tick: turnTick }) => {
    if (tick !== undefined && turnTick !== tick) return false;
    if (conversationId && conversations.has(conversationId)) return false;
    if (conversationId) conversations.add(conversationId);
    if (speakerAgentId && speakers.has(speakerAgentId)) return false;
    if (speakerAgentId) speakers.add(speakerAgentId);
    return true;
  }).slice(0, MAX_ACTIVE_BUBBLES);
}
const MAX_ACTIVE_MOVE_TRAILS = 1;
const MAX_SEEN_EVENT_KEYS = 2048;

export function useActiveVoxelStageEvents(sceneWorld: SceneWorld): ActiveVoxelStageEvents {
  const [activeKeys, setActiveKeys] = useState<Set<string>>(() => new Set());
  const seenKeysRef = useRef<Set<string>>(collectEventKeys(sceneWorld));
  const timersRef = useRef<Map<string, ReturnType<typeof setTimeout>>>(new Map());
  const runIdRef = useRef(sceneWorld.runId);

  useEffect(() => {
    if (runIdRef.current === sceneWorld.runId) return;
    timersRef.current.forEach((timer) => clearTimeout(timer));
    timersRef.current.clear();
    seenKeysRef.current = collectEventKeys(sceneWorld);
    runIdRef.current = sceneWorld.runId;
    setActiveKeys(new Set());
  }, [sceneWorld]);

  useEffect(() => {
    const visibleCandidates = [
      ...latestTurns(sceneWorld).map((bubble) => ({
        key: eventKey("bubble", bubble.id),
        ttlMs: Math.max(VOXEL_BUBBLE_TTL_MS, speechPages(bubble.text).length * PAGE_DURATION_MS),
      })),
      ...sceneWorld.moveTrails.slice(0, MAX_ACTIVE_MOVE_TRAILS).map((trail) => ({
        key: eventKey("move", trail.id),
        ttlMs: VOXEL_MOVE_TRAIL_TTL_MS,
      })),
    ];
    const unseenCandidates = visibleCandidates.filter(
      (candidate) => !seenKeysRef.current.has(candidate.key),
    );

    rememberEventKeys(seenKeysRef.current, collectEventKeys(sceneWorld));
    if (unseenCandidates.length === 0) return;

    setActiveKeys((current) => {
      const next = new Set(current);
      unseenCandidates.forEach((candidate) => next.add(candidate.key));
      return next;
    });

    unseenCandidates.forEach((candidate) => {
      const timer = setTimeout(() => {
        setActiveKeys((current) => {
          if (!current.has(candidate.key)) return current;
          const next = new Set(current);
          next.delete(candidate.key);
          return next;
        });
        timersRef.current.delete(candidate.key);
      }, candidate.ttlMs);
      timersRef.current.set(candidate.key, timer);
    });
  }, [sceneWorld]);

  useEffect(
    () => () => {
      timersRef.current.forEach((timer) => clearTimeout(timer));
      timersRef.current.clear();
    },
    [],
  );

  return useMemo(
    () => ({
      bubbles: latestTurns(sceneWorld).filter((bubble) =>
        activeKeys.has(eventKey("bubble", bubble.id)) ||
        (!sceneWorld.isRunning && bubble.tick !== undefined && bubble.tick === sceneWorld.tick)
      ),
      moveTrails: sceneWorld.moveTrails
        .slice(0, MAX_ACTIVE_MOVE_TRAILS)
        .filter((trail) => activeKeys.has(eventKey("move", trail.id))),
    }),
    [activeKeys, sceneWorld],
  );
}

function eventKey(kind: "bubble" | "move", id: string): string {
  return `${kind}:${id}`;
}

function collectEventKeys(sceneWorld: SceneWorld): Set<string> {
  return new Set([
    ...sceneWorld.bubbles.map((bubble) => eventKey("bubble", bubble.id)),
    ...sceneWorld.activeMovements.map((trail) => eventKey("move", trail.id)),
    ...sceneWorld.moveTrails.map((trail) => eventKey("move", trail.id)),
  ]);
}

function rememberEventKeys(seenKeys: Set<string>, currentKeys: Set<string>): void {
  currentKeys.forEach((key) => seenKeys.add(key));
  while (seenKeys.size > MAX_SEEN_EVENT_KEYS) {
    const oldestKey = seenKeys.values().next().value;
    if (typeof oldestKey !== "string") return;
    seenKeys.delete(oldestKey);
  }
}
