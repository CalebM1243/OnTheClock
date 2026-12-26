/**
 * "Next", under the answer to a trade the person's own team would give in: the way to the
 * league on ESPN or Sleeper, the offer as one sentence to paste there, and "I offered this".
 * The trade may also be one they were sent, so a line says where that is answered. The app
 * never sends or answers a trade itself.
 */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { OfferOut, TradeAnalysisOut, TradePlayerOut, TradeSideOut } from "../core/api.gen";
import { headingOnceKept } from "../site/AgainButton";
import { GoLink, type Go } from "./GoLink";
import { siteName } from "./platform-link";
import type { OffersState } from "./TradeOffers";
import { names } from "./TradePieces";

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

export function SendRow(props: {
  readonly analysis: TradeAnalysisOut;
  readonly offers: OffersState;
  readonly go: Go;
  /** The trade is worse for the person: nothing here is pushed. */
  readonly worse: boolean;
}): JSX.Element | null {
  const { analysis, offers, go, worse } = props;
  const [you, them] = analysis.sides;
  const back = useReturn();
  if (you === undefined || them === undefined) return null;
  const marked = markedAs(offers, you, them);
  const canMark = offers.offers?.available === true && marked === null;
  // Back from the league, saying so is the next step.
  const offered = canMark && back.returned && !worse;
  const weeks = Math.max(analysis.weeksCounted, 1);
  // The button goes once the mark is kept: the keyboard goes on from "Next".
  const mark = (event: Event): void => {
    const button = event.currentTarget as HTMLElement;
    const kept = offers.mark(
      {
        teamId: them.teamId,
        label: them.label,
        gives: you.gives.map((p) => p.playerId),
        gets: you.gets.map((p) => p.playerId),
        week: analysis.week,
        yourWeekly: Math.round((you.value / weeks) * 10) / 10,
        theirWeekly: Math.round((them.value / weeks) * 10) / 10,
      },
      "offered",
    );
    headingOnceKept(button, kept, button.closest(".otl-send"));
  };
  return (
    <div class="otl-send">
      <h3>Next</h3>
      <p class="otl-team-sub">Is it their offer? Answer it in {siteName(go.platform)}.</p>
      <div class="otl-send-row">
        <GoLink go={go} plain={worse || offered} onGo={back.left} />
        <CopyOffer sentence={offerSentence(you)} />
        {canMark && (
          <button
            type="button"
            class="ot-btn"
            data-kind={offered ? "primary" : undefined}
            aria-label={`I offered this: ${names(you.gives, ", ")} for ${names(you.gets, ", ")}`}
            onClick={mark}
          >
            I offered this
          </button>
        )}
      </div>
      {marked !== null && (
        <p role="status">{MARKED[marked.status]} It's kept under "Your offers" in Find a trade.</p>
      )}
      {offers.problem !== null && (
        <p class="otd-problem" role="alert">
          {offers.problem}
        </p>
      )}
    </div>
  );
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

/** "Copy the offer". Where the clipboard is blocked the sentence is shown, selected. */
function CopyOffer(props: { readonly sentence: string }): JSX.Element {
  const { sentence } = props;
  const [done, setDone] = useState<"copied" | "shown" | null>(null);
  const box = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    if (done === "shown") box.current?.select();
  }, [done]);
  const copy = (): void => {
    const clipboard = typeof navigator === "undefined" ? undefined : navigator.clipboard;
    if (clipboard === undefined) {
      setDone("shown");
      return;
    }
    clipboard.writeText(sentence).then(
      () => setDone("copied"),
      () => setDone("shown"),
    );
  };
  return (
    <>
      <button type="button" class="ot-btn" onClick={copy}>
        {done === "copied" ? "Copied" : "Copy the offer"}
      </button>
      {done === "shown" && (
        <textarea
          ref={box}
          readOnly
          rows={3}
          aria-label="The offer, ready to copy"
          value={sentence}
        />
      )}
    </>
  );
}
