/** A league's kept goals, and the two ways to change them. */
import { useContext, useEffect, useState } from "preact/hooks";

import type { Goal, GoalsBody } from "../core/api.gen";
import { loadGoals, saveGoals, type GoalServer } from "./goals";
import { OnlyPages } from "./limit";

export interface Kept {
  readonly body: GoalsBody | null;
  /** The last change could not be saved. */
  readonly failed: boolean;
  readonly keep: (goal: Goal, season: number | null) => void;
  readonly remove: (goal: Goal) => void;
}

/** `league`: "espn:123"; `null` asks for nothing. */
export function useGoals(server: GoalServer, asked: string | null): Kept {
  // The sample league keeps nothing, so there is nothing to ask for.
  const league = useContext(OnlyPages) === null ? asked : null;
  const { fetch, serverUrl, token } = server;
  const [body, setBody] = useState<GoalsBody | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    setBody(null);
    setFailed(false);
    if (league === null) return undefined;
    let live = true;
    void loadGoals({ fetch, serverUrl, token }, league).then((got) => {
      if (live && got.kind === "ok") setBody(got.value);
    });
    return () => {
      live = false;
    };
  }, [serverUrl, fetch, token, league]);
  const save = (next: GoalsBody): void => {
    if (league === null) return;
    const before = body;
    setBody(next);
    setFailed(false);
    void saveGoals({ fetch, serverUrl, token }, league, next).then((got) => {
      if (got.kind === "ok") return;
      setBody(before);
      setFailed(true);
    });
  };
  return {
    body,
    failed,
    keep: (goal, season) =>
      save({ season, goals: [...(body?.goals.filter((g) => g.id !== goal.id) ?? []), goal] }),
    remove: (goal) =>
      save({ season: body?.season ?? null, goals: body?.goals.filter((g) => g !== goal) ?? [] }),
  };
}
