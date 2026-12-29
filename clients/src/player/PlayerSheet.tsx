/**
 * The player view: a sheet from the bottom of a phone, a panel at the right of a laptop. It
 * shows what the server already knows about one player in one league: who has him, this
 * week, the rest of the season, his points week by week. It gives no advice of its own; its
 * buttons lead to the pages that do. Loaded with `import()` by Tap.tsx, never by a page.
 */
import { PlanAddRow } from "./plan-add";
import type { JSX } from "preact";
import { useContext, useEffect, useLayoutEffect, useMemo, useRef, useState } from "preact/hooks";

import type { PlayerView } from "../core/api.gen";
import { clock, weekday } from "../core/clock";
import { injuryView } from "../core/injury";
import { bareId } from "../core/player-id";
import { notReady } from "../league/load";
import { platformLink, siteName } from "../league/platform-link";
import { clockLine } from "../league/clock-line";
import { OnlyPages } from "../league/limit";
import { ownedNotes, percent } from "../league/owned";
import { browserTabHistory, type TabHistory } from "../league/tab-history";
import { Icon } from "../site/Icon";
import { showDialog, type Slide, useOverPage, useSlide } from "../site/over-page";
import { Problem } from "../site/Problem";
import { PlayerPic } from "../ui/PlayerPic";
import { sourceOf } from "../ui/pics";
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
import { SHEET_CSS } from "./styles";
import type { Facts, PlayerLeague, TapPlayer } from "./Tap";
import { wishTrade } from "./trade-wish";
import { type Now, nowOf, satOut, WeekBars, weeksOf } from "./WeekBars";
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

/** "Fri 3:30 PM" on this device's clock. */
function when(at: string): string {
  const time = new Date(at);
  if (Number.isNaN(time.getTime())) return "";
  return `${weekday(time)} ${clock(time)}`;
}

/** On a computer in the practice room: next to the row that was tapped, its top level
 * with the row's, so the list, the title and the advice stay readable. Where the page has
 * one column (an upright tablet) there is no room beside it: it opens under the row, or
 * over it near the bottom. */
function besideRow(dialog: HTMLElement | null, from: HTMLElement): void {
  const row = from.closest(".ot-taps");
  if (dialog === null || row === null || globalThis.innerWidth < 700) return;
  const at = row.getBoundingClientRect();
  const { offsetWidth: width, offsetHeight: height } = dialog;
  // Someone up for bids is on the right with the advice: the view goes to its left.
  const left = row.matches(".otc-block") ? at.left - 16 - width : at.right + 16;
  const fits = left >= 8 && left + width <= globalThis.innerWidth - 8;
  const under = at.bottom + 8;
  const over = at.top - 8 - height;
  const top = fits ? at.top : under + height <= globalThis.innerHeight - 8 ? under : over;
  dialog.style.setProperty("left", `${Math.round(fits ? left : Math.max(at.left, 8))}px`);
  dialog.style.setProperty("top", `${Math.round(top)}px`);
}

/** A card opened beside a row near the bottom is moved up until it is all on the screen. */
function keepInWindow(dialog: HTMLElement | null): void {
  if (dialog === null || dialog.style.top === "") return;
  const room = globalThis.innerHeight - dialog.offsetHeight - 8;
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
  return at !== undefined && at.bottom > 0 && at.top < globalThis.innerHeight ? button : null;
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
      const menu = document.querySelector(above)?.getBoundingClientRect().bottom ?? 0;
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

function ownerWords(view: PlayerView): string | null {
  if (view.status === "yours")
    return view.ahead?.inReserve === true ? "On your team, on reserve" : "On your team";
  if (view.status === "free") return "Free in your league";
  if (view.status === "taken") return view.owner === null ? "On another team" : `On ${view.owner}`;
  return null;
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
  /** Puts another player beside him; not there when he has no numbers to compare. */
  readonly onCompare?: (() => void) | undefined;
  readonly comparing?: boolean;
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
          <Injury status={player.injury ?? null} part={view?.bodyPart ?? null} />
        </p>
        <Practice line={view?.practice} team={team} />
        <Preseason brief={view?.preseason} />
        {owner !== null && (
          <p class="otv-owner" data-status={view?.status}>
            {owner}
          </p>
        )}
      </div>
      <span class="otv-tools">
        <button type="button" class="otv-close" aria-label="Close" onClick={props.onClose}>
          <Icon name="x" />
        </button>
        {props.onCompare !== undefined && (
          <button
            type="button"
            class="otv-close otv-compare"
            aria-label="Compare with another player"
            title="Compare"
            aria-pressed={props.comparing === true}
            onClick={props.onCompare}
          >
            <Icon name="scale" />
          </button>
        )}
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

function gameWords(view: PlayerView): string[] {
  const game = view.matchup;
  if (view.ahead !== null && view.ahead.week === view.byeWeek) return ["bye week"];
  if (game === null) return ["expected"];
  return [against(game), when(game.kickoff)].filter((part) => part !== "");
}

type Game = NonNullable<PlayerView["matchup"]>;

interface TileWords {
  readonly value: string;
  readonly under: string[];
  readonly live?: string | undefined;
}

const against = (game: Game): string =>
  game.opponent === null ? "" : `${game.home ? "vs" : "at"} ${game.opponent}`;

/** Once his game has started: what he has, how far it has got, and how old that is. */
function playingWords(game: Game, now: Now, team: string | null): TileWords {
  const { points, final } = now;
  // The server sends a game still on only with points read in the last few minutes.
  const stage = final || game.over ? "done" : "playing";
  const clock = clockLine(team, game.game, stage, true);
  // A line each in the narrow tile, so the score is never broken at its hyphen.
  const score = clock === null ? [] : [clock.score, clock.time];
  const live = clock?.live === true ? clock.time : undefined;
  if (points === null)
    return {
      value: game.over || clock?.live === false ? "Played" : "Playing",
      under: score.length > 0 ? score : [against(game)],
      live,
    };
  // The day goes without saying: a game is over the day it began.
  const read = game.scoredAt ? `read ${when(game.scoredAt).replace(/^\w+ /, "")}` : "";
  return {
    value: points.toFixed(1),
    under: [
      ...(score.length > 0
        ? score
        : [[final ? "final" : "so far", against(game)].filter((part) => part !== "").join(", ")]),
      read,
    ].filter((part) => part !== ""),
    live,
  };
}

/** This week's tile: his points and his game, or, ruled out, that and why instead of a 0. */
function nowWords(
  view: PlayerView,
  week: { readonly points: number },
  team: string | null,
): TileWords {
  const now = nowOf(view);
  if (now !== null && view.matchup !== null && !satOut(view, now))
    return playingWords(view.matchup, now, team);
  const injury = injuryView(view.ahead?.player.injury);
  if (injury === null || injury.quiet || (now === null && week.points > 0))
    return { value: week.points.toFixed(1), under: gameWords(view) };
  return { value: injury.tag, under: view.bodyPart === null ? [] : [view.bodyPart] };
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

function Tiles(props: {
  readonly view: PlayerView;
  readonly team: string | null;
  readonly position: string | null;
  readonly platform: SheetProps["platform"];
  readonly parts?: Parts | undefined;
}): JSX.Element | null {
  const { view, position } = props;
  const { ahead, season } = view;
  const thisWeek = ahead?.weeks.find((w) => w.week === ahead.week);
  const [open, setOpen] = useState(false);
  const now = props.parts === undefined ? null : scoredSoFar(view);
  const tap = now === null ? undefined : { open, toggle: () => setOpen(!open) };
  const tiles = [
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
    season !== null && (
      <Tile
        key="season"
        name="This season"
        value={`${position ?? "No. "}${season.rank}`}
        under={[`${season.perGame.toFixed(1)} a game`]}
      />
    ),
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

/** The buttons under him. Where no tab can be opened, only the way to the site is left:
 * the others would do nothing. */
function shownWays(all: JSX.Element[], tabs: boolean): JSX.Element | null {
  const buttons = tabs ? all : all.filter((button) => button.key === "site");
  return buttons.length === 0 ? null : <div class="otv-actions">{buttons}</div>;
}

/** One or two ways on: to the page of ours that decides, or to the site where a free
 * player is added. */
function Actions(props: {
  readonly place: SheetProps;
  readonly loaded: Ready;
  readonly close: (next?: () => void) => void;
}): JSX.Element | null {
  const { place, loaded, close } = props;
  const { player, platform, view: tab } = place;
  const { status, ahead } = loaded.view;
  if (ahead === null || status === null) return null; // out of season: nothing to do
  const go = (id: string) => () => close(() => place.onOpenTab?.(id));
  const trade = (kind: "get" | "give") => () => {
    wishTrade({ kind, playerId: player.playerId, name: player.name });
    go("trade")();
  };
  const seeOnWaivers = (): void =>
    close(() => {
      place.onOpenTab?.("waivers");
      showRow(player.playerId);
    });
  const canTrade = tab !== "trade" && TRADED.has(ahead.player.position ?? "");
  const whole = useContext(OnlyPages) === null;
  const site = whole ? siteLink(place, loaded) : null;
  const buttons = [
    status === "yours" && tab !== "lineup" && (
      <button key="lineup" type="button" class="ot-btn" onClick={go("lineup")}>
        See your lineup
      </button>
    ),
    status !== "free" && canTrade && (
      <button
        key="trade"
        type="button"
        class="ot-btn"
        onClick={trade(status === "yours" ? "give" : "get")}
      >
        Find a trade for him
      </button>
    ),
    // First, so it is on the first screen of a short phone.
    site !== null && (
      <a key="site" class="ot-btn" href={site} target="_blank" rel="noopener noreferrer">
        Open your team on {siteName(platform)}
      </a>
    ),
    status === "free" && tab !== "waivers" && (
      <button key="waivers" type="button" class="ot-btn" onClick={seeOnWaivers}>
        See him on Waivers
      </button>
    ),
  ]
    .filter((button) => button !== false && button !== null)
    // Our other pages show the chosen league, which may not be his.
    .filter((button) => player.at === undefined || button.key === "site");
  return shownWays(buttons, place.onOpenTab !== undefined);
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

const TIMED = new Set(["QB", "RB", "WR", "TE"]);

/** Under an injury that names a part of the body: what others with it missed. */
function HowLong({ view }: { readonly view: PlayerView }): JSX.Element | null {
  const position = view.ahead?.player.position;
  if (!view.injuryPart || position === undefined || position === null) return null;
  if (!TIMED.has(position)) return null;
  return (
    <p class="otv-note">
      <a class="ots-asked" href={howLong(view.injuryPart, position)}>
        How long this usually takes
      </a>
    </p>
  );
}

/** What stands out about him, under his name line; fetched only when something does. */
function Stands(props: Parameters<typeof Body>[0]): JSX.Element | null {
  const [Part, setPart] = useState<(typeof import("./StandsOut"))["StandsOut"] | null>(null);
  const { view } = props.loaded;
  const facts = view.standsOut;
  const has = facts !== undefined && facts.length > 0;
  useEffect(() => {
    if (!has) return;
    let gone = false;
    import("./StandsOut").then(
      (module) => {
        if (!gone) setPart(() => module.StandsOut);
      },
      () => undefined,
    );
    return () => {
      gone = true;
    };
  }, [has]);
  if (Part === null || facts === undefined || !has) return null;
  const open = props.place.onOpenTab;
  return (
    <Part
      facts={facts}
      position={view.ahead?.player.position ?? props.place.player.position ?? ""}
      onDefenses={open === undefined ? undefined : () => props.close(() => open("allowed"))}
    />
  );
}

/** How he is used, under his games: its script comes only when there is something to show. */
function Used(props: {
  readonly usage: PlayerView["usage"];
  /** The season is on, so there is a page on who is playing more. */
  readonly inSeason: boolean;
}): JSX.Element | null {
  const [Part, setPart] = useState<(typeof import("./Usage"))["Usage"] | null>(null);
  const asked = (props.usage?.length ?? 0) > 0;
  useEffect(() => {
    if (!asked) return;
    // It adds to the view: without it, the rest is all there.
    import("./Usage").then(
      (module) => setPart(() => module.Usage),
      () => undefined,
    );
  }, [asked]);
  if (Part === null) return null;
  return (
    <>
      <Part usage={props.usage} />
      {props.inSeason && (
        <p class="otv-note">
          <a class="ots-asked" href={PLAYING_TIME}>
            Who is playing more or less
          </a>
        </p>
      )}
    </>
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

/** How often he has had a good week, under his game log: its script comes only when he has
 * played a game. */
function GoodWeeks(props: {
  readonly view: PlayerView;
  readonly position: string | null | undefined;
}): JSX.Element | null {
  const [Part, setPart] = useState<(typeof import("./SteadyStrip"))["Steady"] | null>(null);
  const asked = props.view.games.some((game) => game.points !== null);
  useEffect(() => {
    if (!asked) return;
    // It adds to the view: without it, the rest is all there.
    import("./SteadyStrip").then(
      (module) => setPart(() => module.Steady),
      () => undefined,
    );
  }, [asked]);
  return Part === null ? null : <Part games={props.view.games} position={props.position} />;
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
      <div class="otv-tiles otv-wait" aria-hidden="true">
        <i />
        <i />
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

/** His way through this league, and his earlier seasons. */
function Beyond(props: { readonly place: SheetProps; readonly loaded: Ready }): JSX.Element {
  return (
    <>
      <League {...props} />
      <Earlier place={props.place} loaded={props.loaded} />
      <Hurt place={props.place} loaded={props.loaded} />
    </>
  );
}

function Body(props: {
  readonly place: SheetProps;
  readonly loaded: Ready;
  readonly close: (next?: () => void) => void;
}): JSX.Element {
  const { view } = props.loaded;
  // The sample league has no answers for what his points are made of, adding him, his way
  // through the league or earlier seasons: those are left out.
  const whole = useContext(OnlyPages) === null;
  const weeks = weeksOf(view);
  const empty = view.ahead === null && view.season === null;
  const latest = latestWords(view.latest);
  const parts = whole ? partsFor(props.place, props.loaded.leagueId) : undefined;
  return (
    <div class="otv-body" data-came>
      {view.closed !== null && <p class="otv-note">{notReady({ detail: view.closed }).message}</p>}
      <Stands {...props} />
      <Tiles
        view={view}
        team={known(props.place.player, view).team ?? null}
        position={view.ahead?.player.position ?? props.place.player.position}
        platform={props.place.platform}
        parts={parts}
      />
      {latest.length > 0 && (
        <p class="otv-latest">
          {latest.map((part) => (
            <span key={part}>{part}</span>
          ))}
        </p>
      )}
      <HowLong view={view} />
      <Help place={props.place} loaded={props.loaded} />
      {weeks.length > 0 && <WeekBars weeks={weeks} team={known(props.place.player, view).team} />}
      {weeks.length === 0 && empty && <p class="otv-note">{nothing(view)}</p>}
      <Actions {...props} />
      {/* Under the buttons, which stay in reach on a short screen. */}
      <AmongAll place={props.place} view={view} />
      <GameLog weeks={weeks} parts={parts} />
      <GoodWeeks
        view={view}
        position={view.ahead?.player.position ?? props.place.player.position}
      />
      <Used usage={view.usage} inSeason={view.ahead !== null} />
      <Splits at={{ ...props.place, leagueId: props.loaded.leagueId }} view={view} />
      {whole && <Beyond {...props} />}
      {!empty && <p class="otv-source">{sourceWords(view)}</p>}
    </div>
  );
}

/** His numbers as the page already had them: no request. */
function FactsBody(props: {
  readonly facts: Facts;
  readonly platform: SheetProps["platform"];
  readonly onStep: (player: TapPlayer) => void;
  readonly close: (next?: () => void) => void;
}): JSX.Element {
  const { facts, close } = props;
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
      {facts.extra}
      {standing !== undefined && (
        <StandingPart
          standing={standing}
          platform={props.platform}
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
  readonly onBack: () => void;
  readonly onRetry: () => void;
}): JSX.Element | null {
  const { loaded, comparing, close } = props;
  if (loaded?.kind === "ok") {
    const place = placeOfAnswer(props.place, loaded);
    return comparing ? (
      <Compared place={place} loaded={loaded} onBack={props.onBack} />
    ) : (
      <Body place={place} loaded={loaded} close={close} />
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
        <FactsBody facts={facts} platform={place.platform} onStep={props.onStep} close={close} />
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
  return { ...props, ...his, player, platform: at.platform };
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
  const whole = useContext(OnlyPages) === null;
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
          onCompare={whole && canCompare(ready) ? () => setComparing((on) => !on) : undefined}
          comparing={comparing}
          follow={
            whole && ready ? (
              <Star key={player.playerId} place={place} loaded={ready} onSaved={setUnsaved} />
            ) : null
          }
        />
        {step !== null && <Steps step={step} onStep={stepTo} />}
        <Unsaved why={unsaved} />
        <Shown
          place={place}
          loaded={loaded}
          comparing={comparing}
          close={close}
          onBack={() => setComparing(false)}
          onRetry={() => setAttempt((n) => n + 1)}
          onStep={(to) => setStepped({ from: props.player, to })}
        />
      </div>
    </dialog>
  );
}
