/**
 * Said under "Your league" on the draft prep pages while the season is on (issue #1708): in
 * October their lists of players look like this week's rankings, and aren't. It goes by what
 * this browser already keeps of the league's draft and asks for nothing new.
 * For a league whose season is over there is no week to see: it points to the recap (#3006).
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { TextStore } from "../dashboard/remembered";
import { isSeasonOn } from "../league/kickoff";
import { leagueOver } from "../league/over-leagues";
import { useComeBack } from "./come-back";
import { knownUser, USERNAME } from "./LeagueBar";
import type { LeagueSetup } from "./league-setup";
import { leagueKey, loadReady, onReadySaved } from "./ready";

const DAY = 86_400_000;

type Source = LeagueSetup["source"];

/** Whether the league's draft is still ahead, by the newest thing kept of it. Nothing kept,
 * or a read from before a draft day that has since gone by, is "not known": `false`. */
export function draftAhead(storage: TextStore, source: Source, now: number): boolean {
  const key = leagueKey(source);
  if (key === null) return false;
  const facts = loadReady(storage).facts[key];
  if (facts === undefined) return false;
  const date = facts.dateMs ?? null; // a read with no date may leave it out
  if (date !== null && date > now) return true;
  if (facts.drafted) return false;
  return date === null || (facts.readAt ?? 0) >= date || now < date + DAY;
}

/** The League page at one of its tabs, for the league chosen here (league/deep-link.ts). */
export function tabAddress(
  tab: "lineup" | "waivers" | "recap",
  storage: TextStore,
  source: Source,
): string {
  const at = `/app/league/#${tab}`;
  if (source.kind === "espn") return `${at}/espn/${source.id}`;
  if (source.kind !== "sleeper") return at;
  // Without a username the page still turns to Sleeper, and keeps the league it knows.
  const user = knownUser(storage, source.id);
  return `${at}/sleeper/${source.id}${USERNAME.test(user) ? `/${user}` : ""}`;
}

export function DraftsOnly(props: {
  readonly setup: LeagueSetup;
  readonly storage: TextStore;
}): JSX.Element | null {
  const { storage } = props;
  const { source } = props.setup;
  const [, setSaved] = useState(0);
  useEffect(() => onReadySaved(() => setSaved((n) => n + 1)), []);
  useComeBack();
  const now = Date.now();
  if (!isSeasonOn(now) || draftAhead(storage, source, now)) return null;
  if (source.kind !== "typed" && leagueOver({ storage, platform: source.kind }, source.id)) {
    return (
      <p class="ots-drafts-only">
        <strong>Your season is over.</strong>{" "}
        <a href={tabAddress("recap", storage, source)}>See the season recap</a>.
      </p>
    );
  }
  return (
    <p class="ots-drafts-only">
      <strong>These pages are for drafts.</strong> For this week, see{" "}
      <a href={tabAddress("lineup", storage, source)}>Lineup</a> and{" "}
      <a href={tabAddress("waivers", storage, source)}>Waivers</a>.
    </p>
  );
}
