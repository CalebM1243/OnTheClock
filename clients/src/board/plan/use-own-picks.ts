import { useEffect, useState } from "preact/hooks";
import { loadDraftDay } from "../../league/draft-day";
import { SLEEPER_USER_KEY } from "../../site/league-link";
import type { LeagueSetup } from "../../site/league-setup";
import type { TextStore } from "../../dashboard/remembered";
import type { PlanServer } from "./load";

/** The person's picks as Sleeper has them, traded ones counted; `undefined` until then. */
export function useOwnPicks(
  setup: LeagueSetup,
  server: PlanServer,
  storage: TextStore,
): readonly number[] | undefined {
  const [own, setOwn] = useState<{ id: string; picks: readonly number[] }>();
  const id = setup.source.kind === "sleeper" ? setup.source.id : "";
  useEffect(() => {
    const user = storage.getItem(SLEEPER_USER_KEY) ?? "";
    if (id === "" || user === "") return;
    let open = true;
    const league = { kind: "sleeper" as const, id, user };
    void loadDraftDay({ ...server, storage, now: Date.now, league }).then((day) => {
      if (open && day?.myPicks !== undefined) setOwn({ id, picks: day.myPicks });
    });
    return () => void (open = false);
  }, [id, server.serverUrl, server.token]);
  return own?.id === id ? own.picks : undefined;
}
