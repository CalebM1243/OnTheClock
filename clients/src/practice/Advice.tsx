/** Everything only a started draft needs: the board, and the panel on the draft's live channel
 * for the person's team. The page's largest part, loaded on its own (PanelLater.tsx). */
import { NoFade } from "../site/NoFade";
import type { ComponentChildren, JSX } from "preact";
import { useEffect, useMemo, useRef, useState } from "preact/hooks";

import { DraftPlayers } from "../player/draft-players";
import { KeepDraft } from "../player/draft-now";
import { bareId } from "../core/player-id";
import { ChannelClient, type ChannelOptions, type ChannelStatus } from "../core/channel";
import { DraftStore, type DraftState } from "../core/state";
import type { PanelView } from "../core/view";
import type { PlayerTag } from "../core/tags";
import { NEXT_PICKS_CSS, NextPicks } from "../dashboard/NextPicks";
import { FIND_ROW_CSS } from "../dashboard/find-row.styles";
import { OPPONENTS_CSS, WithFaces } from "../dashboard/OpponentsPhone";
import { PAGE_PANEL_CSS } from "../dashboard/sideways.styles";
import { useTags } from "../dashboard/useTags";
import { StarContext, TagsContext } from "../ui/tags";
import { useStars, type SaveTag } from "../ui/useStars";
import { PageHeader } from "../site/PageHeader";
import { SiteFooter } from "../ui/SiteNav";
import { LivePanel } from "../ui/LivePanel";
import { NextPicksSlot } from "../ui/next-picks-slot";
import { TurnNewsSlot } from "../ui/turn-news-slot";
import { turnNews } from "../dashboard/TurnNews";
import type { LeagueFetch } from "../league/load";
import { planCard } from "../board/plan-now-later";
import { useSiteTheme } from "../ui/useSiteTheme";
import { AdvisedButton } from "./Advised";
import { Bidding } from "./Auction";
import { Autopilot } from "./Autopilot";
import { clockReport } from "./clock";
import { CLOCK_CSS } from "./clock.styles";
import { OthersPicking, PickClock } from "./PickClock";
import { pickAtTimeOut, pickOnce } from "./time-out";
import { useRoom, type Pace } from "./use-room";
import { Board } from "./Board";
import { HEADING_ID, TURN_ID } from "./place";
import { Covered } from "./Covered";
import { Finished } from "./Finished";
import { PickedForYou } from "./start-round";
import { finishedBoard } from "./past-list";
import { HandSales } from "./HandSales";
import { HandBoard } from "./Hand";
import type { Client, PracticeSettings, PracticeState } from "./load";
import { loadLast } from "./past-list";
import type { Sender } from "./sender";
import type { PracticeAppProps } from "./PracticeApp";
import { useNotedPicks } from "./noted-picks";
import { Tell, useSession, type Session } from "./session";

/** The panel's styles, with the Opponents tab's, the position buttons' and the pick clock's. */
export const PANEL_CSS = `${PAGE_PANEL_CSS}${OPPONENTS_CSS}${FIND_ROW_CSS}${CLOCK_CSS}${NEXT_PICKS_CSS}`;

const ADVICE = { top: 150, advice: true, adviceTop: 40, report: true } as const;

interface AdviceProps {
  readonly props: PracticeAppProps;
  readonly token: string;
  readonly draft: PracticeState;
  readonly api: Client;
  readonly sender: Sender;
  readonly session: Session;
  /** The other teams' picks are still being shown: the turn is not said yet. */
  readonly rolling: boolean;
  /** The person's tags and stars, shared by the panel and the list of players. */
  readonly stars: ReturnType<typeof useStars>;
  readonly save: SaveTag | undefined;
  /** The channel says the server has no such draft. */
  readonly onGone: (status: number) => void;
}

/** Takes a player from the view opened in the draft: only on the person's turn, on the board
 * the page shows. The sender makes one pick of two presses. */
function takeFor(
  props: AdviceProps,
  boardPicks: number | null,
): ((playerId: string) => void) | undefined {
  const { draft, sender, session } = props;
  if (session.auto.on || sender.busy || !draft.yourTurn) return undefined;
  if (draft.auction !== null || boardPicks !== draft.picksMade) return undefined;
  return (playerId) => sender.send(() => pickOnce(props.api, draft, bareId(playerId)));
}

/** Under the panel: what it tells the page, and the buttons. */
function Below(props: {
  readonly a: AdviceProps;
  readonly view: PanelView;
  readonly state: DraftState;
}): JSX.Element {
  const { a, view, state } = props;
  const boardPicks = state.live?.snapshot.picksMade ?? null;
  const same = { api: a.api, draft: a.draft, view, boardPicks, onSend: a.sender.send };
  const { auto, alone, tell } = a.session;
  return (
    <>
      <KeepDraft view={view} state={state} practice take={takeFor(a, boardPicks)} />
      <Tell view={view} state={state} draft={a.draft} onTell={tell} />
      <Autopilot
        {...same}
        mode={auto.mode}
        from={auto.from}
        busy={a.sender.busy}
        onStop={auto.stop}
        onArrive={auto.arrive}
      />
      {alone.on ? null : <AdvisedButton {...same} busy={a.sender.busy || auto.on} />}
    </>
  );
}

function Advice(props: AdviceProps): JSX.Element {
  const { draftId, slot } = props.draft;
  const store = useMemo(() => new DraftStore(), [draftId]);
  // A practice draft the server lost shows the ended card, not the live panel's hint about
  // a Sleeper link or an ESPN draft (which is no use here).
  const { onGone } = props;
  useEffect(
    () =>
      store.subscribe(() => {
        const { connection } = store.state;
        if (connection.phase === "stopped" && connection.reason === "notFound") onGone(404);
      }),
    [store, onGone],
  );
  const [client, setClient] = useState<{ retry(): void } | null>(null);
  const finished = useRef(props.draft.complete);
  finished.current = props.draft.complete;
  const { serverUrl, createClient } = props.props;
  useEffect(() => {
    const options: ChannelOptions = {
      baseUrl: serverUrl,
      draftId,
      hello: { token: props.token, slot, ...ADVICE },
      onStatus: (status) => {
        // A finished draft's board and report stay readable when the server lets the
        // draft go: the panel keeps what it has instead of showing a "not found" hint.
        // The panel says "Draft over" (true, and it keeps the report) instead of "Not found"
        // or a "Reconnecting" that nothing is trying any more.
        const lost = status.phase === "stopped" && status.reason === "notFound";
        const shown: ChannelStatus =
          finished.current && lost ? { phase: "stopped", reason: "finished", detail: "" } : status;
        store.dispatch({ kind: "status", status: shown, at: Date.now() });
      },
      onMessage: (message) => store.dispatch({ kind: "message", message, heardAt: Date.now() }),
    };
    const made = (createClient ?? ((o: ChannelOptions) => new ChannelClient(o)))(options);
    made.start();
    setClient(made);
    return () => made.stop();
  }, [serverUrl, createClient, draftId, slot, props.token, store]);
  useNotedPicks(store, draftId, slot, props.session.auto.mode !== null);
  const fetch = props.props.fetch as unknown as LeagueFetch;
  const news = turnNews({ serverUrl, token: props.token, fetch, store, slot });
  return (
    <TurnNewsSlot.Provider value={news}>
      <NextPicksSlot.Provider value={NextPicks}>
        <WithFaces>
          <LivePanel
            waitCosts
            {...(props.rolling ? {} : { turnSignal: {} })}
            theme={useSiteTheme()}
            store={store}
            slot={slot}
            tags={props.stars.tags}
            stars={props.stars}
            saveTag={props.save}
            onChooseSlot={() => undefined}
            onRetry={() => client?.retry()}
            underAdvice={(view, state) =>
              planCard({ serverUrl, token: props.token }, state, view, slot)
            }
            below={(view, state) => <Below a={props} view={view} state={state} />}
          />
        </WithFaces>
      </NextPicksSlot.Provider>
    </TurnNewsSlot.Provider>
  );
}

/** The end of a draft against the computer, above the board and the report. */
function End(props: {
  readonly api: Client;
  readonly draft: PracticeState;
  readonly session: Session;
  readonly storage: PracticeAppProps["storage"];
  readonly pace: Pace | null;
  readonly onStarted: (draft: PracticeState, settings?: PracticeSettings) => void;
}): JSX.Element | null {
  const { draft, session, pace } = props;
  if (!draft.complete || draft.byHand) return null;
  return (
    <Finished
      key={draft.draftId}
      api={props.api}
      draftId={draft.draftId}
      teams={draft.teams}
      auction={draft.auction}
      mine={draft.mine}
      board={finishedBoard(draft, session.told.snapshot)}
      result={session.result}
      noReport={session.told.noReport}
      clockLine={pace === null ? null : clockReport(pace.room.turns)}
      past={session.past}
      settings={loadLast(props.storage, draft.draftId)?.settings ?? null}
      onStarted={props.onStarted}
      storage={props.storage}
    />
  );
}

/** A finished draft has the site's top again. Its "Practice" link leads to the form: the
 * address alone would only open this same finished draft. */
function Top({ onForm }: { readonly onForm: () => void }): JSX.Element {
  return (
    <div
      class="ots-frame otp-top"
      onClick={(event) => {
        if (!(event.target as Element).matches(".ots-pages [aria-current]")) return;
        event.preventDefault();
        onForm();
      }}
    >
      <PageHeader page="practice" heading={null} />
    </div>
  );
}

/** Ends "try it on your own": the button goes, so focus goes to the turn line. */
function showAdvice(session: Session): void {
  session.alone.set(false);
  document.getElementById(TURN_ID)?.focus({ preventScroll: true });
}

/** The draft being played: the board to pick on (or enter picks on) and the advice. */
/** The board, its list of players showing and changing the same stars as the panel. */
function StarredBoard({
  stars,
  ...board
}: Parameters<typeof Board>[0] & { readonly stars: ReturnType<typeof useStars> }) {
  return (
    <TagsContext.Provider value={stars.tags}>
      <StarContext.Provider value={stars.onStar}>
        <Board {...board} />
      </StarContext.Provider>
    </TagsContext.Provider>
  );
}

/** The person's tags and stars, read once for the panel and the list of players. */
function useDraftStars(props: PracticeAppProps, token: string) {
  const loaded = useTags(props.loadTags, token);
  const { saveTag } = props;
  const save = useMemo(
    () => (saveTag === undefined ? undefined : (tag: PlayerTag) => saveTag(token, tag)),
    [saveTag, token],
  );
  return { stars: useStars(loaded, save), save };
}

/** The clock of this draft, which takes a player for the person when their time is up. */
function usePace(
  a: ActiveDraftProps,
  session: Session,
  tags: ReturnType<typeof useStars>["tags"],
): Pace | null {
  const { api, draft, sender } = a;
  const { snapshot, live } = session.told;
  return useRoom({
    storage: a.props.storage,
    draft,
    snapshot,
    sender,
    live,
    auto: session.auto.on,
    onTimeUp: (failed) => {
      if (session.given !== undefined) session.given.current = true;
      sender.send(async () => {
        const answer = await pickAtTimeOut(api, draft, snapshot, tags);
        if (!answer.ok) failed();
        return answer;
      });
    },
  });
}

const whereOf = ({ clock }: PracticeState): string =>
  clock === null ? "" : `Round ${clock.round}, pick ${clock.roundPick}`;

/** The panel's side of the page: the advice, or what stands in its place. */
function AdviceSide(props: {
  readonly a: ActiveDraftProps;
  readonly session: Session;
  readonly pace: Pace | null;
  readonly tagged: ReturnType<typeof useDraftStars>;
}): JSX.Element {
  const { a, session, tagged } = props;
  const { api, draft, sender } = a;
  const rolling = props.pace?.rolling ?? null;
  const alone = session.alone.on;
  return (
    <>
      {rolling !== null ? (
        <OthersPicking rolling={rolling} taken={props.pace?.room.taken?.name ?? null} />
      ) : alone ? (
        <Covered onShow={() => showAdvice(session)} />
      ) : null}
      <div class="otp-advice" hidden={alone || rolling !== null}>
        <PickedForYou draft={draft} />
        <Advice
          props={a.props}
          token={a.token}
          draft={draft}
          api={api}
          sender={sender}
          session={session}
          rolling={rolling !== null}
          {...tagged}
          onGone={a.onGone}
        />
        <Bidding
          api={api}
          draft={draft}
          session={session}
          onChange={a.onChange}
          onGone={a.onGone}
        />
      </div>
    </>
  );
}

interface ActiveDraftProps {
  readonly props: PracticeAppProps;
  readonly token: string;
  readonly draft: PracticeState;
  readonly api: Client;
  readonly sender: Sender;
  readonly onChange: (draft: PracticeState) => void;
  /** The next draft, from the end of this one. */
  readonly onStarted: (draft: PracticeState, settings?: PracticeSettings) => void;
  readonly onNew: () => void;
  readonly onDrop: () => void;
  readonly onGone: (status: number) => void;
  readonly keyForm: ComponentChildren;
}

export function ActiveDraft(a: ActiveDraftProps): JSX.Element {
  const { draft, api, sender } = a;
  const session = useSession(a.props.storage, draft, sender);
  const tagged = useDraftStars(a.props, a.token);
  const pace = usePace(a, session, tagged.stars.tags);
  const rolling = pace?.rolling ?? null;
  // The end comes once the last pick is shown.
  const over = draft.complete && rolling === null;
  // A new draft opens at the top, where the advice is (the setup form was scrolled down on
  // a phone). Once per draft: never again on a pick, so the page doesn't move under a finger.
  // Focus goes to the draft's heading (without scrolling, so the scroll above wins): the
  // page the person was on is gone, and focus must not fall to the top of the document.
  useEffect(() => {
    window.scrollTo(0, 0);
    if (!draft.byHand) document.getElementById(HEADING_ID)?.focus({ preventScroll: true });
  }, [draft.draftId]);
  // The advice comes first in the page, so a keyboard reaches the recommended pick before the
  // list of players; on a computer the grid still puts it in the right-hand column.
  return (
    <DraftPlayers
      place="left"
      byes={{ serverUrl: a.props.serverUrl, token: a.token, fetch: a.props.fetch }}
    >
      <NoFade />
      {over ? <Top onForm={a.onNew} /> : null}
      <div class="otp-draft" data-alone={session.alone.on ? "" : undefined}>
        {over ? (
          <End
            api={api}
            draft={draft}
            session={session}
            storage={a.props.storage}
            pace={pace}
            onStarted={a.onStarted}
          />
        ) : null}
        {pace === null || over || session.auto.on ? null : (
          <PickClock
            key={draft.draftId}
            pace={pace}
            storage={a.props.storage}
            where={whereOf(draft)}
          />
        )}
        <AdviceSide a={a} session={session} pace={pace} tagged={tagged} />
        {draft.byHand && draft.auction !== null ? (
          <HandSales
            api={api}
            draft={draft}
            onNew={a.onDrop}
            sender={sender}
            onGone={a.onGone}
            keyForm={a.keyForm}
            said={session.told.onBlock ?? null}
          />
        ) : draft.byHand ? (
          <HandBoard
            api={api}
            draft={draft}
            onNew={a.onDrop}
            sender={sender}
            onGone={a.onGone}
            keyForm={a.keyForm}
          />
        ) : (
          <StarredBoard
            stars={tagged.stars}
            api={api}
            draft={draft}
            onNew={a.onNew}
            sender={sender}
            session={session}
            rolling={rolling}
            keyForm={a.keyForm}
          />
        )}
      </div>
      {over ? <SiteFooter /> : null}
    </DraftPlayers>
  );
}
