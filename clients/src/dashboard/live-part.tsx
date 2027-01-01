/** What the Draft page needs only once a draft is followed: the panel, its Board tab, the
 * player view and the record it keeps, half of the page's code. Import this only with
 * `import()` (live-later.tsx). The connection itself (core/channel.ts) stays with the page, so
 * it opens without waiting. */
import type { JSX } from "preact";
import { useCallback, useMemo } from "preact/hooks";

import { ESPN_FEED_ID } from "../core/ids";
import { findPast, type LookPast } from "../core/find-past";
import type { FetchLike } from "../core/presence";
import { checkServerUrl } from "../core/server-url";
import { saveTag } from "../core/save-tag";
import type { TagsFetch } from "../core/tags";
import { DraftPlayers } from "../player/draft-players";
import { KeepDraft } from "../player/draft-now";
import { LookPastContext } from "../ui/FurtherDown";
import { CalledLater } from "../report/CalledLater";
import { LivePanel, type LivePanelProps } from "../ui/LivePanel";
import { ReportExtraContext } from "../ui/ReportTab";
import { planCard } from "../board/plan-now-later";
import { browserStore } from "../site/browser-store";
import type { SaveTag } from "../ui/useStars";
import { BigScreenLater, useBigScreen } from "./BigScreenLater";
import { liveBoard } from "./live-board";
import { NEXT_PICKS_CSS, NextPicks } from "./NextPicks";
import { turnNews } from "./TurnNews";
import { TurnNewsSlot } from "../ui/turn-news-slot";
import { NextPicksSlot } from "../ui/next-picks-slot";
import { FIND_ROW_CSS } from "./find-row.styles";
import { PICK_STRIP_CSS } from "./pick-strip.styles";
import { PAGE_PANEL_CSS } from "./sideways.styles";
import type { BoardFetch } from "../board/load";
import { BEFORE_YOU_CSS, MatesBeforeYou } from "../mates/BeforeYou";
import { useSaid } from "../mates/use-said";
import { MateSaidContext, WithAdvice } from "../ui/mate-said";
import { KEEP_ON_TOP_CSS, useOnTop } from "./KeepOnTop";
import { OPPONENTS_CSS, WithFaces } from "./OpponentsPhone";

export { draftRecordOf } from "./draft-record";
export { noteMyPicks } from "./pick-note-taker";
/** The panel's styles, with the live page's own. */
export const PANEL_CSS = `${PAGE_PANEL_CSS}${PICK_STRIP_CSS}${BEFORE_YOU_CSS}${OPPONENTS_CSS}${FIND_ROW_CSS}${NEXT_PICKS_CSS}${KEEP_ON_TOP_CSS}`;

/** What the page itself was given and the panel asks with. */
export interface LiveApp {
  readonly serverUrl: string;
  readonly fetch?: FetchLike;
}

export interface LiveDraftProps extends Omit<
  LivePanelProps,
  "wholePage" | "ownPage" | "board" | "keepersPage" | "teamPage"
> {
  readonly app: LiveApp;
  readonly token: string;
  readonly draftId: string;
}

/** How the panel asks the server for a name past an auction sheet's first players. An
 * ESPN draft has no such read. */
function useLookUp(
  props: LiveApp,
  token: string,
  draftId: string | null,
  slot: number | null,
): LookPast | undefined {
  const { serverUrl, fetch: given } = props;
  return useMemo(() => {
    const checked = checkServerUrl(serverUrl);
    if (!checked.ok || draftId === null || slot === null || ESPN_FEED_ID.test(draftId))
      return undefined;
    // Same origin only: a signed-in page's cookie goes with it, nowhere else.
    // The page's own fetch, which a GET suits as well as the PUT it is typed for.
    const get = (given ?? fetch) as unknown as TagsFetch;
    const ask: TagsFetch = (url, init) =>
      get(url, { ...init, credentials: "same-origin" } as typeof init);
    return (name) => findPast(ask, checked.url, token, draftId, slot, name);
  }, [serverUrl, given, token, draftId, slot]);
}

/** How a star pressed in the draft is saved: to the person's notes, on this site only.
 * None on an address that can't carry the key. */
function useSaveTag(props: LiveApp, token: string): SaveTag | undefined {
  const { serverUrl, fetch: given } = props;
  return useMemo(() => {
    const checked = checkServerUrl(serverUrl);
    if (!checked.ok) return undefined;
    const put = (given ?? fetch) as unknown as TagsFetch;
    const ask: TagsFetch = (url, init) =>
      put(url, { ...init, credentials: "same-origin" } as typeof init);
    return (tag) => saveTag(ask, checked.url, token, tag);
  }, [serverUrl, given, token]);
}

/** The live draft's place on the page. Gives the panel its way to ask. */
function LookUp(at: {
  readonly app: LiveApp;
  readonly token: string;
  readonly draftId: string;
  readonly slot: number | null;
  readonly children: JSX.Element;
}): JSX.Element {
  const look = useLookUp(at.app, at.token, at.draftId, at.slot);
  return (
    <DraftPlayers
      place="rail"
      byes={{ serverUrl: at.app.serverUrl, token: at.token, fetch: at.app.fetch }}
    >
      <h1 class="ot-sr">Live draft</h1>
      <LookPastContext.Provider value={look}>{at.children}</LookPastContext.Provider>
    </DraftPlayers>
  );
}
/** Where the draft panel's links lead on the website. */
const SITE_PAGES = { keepersPage: "keepers/", teamPage: "/app/league/" };

/** The followed draft. */
export function LiveDraft(props: LiveDraftProps): JSX.Element {
  const { app, token, draftId, ...panel } = props;
  const save = useSaveTag(app, token);
  const big = useBigScreen();
  const openBig = big.open;
  const onTop = useOnTop(ESPN_FEED_ID.test(draftId));
  const ask = (app.fetch ?? window.fetch.bind(window)) as unknown as BoardFetch;
  const said = useSaid({ serverUrl: app.serverUrl, fetch: ask, token }, panel.store);
  const server = { serverUrl: app.serverUrl, token, fetch: ask };
  const board = useCallback<NonNullable<LivePanelProps["board"]>>(
    // The panel draws again on each report, so the store has the one for this board.
    (snapshot, slot, usual) =>
      liveBoard(snapshot, slot, usual, openBig, {
        report: panel.store.state.report,
        server,
        storage: browserStore(),
      }),
    [openBig, panel.store, app.serverUrl, token],
  );
  const news = turnNews({
    ...server,
    store: panel.store,
    slot: panel.slot,
  });
  const called = <CalledLater from={{ ...app, token }} store={panel.store} />;
  return (
    <>
      <LookUp app={app} token={token} draftId={draftId} slot={panel.slot}>
        <ReportExtraContext.Provider value={called}>
          <MateSaidContext.Provider value={said}>
            <WithAdvice.Provider value={MatesBeforeYou}>
              <TurnNewsSlot.Provider value={news}>
                <NextPicksSlot.Provider value={NextPicks}>
                  <WithFaces>
                    <LivePanel
                      wholePage
                      ownPage
                      waitCosts
                      {...panel}
                      {...SITE_PAGES}
                      notice={onTop.problem ?? panel.notice ?? null}
                      headExtra={onTop.button}
                      board={board}
                      saveTag={save}
                      underAdvice={(view, state) =>
                        planCard({ ...app, token }, state, view, panel.slot)
                      }
                      below={(view, state) => <KeepDraft view={view} state={state} />}
                    />
                  </WithFaces>
                </NextPicksSlot.Provider>
              </TurnNewsSlot.Provider>
            </WithAdvice.Provider>
          </MateSaidContext.Provider>
        </ReportExtraContext.Provider>
      </LookUp>
      {/* Outside the players' view: nothing on the TV opens one. */}
      {big.isOpen ? (
        <BigScreenLater store={panel.store} now={panel.now} onClose={big.close} />
      ) : null}
    </>
  );
}
