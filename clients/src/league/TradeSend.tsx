/**
 * Under the answer to a trade the person's own team would give in: how to send it (#3177),
 * with the names in front of them, the way to the league on ESPN, Sleeper or Yahoo, the offer
 * as one sentence to paste there, and "I offered this". The trade may also be one they were
 * sent, so a link says where that is answered. The app never sends or answers a trade itself.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { OfferOut, TradeAnalysisOut, TradePlayerOut, TradeSideOut } from "../core/api.gen";
import { headingOnceKept } from "../site/AgainButton";
import { CopyText } from "./CopyText";
import { GoLink, type Go } from "./GoLink";
import type { Platform } from "./load";
import { siteName } from "./platform-link";
import type { OffersState } from "./TradeOffers";
import { Faces, names } from "./TradePieces";

/** "A", "A and B", "A, B and C". */
function listed(players: readonly TradePlayerOut[]): string {
  const all = players.map((p) => p.name);
  const last = all.pop() ?? "nothing";
  return all.length === 0 ? last : `${all.join(", ")} and ${last}`;
}

/** The offer in one sentence, as the person would write it: no numbers, no app. */
export function offerSentence(you: TradeSideOut): string {
  return `I'll give you ${listed(you.gives)} for ${listed(you.gets)}.`;
}

/** How a trade is proposed on each site, as each site's help pages say it (read December
 * 2026): support.espn.com 115003850391, support.sleeper.com 3188802, help.yahoo.com
 * SLN6125. Nothing those pages don't say. */
export function sendSteps(platform: Platform, team: string): readonly string[] {
  if (platform === "espn")
    return [
      `Open ${team}'s page in your league.`,
      'Choose "Propose Trade".',
      "Pick the players you give and get, then submit.",
    ];
  if (platform === "yahoo")
    return [
      `Choose ${team} in your league.`,
      'Press "Propose Trade" beside a player you get.',
      'Pick who you give, then "Continue" and "Send Trade Proposal".',
    ];
  return [
    'In your league, open the "Team" tab and choose "Trade".',
    `Pick ${team}, then "Start Trade Proposal".`,
    "Pick the players you give and get.",
  ];
}

export function SendRow(props: {
  readonly analysis: TradeAnalysisOut;
  readonly offers: OffersState;
  readonly go: Go;
  /** The trade is worse for the person: nothing here is pushed. */
  readonly worse: boolean;
  /** No trade can be made any more: no steps are given. */
  readonly closed?: boolean;
}): JSX.Element | null {
  const { analysis, offers, go, worse, closed = false } = props;
  const [you, them] = analysis.sides;
  const back = useReturn();
  if (you === undefined || them === undefined) return null;
  const marked = markedAs(offers, you, them);
  const canMark = offers.offers?.available === true && marked === null;
  // Back from the league, saying so is the next step.
  const offered = canMark && back.returned && !worse;
  // The button goes once the mark is kept: the keyboard goes on from the card's heading.
  const mark = (event: Event): void => {
    const button = event.currentTarget as HTMLElement;
    const kept = offers.mark(markOf(analysis, you, them), "offered");
    headingOnceKept(button, kept, button.closest(".otl-send"));
  };
  const steps = !closed && marked === null;
  const answerThere = `Answer it in ${siteName(go.platform)}.`;
  return (
    <div class="otl-send">
      <h3>{steps ? `Send it to ${them.label}` : "Next"}</h3>
      {closed && <p class="otl-team-sub">Is it their offer? {answerThere}</p>}
      {steps && <How you={you} them={them} platform={go.platform} />}
      <Row
        you={you}
        go={go}
        plain={worse || offered}
        offered={offered}
        onGo={back.left}
        onMark={canMark ? mark : null}
      />
      {steps && (
        <details class="otl-answer-theirs">
          <summary>They sent you this? How to answer it</summary>
          <p class="otl-team-sub">{answerThere}</p>
        </details>
      )}
      <Kept marked={marked} problem={offers.problem} />
    </div>
  );
}

/** What was last said about this trade, and why it couldn't be saved. */
function Kept(props: {
  readonly marked: ReturnType<typeof markedAs>;
  readonly problem: string | null;
}): JSX.Element {
  const { marked, problem } = props;
  return (
    <>
      {marked !== null && (
        <p role="status">{MARKED[marked.status]} It's kept under "Your offers" in Find a trade.</p>
      )}
      {problem !== null && (
        <p class="otd-problem" role="alert">
          {problem}
        </p>
      )}
    </>
  );
}

/** The way to the league, the sentence to paste, and "I offered this". */
function Row(props: {
  readonly you: TradeSideOut;
  readonly go: Go;
  readonly plain: boolean;
  /** Back from the league: saying so is the next step. */
  readonly offered: boolean;
  readonly onGo: () => void;
  readonly onMark: ((event: Event) => void) | null;
}): JSX.Element {
  const { you, go, offered, onMark } = props;
  return (
    <div class="otl-send-row">
      <GoLink go={go} plain={props.plain} onGo={props.onGo} />
      <CopyText label="Copy the offer" name="The offer, ready to copy" text={offerSentence(you)} />
      {onMark !== null && (
        <button
          type="button"
          class="ot-btn"
          data-kind={offered ? "primary" : undefined}
          aria-label={`I offered this: ${names(you.gives, ", ")} for ${names(you.gets, ", ")}`}
          onClick={onMark}
        >
          I offered this
        </button>
      )}
    </div>
  );
}

/** Who goes each way, and what to press on the league's site. */
function How(props: {
  readonly you: TradeSideOut;
  readonly them: TradeSideOut;
  readonly platform: Platform;
}): JSX.Element {
  const { you, them, platform } = props;
  return (
    <>
      <div class="otl-send-lists">
        <div>
          <h4>You give</h4>
          <Faces players={you.gives} size="s" />
        </div>
        <div>
          <h4>You get</h4>
          <Faces players={you.gets} size="s" />
        </div>
      </div>
      <ol class="otl-send-steps">
        {sendSteps(platform, them.label).map((step) => (
          <li key={step}>{step}</li>
        ))}
      </ol>
      {you.dropped.length > 0 && <p class="otl-team-sub">You may be asked to drop someone.</p>}
    </>
  );
}

/** The offer as it is kept: who, what, and each side's points a week. */
function markOf(analysis: TradeAnalysisOut, you: TradeSideOut, them: TradeSideOut) {
  const weekly = (side: TradeSideOut): number =>
    Math.round((side.value / Math.max(analysis.weeksCounted, 1)) * 10) / 10;
  return {
    teamId: them.teamId,
    label: them.label,
    gives: you.gives.map((p) => p.playerId),
    gets: you.gets.map((p) => p.playerId),
    week: analysis.week,
    yourWeekly: weekly(you),
    theirWeekly: weekly(them),
  };
}

const MARKED = {
  offered: "Noted: you offered this.",
  accepted: "They accepted this.",
  refused: "They said no to this.",
} as const;

/** This same trade among the person's offers, once they said something happened with it. */
function markedAs(
  state: OffersState,
  you: TradeSideOut,
  them: TradeSideOut,
): (OfferOut & { status: keyof typeof MARKED }) | null {
  const same = (a: readonly TradePlayerOut[], b: readonly TradePlayerOut[]): boolean =>
    a.length === b.length && a.every((p) => b.some((q) => q.playerId === p.playerId));
  const found = state.offers?.offers.find(
    (o) => o.teamId === them.teamId && same(o.gives, you.gives) && same(o.gets, you.gets),
  );
  if (found === undefined || found.status === "not_interested") return null;
  return found as OfferOut & { status: keyof typeof MARKED };
}

/** Whether the person followed the link to the league and has come back to this page. */
function useReturn(): { readonly returned: boolean; readonly left: () => void } {
  const [away, setAway] = useState<"no" | "left" | "back">("no");
  useEffect(() => {
    if (away !== "left") return;
    const look = (): void => {
      if (document.visibilityState === "visible") setAway("back");
    };
    document.addEventListener("visibilitychange", look);
    return () => document.removeEventListener("visibilitychange", look);
  }, [away]);
  return { returned: away === "back", left: () => setAway("left") };
}
