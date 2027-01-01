/**
 * The player view: a sheet from the bottom of a phone, a panel at the right of a laptop. It
 * shows what the server already knows about one player in one league: who has him, this
 * week, the rest of the season, his points week by week. It gives no advice of its own; its
 * buttons lead to the pages that do. Loaded with `import()` by Tap.tsx, never by a page.
 */
import { PlanAddRow } from "./plan-add";
import { useFresh, YourCallRow } from "./your-call";
import { offSeason } from "./since-season";
import type { JSX } from "preact";
import { useContext, useEffect, useLayoutEffect, useMemo, useRef, useState } from "preact/hooks";

import type { PlayerView } from "../core/api.gen";
import { injuryView } from "../core/injury";
import { panelWindow } from "../core/panel-window";
import { bareId } from "../core/player-id";
import { notReady } from "../league/load";
import { platformLink, siteName } from "../league/platform-link";
import { OnlyPages } from "../league/limit";
import { ownedNotes, percent } from "../league/owned";
import { browserTabHistory, type TabHistory } from "../league/tab-history";
import { Icon } from "../site/Icon";
import { showDialog, type Slide, useOverPage, useSlide } from "../site/over-page";
import { Problem } from "../site/Problem";
import { PlayerPic } from "../ui/PlayerPic";
import { sourceOf } from "../ui/pics";
import { StarContext } from "../ui/tags";
import { ListStar } from "./ListStar";
import { teamWash } from "../ui/team-colors";
import { showRow } from "./find-row";
import { loadPlayer, type LoadedPlayer, type PlayerPlace } from "./load";
import { ESPN_CHOICE_KEY, saveChoice, saveYahooChoice } from "../league/load";
import { Splits } from "./Splits";
import { GameLog } from "./GameLog";
import { howLong, PLAYING_TIME } from "../site/links-to";
import { latestWords } from "./latest";
import { hasPath, InLeague } from "./Path";
import { Practice } from "./Practice";
import { Preseason } from "./Preseason";
import { StandingPart } from "./Standing";
import { StandsOut } from "./StandsOut";
import { missedWords, steady } from "./steady";
import { SHEET_CSS } from "./styles";
import type { Facts, PlayerLeague, TapPlayer } from "./Tap";
import { wishTrade } from "./trade-wish";
import { hurtPart, type Now, nowOf, nowWords, ownerWords, satOut } from "./now-words";
import { type Week, WeekBars, weeksOf } from "./WeekBars";
import { playerHash } from "./address";
import { rememberOpened } from "../site/lately";
import { browserStore } from "../site/browser-store";
import type { Around } from "./list";
import { arrowStep, stepAt, Steps } from "./Steps";

/** The League page gives all of these, to ask the server about him. `PlayerOpener` fills
 * them in for a page that gives only `platform`, except during a live draft. */
export interface SheetProps extends Partial<Omit<PlayerPlace, "platform">> {
  readonly platform: PlayerPlace["platform"];
  readonly player: TapPlayer;
  /** The open tab: the view offers no button to where you already are. */
  readonly view?: string;
  /** A page of the draft list (the Board): no Follow, which is a League's star. */
  readonly noFollow?: boolean;
  readonly onOpenTab?: (id: string) => void;
  /** The picture that was tapped: the view opens beside its row and gives it the focus back. */
  readonly from: HTMLElement;
  /** The list he stood in, for Previous and Next. */
  readonly list?: Around | undefined;
  readonly onClose: () => void;
  readonly tabHistory?: TabHistory | undefined;
  /** Where it sits on a computer: the right edge, or so as to leave the draft's advice in
   * view (`left`, or `rail`: as narrow as the team column it was opened from). */
  readonly place?: "left" | "rail" | undefined;
  /** It must go now (the person's turn has started). */
  readonly leaving?: boolean | undefined;
  /** Run once it has gone that way. */
  readonly onLeft?: (() => void) | undefined;
}

/** On a computer in the practice room: next to the row that was tapped, its top level
 * with the row's, so the list, the title and the advice stay readable. Where the page has
 * one column (an upright tablet) there is no room beside it: it opens under the row, or
 * over it near the bottom. */
function besideRow(dialog: HTMLElement | null, from: HTMLElement): void {
  const row = from.closest(".ot-taps");
  if (dialog === null || row === null || panelWindow().innerWidth < 700) return;
  const at = row.getBoundingClientRect();
  const { offsetWidth: width, offsetHeight: height } = dialog;
  // Someone up for bids is on the right with the advice: the view goes to its left.
  const left = row.matches(".otc-block") ? at.left - 16 - width : at.right + 16;
  const fits = left >= 8 && left + width <= panelWindow().innerWidth - 8;
  const under = at.bottom + 8;
  const over = at.top - 8 - height;
  const top = fits ? at.top : under + height <= panelWindow().innerHeight - 8 ? under : over;
  dialog.style.setProperty("left", `${Math.round(fits ? left : Math.max(at.left, 8))}px`);
  dialog.style.setProperty("top", `${Math.round(top)}px`);
}

/** A card opened beside a row near the bottom is moved up until it is all on the screen. */
function keepInWindow(dialog: HTMLElement | null): void {
  if (dialog === null || dialog.style.top === "") return;
  const room = panelWindow().innerHeight - dialog.offsetHeight - 8;
  const top = Math.max(8, Math.min(parseFloat(dialog.style.top), room));
  dialog.style.setProperty("top", `${Math.round(top)}px`);
}

/** His own address on League; none for a man of another league, or off the League page. */
function addressOf(props: SheetProps, player: TapPlayer): string | undefined {
  const { view, tabHistory } = props;
  if (view === undefined || tabHistory === undefined) return undefined;
  if (player.at !== undefined || player.facts !== undefined) return undefined;
  // A reload would read a Sleeper id as the league's own.
  if (player.bySleeperId === true && props.platform !== "sleeper") return undefined;
  return `${location.pathname}${location.search}${playerHash(view, player.playerId)}`;
}

function onScreen(button: HTMLElement | null): HTMLElement | null {
  const at = button?.getBoundingClientRect();
  return at !== undefined && at.bottom > 0 && at.top < panelWindow().innerHeight ? button : null;
}

/** Where the sheet stands, and how it opens and closes (site/over-page.ts). */
function useSheet(props: SheetProps, shown: { readonly current: TapPlayer }) {
  // Off the League page there is no tab history; Back still closes the view there.
  const own = useRef<TabHistory | undefined>(undefined);
  if (own.current === undefined && props.tabHistory === undefined)
    own.current = browserTabHistory(window);
  return useOverPage({
    tabHistory: props.tabHistory ?? own.current,
    from: props.from,
    // The row of the player now shown, if it is on screen; else the one first tapped.
    returnTo: () => onScreen(props.list?.button(shown.current.playerId) ?? null),
    url: addressOf(props, props.player),
    onClose: props.onClose,
    show: (dialog) => {
      // Shown first, then measured: the other way round the whole page is laid out twice
      // before the sheet can move (30 ms and more on a phone). Nothing is painted between.
      showDialog(dialog);
      // Below the site's menu, or on the draft page below the clock, which stays in view.
      const above = props.place === "rail" ? ".otc-clock" : ".ots-header";
      const menu = panelWindow().document.querySelector(above)?.getBoundingClientRect().bottom ?? 0;
      dialog?.style.setProperty("--otv-top", `${Math.max(0, Math.round(menu))}px`);
      if (props.place === "left") besideRow(dialog, props.from);
      keepInWindow(dialog);
    },
  });
}

function Injury(props: {
  readonly status: string | null;
  readonly part: string | null;
}): JSX.Element | null {
  const { status, part } = props;
  if (status === null || status === "") return null;
  const known = injuryView(status);
  return (
    <span class="otv-hurt" data-quiet={known?.quiet === true}>
      {known?.tag ?? status}
      {part !== null && part !== "" && <span class="otv-part"> · {part}</span>}
    </span>
  );
}

/** What the row said of him, brought up to date by the answer. */
function known(player: TapPlayer, view: PlayerView | null): TapPlayer {
  const now = view?.ahead?.player;
  if (now === undefined) {
    // A rostered player we have no numbers for: the row may not say what he plays.
    const unrated = view?.unrated;
    if (!unrated) return player;
    return {
      ...player,
      position: unrated.position ?? player.position,
      team: unrated.team ?? player.team,
    };
  }
  return {
    ...player,
    position: now.position ?? player.position,
    team: now.team ?? player.team,
    injury: now.injury,
  };
}

/** His club's letters, leading to its depth chart (issue #2040). */
function ClubLink(props: { readonly team: string; readonly onClose: () => void }): JSX.Element {
  const { team, onClose } = props;
  // A made-up league (limit.ts) has no page about his club.
  const whole = useContext(OnlyPages) === null;
  if (!whole || !/^[A-Z]{2,3}$/.test(team) || team === "FA") return <span>{team}</span>;
  const tap = (event: MouseEvent): void => {
    // Opened from that club's own page: closing is all there is to do.
    const here = `${location.pathname}${location.hash}` === `/app/teams/#team/${team}`;
    if (!here) return;
    event.preventDefault();
    onClose();
  };
  return (
    <a class="otv-club" href={`/app/teams/#team/${team}`} onClick={tap}>
      {team}
      <span class="ot-sr"> depth chart</span>
    </a>
  );
}

function Head(props: {
  readonly place: SheetProps;
  readonly view: PlayerView | null;
  readonly onClose: () => void;
  readonly slide: Slide;
  /** Who has him is being asked: its line keeps its place. */
  readonly waiting?: boolean;
  /** The star, where he can be followed. */
  readonly follow?: JSX.Element | null;
}): JSX.Element {
  const { view, place } = props;
  const player = known(place.player, view);
  const { position, team } = player;
  const owner = view === null ? null : ownerWords(view);
  return (
    <div class="otv-head" style={{ "--team": teamWash(team) }} {...props.slide}>
      <span class="otv-grab" aria-hidden="true" />
      <PlayerPic player={player} source={sourceOf(place.platform)} size="l" />
      <div class="otv-who">
        <h2 id="otv-name" tabIndex={-1}>
          {player.name === "" ? "Player" : player.name}
        </h2>
        <p class="otv-meta">
          {position !== null && (
            <span class="ot-pos" data-pos={position}>
              {position}
            </span>
          )}
          {team !== null && <ClubLink team={team} onClose={props.onClose} />}
          <Injury
            status={player.injury ?? null}
            part={hurtPart(view?.bodyPart ?? null, injuryView(player.injury)?.tag)}
          />
        </p>
        <Practice line={view?.practice} team={team} />
        <Preseason brief={view?.preseason} />
        {owner !== null && (
          <p class="otv-owner" data-status={view?.status}>
            {owner}
          </p>
        )}
        {props.waiting === true && (
          <p class="otv-owner" aria-hidden="true">
            &nbsp;
          </p>
        )}
      </div>
      <span class="otv-tools">
        <button type="button" class="otv-close" aria-label="Close" onClick={props.onClose}>
          <Icon name="x" />
        </button>
        {props.follow}
      </span>
    </div>
  );
}

function Tile(props: {
  readonly name: string;
  readonly value: string;
  /** A small line or two under the number. */
  readonly under: readonly string[];
  /** The line saying where a game still on stands, which is colored. */
  readonly live?: string | undefined;
  /** Tapping the number shows what it is made of. */
  readonly tap?: { readonly open: boolean; readonly toggle: () => void } | undefined;
}): JSX.Element {
  const { tap } = props;
  return (
    <div class="otv-tile">
      <dt>{props.name}</dt>
      <dd>
        {tap === undefined ? (
          <strong>{props.value}</strong>
        ) : (
          <button
            type="button"
            class="otv-tap-points"
            aria-label={`${props.value} points: what they are made of`}
            aria-expanded={tap.open}
            onClick={tap.toggle}
          >
            <strong>{props.value}</strong>
          </button>
        )}{" "}
        {props.under.map((line) => (
          <span key={line} data-live={line === props.live}>
            {line}{" "}
          </span>
        ))}
      </dd>
    </div>
  );
}

/** "Week 17", or "Weeks 14–17" for more: the weeks after this one. */
function laterWords(view: PlayerView): string {
  const first = (view.ahead?.week ?? 0) + 1;
  const last = first + view.restWeeks - 1;
  return first === last ? `Week ${first}` : `Weeks ${first}–${last}`;
}

/** This week's number can be taken apart once he has points in his game. */
function scoredSoFar(view: PlayerView): Now | null {
  const now = nowOf(view);
  return now === null || now.points === null || satOut(view, now) ? null : now;
}

const AMONG: Readonly<Record<string, string>> = {
  QB: "quarterbacks",
  RB: "backs",
  WR: "receivers",
  TE: "tight ends",
};

/** From his season line to the stats table, open at his row (#2879). Another site numbers
 * players its own way, so there the table finds him by name. */
function AmongAll(props: {
  readonly place: SheetProps;
  readonly view: Ready["view"];
}): JSX.Element | null {
  const { place, view } = props;
  // The sample league has no stats table to open.
  const whole = useContext(OnlyPages) === null;
  const position = view.ahead?.player.position ?? place.player.position ?? "";
  const who = place.platform === "sleeper" ? view.playerId : place.player.name;
  if (!whole || view.season === null || !Object.hasOwn(AMONG, position) || !who) return null;
  return (
    <p class="otv-note">
      <a
        class="ots-asked"
        href={`/app/player-stats/?position=${position}&player=${encodeURIComponent(who)}`}
      >
        See him among all {AMONG[position]}
      </a>
    </p>
  );
}

/** Where he stands this season. With nothing ahead of him it is all there is to say of
 * him, so his total and his games stand beside it. */
function seasonTiles(view: PlayerView, position: string | null): JSX.Element[] {
  const { ahead, season } = view;
  if (season === null) return [];
  const perGame = `${season.perGame.toFixed(1)} a game`;
  const place = `${position ?? "No. "}${season.rank}`;
  if (ahead !== null)
    return [<Tile key="season" name="This season" value={place} under={[perGame]} />];
  return [
    <Tile key="season" name="This season" value={place} under={[`of ${season.ranked}`]} />,
    <Tile key="points" name="Points" value={season.points.toFixed(1)} under={[perGame]} />,
    <Tile key="games" name="Games" value={String(season.games)} under={["played"]} />,
  ];
}

/** A defense on its bye isn't in the week's projections at all, so nothing is ahead of it. */
function byeTile(view: PlayerView): JSX.Element | false {
  const off = view.ahead === null && view.closed === null && view.byeWeek !== null;
  return off && <Tile key="bye" name="This week" value="Bye" under={["bye week"]} />;
}

function Tiles(props: {
  readonly view: PlayerView;
  readonly team: string | null;
  readonly position: string | null;
  readonly platform: SheetProps["platform"];
  readonly parts?: Parts | undefined;
}): JSX.Element | null {
  const { view, position } = props;
  const { ahead } = view;
  const thisWeek = ahead?.weeks.find((w) => w.week === ahead.week);
  const [open, setOpen] = useState(false);
  const now = props.parts === undefined ? null : scoredSoFar(view);
  const tap = now === null ? undefined : { open, toggle: () => setOpen(!open) };
  const tiles = [
    byeTile(view),
    thisWeek !== undefined && (
      <Tile key="now" name="This week" {...nowWords(view, thisWeek, props.team)} tap={tap} />
    ),
    view.restPoints !== null && (
      <Tile
        key="rest"
        name={laterWords(view)}
        value={view.restPoints.toFixed(1)}
        under={["expected"]}
      />
    ),
    ...seasonTiles(view, position),
    view.owned !== undefined && (
      <Tile
        key="owned"
        // Sleeper's numbers: another site's league is told whose they are.
        name={props.platform === "sleeper" ? "Owned" : "Owned on Sleeper"}
        value={percent(view.owned)}
        under={ownedNotes(view.started, view.ownedChange)}
      />
    ),
  ].filter((tile) => tile !== false);
  if (tiles.length === 0) return null;
  return (
    <>
      <dl class="otv-tiles">{tiles}</dl>
      {open && now !== null && thisWeek !== undefined && props.parts?.(thisWeek.week, !now.final)}
    </>
  );
}

type Parts = (week: number, soFar?: boolean) => JSX.Element;

/** What a week's points are made of; its script comes at the first tap. */
function PartsSlot(props: {
  readonly place: PlayerPlace;
  readonly leagueId: string;
  readonly playerId: string;
  readonly week: number;
  readonly soFar: boolean;
}): JSX.Element | null {
  const [Part, setPart] = useState<(typeof import("./PointsFrom"))["PointsFrom"] | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    import("./PointsFrom").then(
      (module) => setPart(() => module.PointsFrom),
      () => setFailed(true),
    );
  }, []);
  if (failed) return <p class="otv-note">That didn't load. Try again later.</p>;
  return Part === null ? null : <Part {...props} />;
}

/** The way to ask what his points are made of; Yahoo has no answer to ask for. */
function partsFor(place: SheetProps, leagueId: string): Parts | undefined {
  const { fetch, serverUrl, storage, token, platform, player } = place;
  if (fetch === undefined || serverUrl === undefined) return undefined;
  if (storage === undefined || token === undefined || platform === "yahoo") return undefined;
  if (leagueId === "") return undefined; // no league: nothing to take his points apart by
  const at = { fetch, serverUrl, storage, token, platform };
  return (week, soFar = false) => (
    <PartsSlot
      key={week}
      place={at}
      leagueId={leagueId}
      playerId={player.playerId}
      week={week}
      soFar={soFar}
    />
  );
}

type Ready = Extract<LoadedPlayer, { kind: "ok" }>;

const TRADED = new Set(["QB", "RB", "WR", "TE"]);

/** The person's own team page on ESPN or Sleeper, for a free player who can be added. */
function siteLink(place: SheetProps, loaded: Ready): string | null {
  const { status, ahead } = loaded.view;
  if (status !== "free" || ahead?.addable === "no") return null;
  return platformLink(place.platform, loaded.leagueId);
}

/** The pages of ours that decide about him, by who has him and where the person is. Out of
 * season there is nobody to start, trade for or pick up. */
function leagueWays(
  place: SheetProps,
  view: PlayerView,
  close: (next?: () => void) => void,
): JSX.Element[] {
  const { player, view: tab } = place;
  const { status, ahead } = view;
  // Our other pages show the chosen league, which may not be his.
  if (ahead === null || status === null || player.at !== undefined) return [];
  const go = (id: string) => () => close(() => place.onOpenTab?.(id));
  const trade = (): void => {
    const kind = status === "yours" ? "give" : "get";
    wishTrade({ kind, playerId: player.playerId, name: player.name });
    go("trade")();
  };
  const seeOnWaivers = (): void =>
    close(() => {
      place.onOpenTab?.("waivers");
      showRow(player.playerId);
    });
  const lineup = (
    <button key="lineup" type="button" class="ot-btn" onClick={go("lineup")}>
      Your lineup
    </button>
  );
  const offer = (
    <button key="trade" type="button" class="ot-btn" onClick={trade}>
      Find a trade
    </button>
  );
  const waivers = (
    <button key="waivers" type="button" class="ot-btn" onClick={seeOnWaivers}>
      See him on Waivers
    </button>
  );
  if (status === "free") return tab === "waivers" ? [] : [waivers];
  const canTrade = tab !== "trade" && TRADED.has(ahead.player.position ?? "");
  return [
    ...(status === "yours" && tab !== "lineup" ? [lineup] : []),
    ...(canTrade ? [offer] : []),
  ];
}

/** The Board and other pages bring a comparison of their own. */
const comparesItself = (player: TapPlayer): boolean =>
  player.facts?.ways?.some((way) => way.label === "Compare") === true;

/** What can be done about him: the site where a free player is added, the pages of ours that
 * decide, and another player beside him. */
function Actions(props: {
  readonly place: SheetProps;
  readonly loaded: Ready;
  readonly close: (next?: () => void) => void;
  readonly onCompare: () => void;
}): JSX.Element | null {
  const { place, loaded, close } = props;
  const whole = useContext(OnlyPages) === null;
  const site = whole ? siteLink(place, loaded) : null;
  // Where no tab can be opened, a button to one would do nothing.
  const ours = place.onOpenTab === undefined ? [] : leagueWays(place, loaded.view, close);
  const compares = whole && canCompare(loaded) && !comparesItself(place.player);
  if (site === null && ours.length === 0 && !compares) return null;
  return (
    <div class="otv-actions">
      {/* First, so it is on the first screen of a short phone. */}
      {site !== null && (
        <a class="ot-btn" href={site} target="_blank" rel="noopener noreferrer">
          Open your team on {siteName(place.platform)}
        </a>
      )}
      {ours}
      {compares && (
        <button
          type="button"
          class="ot-btn"
          aria-label="Compare with another player"
          onClick={props.onCompare}
        >
          Compare
        </button>
      )}
    </div>
  );
}

/** Whether he would help, for a free player: its script comes only when it is needed. */
function Help(props: { readonly place: SheetProps; readonly loaded: Ready }): JSX.Element | null {
  const { status, ahead } = props.loaded.view;
  // Yahoo has no answer to ask for, nor has any league out of season.
  // Nor has the sample league (limit.ts).
  const whole = useContext(OnlyPages) === null;
  const asked = whole && status === "free" && ahead !== null && props.place.platform !== "yahoo";
  const [Words, setWords] = useState<(typeof import("./WouldHelp"))["WouldHelp"] | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    if (!asked) return;
    import("./WouldHelp").then(
      (module) => setWords(() => module.WouldHelp),
      () => setFailed(true),
    );
  }, []);
  if (!asked || failed) return null;
  const waiting = <div class="otv-help" data-wait aria-hidden="true" />;
  return Words === null ? waiting : <Words {...props} waiting={waiting} />;
}

function Unsaved({ why }: { readonly why: string | null }): JSX.Element | null {
  if (why === null) return null;
  return (
    <p class="otv-note otv-unsaved" role="alert">
      {why}
    </p>
  );
}

/** Follow, on a League page: its script comes only there, so a prep page's view stays light. */
function Star(props: {
  readonly place: SheetProps;
  readonly loaded: Ready;
  /** Said under the head when a press didn't save; null when it did. */
  readonly onSaved: (why: string | null) => void;
}): JSX.Element | null {
  const [Button, setButton] = useState<(typeof import("./FollowStar"))["FollowStar"] | null>(null);
  useEffect(() => {
    // Without it the view does as it did: nothing to say.
    import("./FollowStar").then(
      (module) => setButton(() => module.FollowStar),
      () => undefined,
    );
  }, []);
  if (Button === null) return null;
  // Followed in the league that answered, which may not be the page's.
  const place =
    props.loaded?.kind === "ok" ? placeOfAnswer(props.place, props.loaded) : props.place;
  return <Button {...props} place={place} />;
}

/** The star by his name: "On my list" on a page of the draft list, else Follow where a
 * League answered. Never both. */
function HeadStar(props: {
  readonly place: SheetProps;
  readonly loaded: Ready | null;
  readonly onSaved: (why: string | null) => void;
}): JSX.Element | null {
  const { place, loaded, onSaved } = props;
  const whole = useContext(OnlyPages) === null;
  if (useContext(StarContext) !== null) return <ListStar playerId={place.player.playerId} />;
  if (!whole || loaded === null || place.noFollow === true) return null;
  return <Star place={place} loaded={loaded} onSaved={onSaved} />;
}

const TIMED = new Set(["QB", "RB", "WR", "TE"]);

/** For an injury that names a part of the body: the page on what others with it missed. */
function howLongPage(view: PlayerView): string | null {
  const position = view.ahead?.player.position ?? "";
  return view.injuryPart && TIMED.has(position) ? howLong(view.injuryPart, position) : null;
}

/** What stands out about him, under his weeks. */
function Stands(props: {
  readonly place: SheetProps;
  readonly loaded: Ready;
  readonly close: (next?: () => void) => void;
}): JSX.Element | null {
  const { view } = props.loaded;
  const facts = view.standsOut;
  if (facts === undefined || facts.length === 0) return null;
  const open = props.place.onOpenTab;
  return (
    <StandsOut
      facts={facts}
      position={view.ahead?.player.position ?? props.place.player.position ?? ""}
      onDefenses={open === undefined ? undefined : () => props.close(() => open("allowed"))}
    />
  );
}

/** How he is used, folded: his last share of the snaps is said on the fold, and the script
 * for the rest comes when it is opened. */
function Used(props: {
  readonly usage: PlayerView["usage"];
  /** The season is on, so there is a page on who is playing more. */
  readonly inSeason: boolean;
}): JSX.Element | null {
  const [Part, setPart] = useState<(typeof import("./Usage"))["Usage"] | null>(null);
  const { usage } = props;
  if (usage === undefined || usage.length === 0) return null;
  const last = usage.filter((week) => week.snaps !== undefined).at(-1);
  const open = (event: Event): void => {
    if (Part !== null || !(event.currentTarget as HTMLDetailsElement).open) return;
    import("./Usage").then(
      (module) => setPart(() => module.Usage),
      () => undefined,
    );
  };
  return (
    <details class="otv-past-box" onToggle={open}>
      <summary>
        How he is used{" "}
        {last !== undefined && (
          <small>
            {last.snaps}% of snaps in week {last.week}
          </small>
        )}
      </summary>
      {Part !== null && (
        <>
          <Part usage={usage} />
          {props.inSeason && (
            <p class="otv-note">
              <a class="ots-asked" href={PLAYING_TIME}>
                Who is playing more or less
              </a>
            </p>
          )}
        </>
      )}
    </details>
  );
}

/** His club and position, as the league's answer has them, else as the row had them. */
function teamOf(player: TapPlayer, view: Ready["view"] | undefined): string | null {
  return (view === undefined ? player : known(player, view)).team ?? null;
}

function positionOf(player: TapPlayer, view: Ready["view"] | undefined) {
  return view?.ahead?.player.position ?? player.position;
}

/** His earlier seasons, folded: the script and the numbers come when it is opened. */
function Earlier(props: {
  readonly place: SheetProps;
  /** His league's answer; none before a draft, when the prep pages' scoring is used. */
  readonly loaded?: Ready;
}): JSX.Element | null {
  const [Part, setPart] = useState<(typeof import("./EarlierSeasons"))["Past"] | null>(null);
  const { fetch, serverUrl, storage, token, platform, player } = props.place;
  const view = props.loaded?.view;
  const leagueId = props.loaded?.leagueId ?? "";
  if (fetch === undefined || serverUrl === undefined) return null;
  if (storage === undefined || token === undefined || platform === "yahoo") return null;
  const open = (event: Event): void => {
    if (Part !== null || !(event.currentTarget as HTMLDetailsElement).open) return;
    import("./EarlierSeasons").then(
      (module) => setPart(() => module.Past),
      () => undefined,
    );
  };
  return (
    <details class="otv-past-box" onToggle={open}>
      <summary>Earlier seasons</summary>
      {Part !== null && (
        <Part
          key={player.playerId}
          at={{ fetch, serverUrl, storage, token, platform, leagueId }}
          // The answer's own number: the Board's ids carry "sleeper:", which the route refuses.
          playerId={view?.playerId ?? bareId(player.playerId)}
          now={view?.season ?? null}
          team={teamOf(player, view)}
          position={positionOf(player, view)}
        />
      )}
    </details>
  );
}

/** The games he has missed hurt, under his earlier seasons; a defense has none. */
function Hurt(props: { readonly place: SheetProps; readonly loaded: Ready }): JSX.Element | null {
  const [Part, setPart] = useState<(typeof import("./InjuryHistory"))["InjuryPast"] | null>(null);
  const { fetch, serverUrl, token, platform, player } = props.place;
  const position = props.loaded.view.ahead?.player.position ?? player.position;
  const asked = position !== "DEF" && !DEFENDERS.has(props.loaded.view.unrated?.position ?? "");
  useEffect(() => {
    if (!asked) return;
    // It adds to the view: without it, the rest is all there.
    import("./InjuryHistory").then(
      (module) => setPart(() => module.InjuryPast),
      () => undefined,
    );
  }, [asked]);
  if (Part === null || fetch === undefined || serverUrl === undefined) return null;
  if (token === undefined || !asked) return null;
  return (
    <Part
      key={player.playerId}
      at={{ fetch, serverUrl, token, platform, leagueId: props.loaded.leagueId }}
      playerId={player.playerId}
    />
  );
}

/** A defense has nothing of the kind, and in season the server says nothing. */
const askable = (position: string | null | undefined): boolean =>
  position !== "DEF" && offSeason(new Date());

/** Whose "Since last season" to ask for; `null` where there is none to ask: in season,
 * for a defense, on Yahoo, in the made-up league, or without a way to ask. */
function sinceAsk(place: SheetProps, loaded: Ready | undefined, whole: boolean) {
  const { fetch, serverUrl, storage, token, platform, player } = place;
  const position = loaded?.view.ahead?.player.position ?? player.position;
  if (!whole || platform === "yahoo" || !askable(position)) return null;
  // A person signed in by cookie has an empty key: only a missing one stops the read.
  if (!fetch || !serverUrl || !storage || token === undefined) return null;
  const leagueId = loaded?.leagueId ?? "";
  return {
    at: { fetch, serverUrl, storage, token, platform, leagueId },
    playerId: loaded?.view.playerId ?? bareId(player.playerId),
  };
}

/** "Since last season", from the end of a season to week 1; the script comes only then.
 * `loaded`: his league's answer, or none where the page has only its own numbers. */
function Since(props: { readonly place: SheetProps; readonly loaded?: Ready }): JSX.Element | null {
  const [Part, setPart] = useState<(typeof import("./SinceLast"))["SinceLast"] | null>(null);
  const whole = useContext(OnlyPages) === null;
  const ask = sinceAsk(props.place, props.loaded, whole);
  const asked = ask !== null;
  useEffect(() => {
    if (!asked) return;
    import("./SinceLast").then(
      (module) => setPart(() => module.SinceLast),
      () => undefined,
    );
  }, [asked]);
  return Part === null || ask === null ? null : <Part {...ask} />;
}

/** What is written about him, asked for once it comes near the screen (#3107). */
function News(props: { readonly place: SheetProps; readonly loaded: Ready }): JSX.Element | null {
  const [Part, setPart] = useState<(typeof import("./InTheNews"))["InTheNews"] | null>(null);
  const { fetch, serverUrl, token, platform, player } = props.place;
  // Titles are looked through for players only, and a Yahoo number says nobody.
  const asked =
    platform !== "yahoo" && positionOf(player, props.loaded.view) !== "DEF" && token !== undefined;
  useEffect(() => {
    if (!asked) return;
    // It adds to the view: without it, the rest is all there.
    import("./InTheNews").then(
      (module) => setPart(() => module.InTheNews),
      () => undefined,
    );
  }, [asked]);
  if (Part === null || !asked || fetch === undefined || serverUrl === undefined) return null;
  return (
    <Part
      key={player.playerId}
      at={{ fetch, serverUrl, token, platform, leagueId: props.loaded.leagueId }}
      playerId={bareId(player.playerId)}
    />
  );
}

/** How often he has had a good week, in words under the bars that show it. */
function GoodWeeks(props: {
  readonly view: PlayerView;
  readonly position: string | null | undefined;
}): JSX.Element | null {
  const said = steady(props.view.games, props.position);
  const words = [said?.sentence, missedWords(said?.missed ?? 0)].filter(Boolean).join(" ");
  return words === "" ? null : <p class="otv-steady-words">{words}</p>;
}

/** The server's words for where a number comes from, without what it adds in brackets. */
function plain(source: string): string {
  return source.replace(/ for this week/, "").replace(/ \(.*\)/, "");
}

/** Whose numbers these are. */
function sourceWords(view: PlayerView): string {
  if (view.status === null && view.closed === null) return "Points in full-PPR scoring.";
  if (view.ahead === null) return "Points as your league scores them.";
  const later = view.restWeeks > 0 && `Later weeks: ${plain(view.ahead.laterWeeksSource)}.`;
  // Once he plays, this week's number is what he scored and no projection.
  const now =
    nowOf(view) !== null
      ? "Points as your league scores them."
      : `This week: ${plain(view.ahead.thisWeekSource)}.`;
  return [now, later].filter(Boolean).join(" ");
}

function Waiting(): JSX.Element {
  return (
    <div class="otv-body" data-wait>
      <div class="otv-wait" aria-hidden="true">
        <i />
      </div>
      <div class="otv-wait otv-wait-ways" aria-hidden="true">
        <i />
      </div>
      <div class="otv-wait otv-wait-chart" aria-hidden="true">
        <i />
      </div>
      <p class="ot-sr" role="status">
        Reading his numbers…
      </p>
    </div>
  );
}

const DEFENDERS = new Set(["DL", "LB", "DB"]);

/** What stands where his numbers would, when there are none. */
function nothing(view: PlayerView): string {
  if (DEFENDERS.has(view.unrated?.position ?? "")) return "Handcuff doesn't rate defenders.";
  return view.gamesUnread ? "His games can't be read just now." : "No points this season.";
}

/** His way through this league, where the server can tell it. */
function League(props: { readonly place: SheetProps; readonly loaded: Ready }): JSX.Element | null {
  const { fetch, serverUrl, storage, token, platform, player } = props.place;
  if (!hasPath(platform) || fetch === undefined || serverUrl === undefined) return null;
  if (storage === undefined || token === undefined) return null;
  return (
    <InLeague
      key={player.playerId}
      place={{ fetch, serverUrl, storage, token, platform }}
      leagueId={props.loaded.leagueId}
      playerId={player.playerId}
    />
  );
}

/** Why nothing is ahead of him, unless his season is simply over: it stands whole below. */
function Closed({ view }: { readonly view: PlayerView }): JSX.Element | null {
  if (view.closed === null) return null;
  const said = notReady({ detail: view.closed });
  if (said.mode === "over") {
    // The League page's "More" that the server's sentence points to isn't here.
    return view.season !== null ? null : (
      <p class="otv-note">This season is over, and we have no games of his from it.</p>
    );
  }
  return <p class="otv-note">{said.message}</p>;
}

/** Under his numbers, in one small line: his place on his club, and what is new. */
function Latest({ view }: { readonly view: PlayerView }): JSX.Element | null {
  const words = latestWords(view.latest);
  const page = howLongPage(view);
  if (words.length === 0 && page === null) return null;
  return (
    <p class="otv-latest">
      {words.map((part) => (
        <span key={part}>{part}</span>
      ))}
      {page !== null && (
        <span>
          <a class="ots-asked" href={page}>
            How long this usually takes
          </a>
        </span>
      )}
    </p>
  );
}

/** All that is behind him, one line each until it is opened. */
function Folds(props: {
  readonly place: SheetProps;
  readonly loaded: Ready;
  readonly weeks: readonly Week[];
  readonly parts: Parts | undefined;
}): JSX.Element {
  const { place, loaded, weeks, parts } = props;
  const { view } = loaded;
  // The sample league has no answers for his way through the league or earlier seasons.
  const whole = useContext(OnlyPages) === null;
  const earlier = whole && <Earlier place={place} loaded={loaded} />;
  // Once the season is over, the ones before it are what it is held against.
  const over = view.ahead === null;
  return (
    <div class="otv-folds">
      {over && earlier}
      <GameLog weeks={weeks} parts={parts} />
      <Used usage={view.usage} inSeason={!over} />
      <Splits at={{ ...place, leagueId: loaded.leagueId }} view={view} />
      {whole && <League place={place} loaded={loaded} />}
      {!over && earlier}
      {whole && <Hurt place={place} loaded={loaded} />}
    </div>
  );
}

/** A week the chart has something to draw for: a season of nothing but dashes is left out. */
const toDraw = (week: Week): boolean =>
  week.live === true || (week.points !== null && (!week.ahead || week.points > 0));

/** What is asked first comes first: this week and what is ahead, what can be done about him,
 * his weeks, what stands out in them; the rest is folded. */
function Body(props: {
  readonly place: SheetProps;
  readonly loaded: Ready;
  readonly close: (next?: () => void) => void;
  readonly onCompare: () => void;
}): JSX.Element {
  const { place, loaded } = props;
  const { view } = loaded;
  // The sample league has no answers for what his points are made of.
  const whole = useContext(OnlyPages) === null;
  const weeks = weeksOf(view);
  const empty = view.ahead === null && view.season === null;
  const parts = whole ? partsFor(place, loaded.leagueId) : undefined;
  const team = teamOf(place.player, view);
  const position = positionOf(place.player, view);
  return (
    <div class="otv-body" data-came>
      <Closed view={view} />
      <Tiles view={view} team={team} position={position} platform={place.platform} parts={parts} />
      <Latest view={view} />
      <Help place={place} loaded={loaded} />
      <Actions {...props} />
      <Since place={place} loaded={loaded} />
      {weeks.some(toDraw) && (
        <div>
          <WeekBars weeks={weeks} team={team} />
          <GoodWeeks view={view} position={position} />
        </div>
      )}
      {weeks.length === 0 && empty && view.closed === null && (
        <p class="otv-note">{nothing(view)}</p>
      )}
      <Stands {...props} />
      <Folds place={place} loaded={loaded} weeks={weeks} parts={parts} />
      {whole && <News place={place} loaded={loaded} />}
      <AmongAll place={place} view={view} />
      {!empty && <p class="otv-source">{sourceWords(view)}</p>}
    </div>
  );
}

/** His numbers as the page already had them: no request. */
function FactsBody(props: {
  readonly facts: Facts;
  readonly place: SheetProps;
  readonly onStep: (player: TapPlayer) => void;
  readonly close: (next?: () => void) => void;
}): JSX.Element {
  const { close } = props;
  const facts = useFresh(props.facts);
  const standing = useMemo(() => facts.standing?.(), [facts]);
  const ways = facts.ways ?? [];
  return (
    <div class="otv-body">
      {facts.note !== undefined && <p class="otv-note">{facts.note}</p>}
      {facts.tiles.length > 0 && (
        <dl class="otv-tiles">
          {facts.tiles.map((tile) => (
            <Tile
              key={tile.name}
              name={tile.name}
              value={tile.value}
              under={tile.under === undefined ? [] : [tile.under]}
            />
          ))}
        </dl>
      )}
      <YourCallRow player={props.place.player} />
      {facts.since === true && <Since place={props.place} />}
      {facts.extra}
      {standing !== undefined && (
        <StandingPart
          standing={standing}
          platform={props.place.platform}
          onOpen={({ playerId }) => {
            const next = facts.open?.(playerId);
            if (next) props.onStep(next);
          }}
        />
      )}
      {ways.length > 0 && (
        <div class="otv-actions">
          {ways.map((way) =>
            "href" in way ? (
              <a key={way.label} class="ot-btn" href={way.href}>
                {way.label}
              </a>
            ) : (
              <button key={way.label} type="button" class="ot-btn" onClick={() => close(way.run)}>
                {way.label}
              </button>
            ),
          )}
        </div>
      )}
    </div>
  );
}

/** The comparison, whose script comes when Compare is first pressed. */
function Compared(props: {
  readonly place: SheetProps;
  readonly loaded: Ready;
  readonly onBack: () => void;
}): JSX.Element | null {
  const { place, loaded, onBack } = props;
  const [Panel, setPanel] = useState<(typeof import("./Compare"))["Compare"] | null>(null);
  useEffect(() => {
    import("./Compare").then((module) => setPanel(() => module.Compare), onBack);
  }, []);
  const { fetch, serverUrl, storage, token, platform, player } = place;
  if (fetch === undefined || serverUrl === undefined) return null;
  if (storage === undefined || token === undefined) return null;
  if (Panel === null) return <Waiting />;
  return (
    <Panel
      place={{ fetch, serverUrl, storage, token, platform }}
      leagueId={loaded.leagueId}
      name={player.name}
      view={loaded.view}
      team={known(player, loaded.view).team ?? null}
      onBack={onBack}
    />
  );
}

/** The place as the answer was read: the league it came from, and his id there. */
function placeOfAnswer(place: SheetProps, ready: Ready): SheetProps {
  if (ready.platform === undefined) return place;
  const player = { ...place.player, playerId: ready.view.playerId };
  return { ...place, platform: ready.platform, player };
}

/** His numbers from the server, or why not. Under a page's own facts only good numbers are
 * said: the facts stand without them. */
function Asked(props: {
  readonly place: SheetProps;
  readonly loaded: LoadedPlayer | null;
  readonly comparing: boolean;
  readonly close: (next?: () => void) => void;
  readonly onCompare: () => void;
  readonly onBack: () => void;
  readonly onRetry: () => void;
}): JSX.Element | null {
  const { loaded, comparing, close } = props;
  if (loaded?.kind === "ok") {
    const place = placeOfAnswer(props.place, loaded);
    return comparing ? (
      <Compared place={place} loaded={loaded} onBack={props.onBack} />
    ) : (
      <Body place={place} loaded={loaded} close={close} onCompare={props.onCompare} />
    );
  }
  if (props.place.player.facts?.earlier === true)
    return (
      <div class="otv-body">
        <Earlier place={props.place} />
      </div>
    );
  if (props.place.player.facts !== undefined) return null;
  if (loaded === null) return <Waiting />;
  return (
    <div class="otv-body">
      {loaded.kind === "none" ? (
        <p class="otv-note" role="status">
          {loaded.message}
        </p>
      ) : (
        <Problem what="his numbers" message={loaded.message} onRetry={props.onRetry} />
      )}
    </div>
  );
}

/** Under the head: his facts from the page, then what the server says of him. */
function Shown(props: {
  readonly place: SheetProps;
  readonly loaded: LoadedPlayer | null;
  readonly comparing: boolean;
  readonly close: (next?: () => void) => void;
  readonly onCompare: () => void;
  readonly onBack: () => void;
  readonly onRetry: () => void;
  readonly onStep: (player: TapPlayer) => void;
}): JSX.Element {
  const { place, comparing, close } = props;
  const { facts } = place.player;
  return (
    <>
      <PlanAddRow player={place.player} />
      {facts !== undefined && !comparing && (
        <FactsBody facts={facts} place={place} onStep={props.onStep} close={close} />
      )}
      <Asked {...props} />
    </>
  );
}

/** Where the focus goes when the sheet shows another player. */
function useSheetFocus(
  box: { readonly current: HTMLDialogElement | null },
  playerId: string,
  stepped: { readonly to: TapPlayer; readonly stay?: boolean } | null,
): void {
  // Another player, chosen by a name inside the view: what was pressed is gone with the old
  // one, so the focus goes to Close and not to the page under the sheet.
  const first = useRef(playerId);
  useEffect(() => {
    if (first.current === playerId) return;
    first.current = "";
    box.current?.querySelector<HTMLElement>(".otv-close")?.focus();
  }, [playerId]);
  useLayoutEffect(() => {
    if (stepped === null || box.current === null) return;
    box.current.scrollTop = 0;
    if (stepped.stay === true) return; // Previous and Next keep the focus
    box.current.querySelector<HTMLElement>("#otv-name")?.focus({ preventScroll: true });
  }, [stepped]);
}

/** The page's storage, saying `at` is the league chosen: whatever reads the choice then
 * reads that one. Nothing is written. */
function storageAt(
  storage: NonNullable<SheetProps["storage"]>,
  at: PlayerLeague,
): NonNullable<SheetProps["storage"]> {
  const chosen = new Map<string, string>();
  const over = { setItem: (key: string, value: string) => void chosen.set(key, value) };
  if (at.platform === "sleeper") saveChoice(over, at);
  else if (at.platform === "yahoo") saveYahooChoice(over, { leagueId: at.leagueId, name: "" });
  else over.setItem(ESPN_CHOICE_KEY, at.leagueId);
  return { getItem: (key) => chosen.get(key) ?? storage.getItem(key) };
}

/** A player an address asked for has only his id until the answer says who he is. */
function named(player: TapPlayer, loaded: LoadedPlayer | null): TapPlayer {
  if (player.name !== "" || loaded === null) return player;
  const who = loaded.kind === "ok" ? loaded.view.who : undefined;
  if (who === undefined) return player;
  return loaded.kind === "ok" && loaded.view.playerId === player.playerId
    ? { ...player, ...who }
    : player;
}

/** Kept for site search's "Opened lately". A page that brings its own numbers is a prep
 * page, whose ids are Sleeper's. */
function useOpenedLately(place: SheetProps): SheetProps {
  const { player, platform } = place;
  useEffect(() => {
    const { playerId, name, position, team, facts } = player;
    const whose = facts === undefined ? platform : "sleeper";
    rememberOpened(browserStore(), { playerId, name, position, team, platform: whose });
  }, [player.playerId, player.name, platform]);
  return place;
}

/** Where to ask about him: his own league, when the list he stands in spans several. */
function placeFor(props: SheetProps, player: TapPlayer): SheetProps {
  const { at } = player;
  // A Sleeper id asks the chosen league to match it (`?from=sleeper` on ESPN).
  if (player.bySleeperId === true) return { ...props, player, chosen: true };
  if (at === undefined) return { ...props, player };
  const { storage } = props;
  const his = storage === undefined ? {} : { storage: storageAt(storage, at) };
  // An ESPN list has ESPN's numbers, which that league is asked by.
  const chosen = at.platform !== "espn" && props.chosen === true;
  return { ...props, ...his, player, platform: at.platform, chosen };
}

/** Only a league's numbers can be set beside another player's. */
const canCompare = (ready: Ready | null): boolean =>
  ready !== null &&
  ready.leagueId !== "" &&
  (ready.view.ahead !== null || ready.view.season !== null);

/** The player the view shows now (the one tapped, or one reached from him), on a sheet
 * whose address follows him. */
function useShownPlayer(props: SheetProps) {
  // Another player, chosen in the view: the sheet stays and shows that one.
  const [stepped, setStepped] = useState<{
    from: TapPlayer;
    to: TapPlayer;
    stay?: boolean;
  } | null>(null);
  const player = stepped?.from === props.player ? stepped.to : props.player;
  const shown = useRef(player);
  shown.current = player;
  const { box, close, readdress } = useSheet(props, shown);
  useEffect(() => {
    const url = addressOf(props, player);
    if (url !== undefined) readdress(url);
  }, [player.playerId]);
  useEffect(() => {
    if (props.leaving === true) close(props.onLeft);
  }, [props.leaving]);
  return { player, stepped, setStepped, box, close };
}

export function PlayerSheet(props: SheetProps): JSX.Element {
  const { fetch, serverUrl, token } = props;
  const { player, stepped, setStepped, box, close } = useShownPlayer(props);
  const [loaded, setLoaded] = useState<LoadedPlayer | null>(null);
  const place = placeFor(props, named(player, loaded));
  const { platform, storage } = useOpenedLately(place);
  const slide = useSlide(box, () => close());
  useSheetFocus(box, props.player.playerId, stepped);
  const step = stepAt(props.list?.players ?? [], player.playerId);
  const stepTo = (to: TapPlayer): void => setStepped({ from: props.player, to, stay: true });
  const [attempt, setAttempt] = useState(0);
  const [comparing, setComparing] = useState(false);
  const ready = loaded?.kind === "ok" ? loaded : null;
  const [unsaved, setUnsaved] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    setLoaded(null);
    setUnsaved(null);
    setComparing(false);
    if (fetch === undefined || serverUrl === undefined) return;
    if (storage === undefined || token === undefined || player.facts?.earlier === true) return;
    const from = { fetch, serverUrl, storage, token, platform, chosen: place.chosen === true };
    void loadPlayer(from, player.playerId).then((got) => {
      if (live) setLoaded(got);
    });
    return () => {
      live = false;
    };
  }, [player.playerId, platform, player.at?.leagueId, attempt]);
  return (
    <dialog
      ref={box}
      class="otv"
      data-place={props.place}
      aria-labelledby="otv-name"
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
      onClick={(e) => {
        if (e.target === box.current) close(); // the shade around it
      }}
      onKeyDown={(e) => {
        const to = arrowStep(e, step);
        if (to !== null) stepTo(to);
      }}
    >
      <style>{SHEET_CSS}</style>
      <div class="otv-in">
        <Head
          place={place}
          view={ready?.view ?? null}
          onClose={() => close()}
          slide={slide}
          waiting={loaded === null && token !== undefined && player.facts === undefined}
          follow={
            <HeadStar key={player.playerId} place={place} loaded={ready} onSaved={setUnsaved} />
          }
        />
        {step !== null && <Steps step={step} onStep={stepTo} />}
        <Unsaved why={unsaved} />
        <Shown
          place={place}
          loaded={loaded}
          comparing={comparing}
          close={close}
          onCompare={() => setComparing(true)}
          onBack={() => setComparing(false)}
          onRetry={() => setAttempt((n) => n + 1)}
          onStep={(to) => setStepped({ from: props.player, to })}
        />
      </div>
    </dialog>
  );
}
