/**
 * Whether a free player would help this team, and who would go for him (issue #1603): the
 * answer the Waivers page would give, for any player, in a line or two of his view. It is
 * worked out on the server as a move there is (`SwapAnswer`); nothing is added to it here.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { SwapAnswer, WaiverAdvice, WaiverStream } from "../core/api.gen";
import { knownPlay } from "../league/kind";
import { howToAdd, pickupMove, signed, streamMove } from "../league/move-row";
import { type RowTag, Tag, toneClass } from "../league/PlayerRow";
import { nextWeeks } from "../league/weeks";
import type { LoadedPlayer, PlayerPlace } from "./load";
import { withNames, type Named } from "./Tap";
import { loadSwap, shownAdvice } from "./load-swap";

export interface HelpWords {
  readonly line: string;
  /** What he adds, beside the line ("+7.3 pts"), and over which weeks. */
  readonly points: string | null;
  readonly span: string | null;
  readonly under: string | null;
  /** Who `under` names, to open from there. */
  readonly who?: readonly (Named | null | undefined)[];
  /** How he can be had, for a player worth having. */
  readonly tag?: RowTag | undefined;
}

/** Who makes room for him, as the Waivers rows say it. */
function room(answer: SwapAnswer): string {
  if (answer.toIr !== null) return `Move ${answer.toIr.name} to IR`;
  return answer.drop !== null ? `Drop ${answer.drop.name}` : "Into an open spot";
}

/** For whom a small gain would be, or where it would go. */
function small(answer: SwapAnswer): string {
  const instead =
    answer.toIr === null && answer.drop !== null ? `For ${answer.drop.name}` : room(answer);
  return `Under what we'd suggest. ${instead}.`;
}

function noHelp(answer: SwapAnswer, scores: boolean): HelpWords {
  const { position } = answer.add;
  // Hurt or done for the year, he is no worse than your players: he just won't play.
  const why = scores
    ? position === null
      ? null
      : `Your players at ${position} are as good or better.`
    : "No points are expected from him in the weeks we count.";
  return { line: "He wouldn't help your lineup", points: null, span: null, under: why };
}

/** The answer in words; null where there is none to give (a team that is out, a player whose
 * worth can't be told). `scores`: points are expected from him in some week that counts. */
export function helpWords(answer: SwapAnswer, scores = true): HelpWords | null {
  const { gain, allowed, clearsFloor } = answer;
  if (!allowed) {
    if (gain === null) return null;
    const [why] = answer.reasons;
    return { line: "He can't be added", points: null, span: null, under: why ?? null };
  }
  if (gain === null || gain <= 0) return noHelp(answer, scores);
  const worth = { points: signed(gain), span: nextWeeks(answer.weeks) };
  const [tag] = howToAdd(answer.addable, answer.add.name);
  const who = [answer.toIr, answer.drop];
  if (clearsFloor === true)
    return { line: "Worth adding", ...worth, under: room(answer), who, tag };
  // A guillotine league's own rule has no least gain to be under.
  if (clearsFloor === null)
    return { line: "He would help", ...worth, under: room(answer), who, tag };
  return { line: "A small help", ...worth, under: small(answer), who };
}

/** A player the Waivers page lists, in his row's own words: its gain counts the moves listed
 * above it, which the answer about him alone doesn't. */
export function rowWords(advice: WaiverAdvice, playerId: string): HelpWords | null {
  const pickup = advice.moves.find((move) => move.add.playerId === playerId);
  const stream = advice.streams.find((it) => it.add.playerId === playerId);
  const it = pickup ?? stream;
  if (it === undefined) return null;
  const { points, span, second } =
    pickup === undefined ? streamMove(it as WaiverStream) : pickupMove(pickup, advice, Date.now());
  const full = pickup === undefined && stream?.needsDrop === true;
  const under = second?.text ?? (full ? "Drop someone to make room" : "Into an open spot");
  const [tag] = howToAdd(it.addable, it.add.name, it.claimRuns);
  const who = pickup === undefined ? [] : [pickup.drop, pickup.toIr];
  return { line: "Worth adding", points, span, under, who, tag };
}

/** In a best ball league the site picks the lineup, and the Waivers page has no such rows. */
function bestBall(place: Partial<PlayerPlace>): boolean {
  const { platform, storage } = place;
  if (platform === undefined || storage === undefined) return false;
  const play = knownPlay({ storage, platform });
  return play === "best" || play === "settled";
}

type Ready = Extract<LoadedPlayer, { kind: "ok" }>;

export function WouldHelp(props: {
  readonly place: Partial<PlayerPlace> & { readonly player: { readonly playerId: string } };
  readonly loaded: Ready;
  /** Holds the place until the answer is in. */
  readonly waiting: JSX.Element;
}): JSX.Element | null {
  const { place, loaded } = props;
  const { ahead } = loaded.view;
  const { playerId } = place.player;
  const [words, setWords] = useState<HelpWords | "waiting" | null>(() => {
    if (bestBall(place)) return null;
    const advice = shownAdvice(place as PlayerPlace, loaded.leagueId);
    if (advice === null) return "waiting";
    return advice.addsOff === true ? null : (rowWords(advice, playerId) ?? "waiting");
  });
  useEffect(() => {
    if (words !== "waiting") return undefined;
    let live = true;
    const scores = ahead?.weeks.some((week) => week.points > 0) !== false;
    void loadSwap(place as PlayerPlace, loaded.leagueId, playerId).then((got) => {
      if (live) setWords(got === null ? null : helpWords(got, scores));
    });
    return () => {
      live = false;
    };
  }, []);
  if (words === null) return null;
  if (words === "waiting") return props.waiting;
  const { tag } = words;
  return (
    <section class="otv-help" role="status" aria-label="Would he help you?">
      <p class="otv-help-line">
        <span>
          {words.line}
          {words.points !== null && (
            <>
              : <span class={toneClass(words.points).trim()}>{words.points}</span>
            </>
          )}
        </span>{" "}
        {words.span !== null && <small>{words.span}</small>}
      </p>
      {words.under !== null && (
        <p class="otv-help-under">
          <span>{withNames(words.under, words.who ?? [])}</span>{" "}
          {tag !== undefined && <Tag {...tag} />}
        </p>
      )}
    </section>
  );
}
