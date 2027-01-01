/**
 * The More page's League rules row in the week before the trade deadline or the playoffs:
 * "Trade deadline Tuesday" (issue #2983). The dates are kept a league (last-answer.ts) when
 * the rules page reads them; where none are kept, the list asks once, in the season.
 */
import { useEffect, useState } from "preact/hooks";

import type { DateRow } from "../core/api.gen";
import { answerId, keepId, ownerKnown, type Whose } from "./kept";
import { isSeasonOn } from "./kickoff";
import { keepAnswer, lastAnswer } from "./last-answer";
import { espnLeagueNow, loadChoice } from "./load";
import { soonLine } from "./season-soon";
import type { TabProps } from "./types";
import { unwatched } from "./gone-watch";

const WHAT = "season-dates";
const MAX_AGE_MS = 14 * 86_400_000;

const looksLikeDates = (body: unknown): body is readonly DateRow[] =>
  Array.isArray(body) &&
  body.every(
    (row: unknown) =>
      typeof row === "object" && row !== null && typeof (row as DateRow).key === "string",
  );

type Reader = Pick<TabProps, "storage" | "token" | "platform">;

function whoseIs(reader: Reader, leagueId: string): Whose {
  const { storage, token, platform } = reader;
  const username = platform === "sleeper" ? (loadChoice(storage)?.username ?? null) : null;
  return { storage, token, platform, leagueId, username };
}

export function keepDates(
  reader: Reader & Pick<TabProps, "now">,
  leagueId: string,
  dates: readonly DateRow[],
): void {
  const whose = whoseIs(reader, leagueId);
  const keep = (): void => {
    const id = keepId(whose, WHAT);
    if (id !== null) keepAnswer(whose.storage, id, dates, reader.now());
  };
  const wait = ownerKnown(whose);
  if (wait === null) keep();
  else void wait.then(keep);
}

function kept(whose: Whose, now: number): readonly DateRow[] | null {
  const id = answerId(whose, WHAT);
  return (id && lastAnswer(whose.storage, id, MAX_AGE_MS, now, looksLikeDates)?.body) ?? null;
}

const saving = (): boolean =>
  (globalThis.navigator as { connection?: { saveData?: boolean } } | undefined)?.connection
    ?.saveData === true;

/** The leagues this visit has asked about, so a failure is not asked for again. */
const asked = new WeakMap<object, Set<string>>();

type Asker = Reader & Pick<TabProps, "now" | "serverUrl" | "fetch">;

async function ask(reader: Asker, leagueId: string): Promise<boolean> {
  const { storage, token, platform, serverUrl, fetch, now } = reader;
  const whose = whoseIs(reader, leagueId);
  await ownerKnown(whose);
  const done = asked.get(storage) ?? new Set<string>();
  asked.set(storage, done);
  const league = `${platform}:${leagueId}:${token}`;
  if (keepId(whose, WHAT) === null || done.has(league) || kept(whose, now()) !== null) return false;
  done.add(league);
  const { loadRules } = await import("./rules-load");
  const read = await loadRules(unwatched(fetch), serverUrl, token, platform, leagueId);
  if (read.kind !== "ok") return false;
  keepDates(reader, leagueId, read.rules.dates);
  return true;
}

/** The row's line for the chosen league, `null` most weeks. */
export function useDatesLine(
  reader: Asker,
  rows: readonly { readonly page: string }[],
): string | null {
  const { storage, platform, now } = reader;
  const wanted = rows.some(({ page }) => page === "rules");
  const [, setRead] = useState(false);
  const leagueId =
    platform === "yahoo"
      ? null
      : platform === "espn"
        ? espnLeagueNow(storage)
        : (loadChoice(storage)?.leagueId ?? null);
  useEffect(() => {
    if (!wanted || leagueId === null || !isSeasonOn(now()) || saving()) return;
    ask(reader, leagueId).then(
      (read) => {
        if (read) setRead(true);
      },
      () => undefined,
    );
  }, [wanted, leagueId]);
  if (leagueId === null) return null;
  const dates = kept(whoseIs(reader, leagueId), now());
  return dates === null ? null : soonLine(dates, now());
}
