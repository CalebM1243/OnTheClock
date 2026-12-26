/** After a practice draft: the way back to the league. */
import type { JSX } from "preact";

import { Icon } from "../site/Icon";
import { loadSetupWithLeague } from "../site/league-link";
import { daysBetween, leagueKey, loadReady } from "../site/ready";

interface Store {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
}

const inDays = (days: number): string | null => {
  if (days < 0) return null;
  return days === 0
    ? "your draft is today"
    : `your draft is in ${days} day${days === 1 ? "" : "s"}`;
};

/** What comes next for the league in "Your league": its draft, its week, or connecting one. */
export function nextStep(storage: Store, now: number) {
  const { source } = loadSetupWithLeague(storage);
  const key = leagueKey(source);
  const facts = loadReady(storage).facts[key ?? ""];
  if (source.kind === "typed") return { title: "Connect your league", line: null };
  if (facts?.drafted === true) return { title: "See your week", line: null };
  const date = facts?.dateMs ?? null;
  return {
    title: `Back to ${source.name ?? "your league"}`,
    line: date === null ? null : inDays(daysBetween(now, date)),
  };
}

export function NextRow({ storage }: { readonly storage: Store }): JSX.Element {
  const { title, line } = nextStep(storage, Date.now());
  return (
    <a class="otp-next" href="../league/">
      <span>
        <strong>{title}</strong>
        {line === null ? null : <small>{line}</small>}
      </span>
      <Icon name="chevron-right" />
    </a>
  );
}
