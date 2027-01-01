/**
 * The demo page: the real panel and store, fed by the made-up draft in scenario.ts
 * instead of a server. `?state=` picks what it shows first (see the links on the
 * page), `?room=1` with the pieces only the panel in a draft room has, `?tab=` the tab, `?frozen=1` stops the clock for still pictures.
 */
import { Fragment, render } from "preact";

import { Position_VALUES, type Position, type Presence } from "../core/api.gen";
import type { FinderState } from "../core/finder";
import { DraftStore } from "../core/state";
import { RoomPieces } from "../extension/room-pieces";
import { LivePanel } from "../ui/LivePanel";
import type { TabId } from "../ui/Panel";
import { PANEL_CSS } from "../ui/styles";
import head600 from "../dashboard/public/fonts/barlow-condensed-600-v1.woff2?url";
import head700 from "../dashboard/public/fonts/barlow-condensed-700-v1.woff2?url";
import {
  DEMO_PLAYERS,
  DEMO_TEAMS,
  demoAuctionBlock,
  demoAuctionMessages,
  demoDraftReport,
  demoDynasty,
  demoMessages,
  demoNews,
} from "./scenario";

/** The headline font of the site and the draft room (issue #1588): every published picture
 * of the panel is taken here, and must look like what a person gets. The same two files the
 * site ships, and the token as the draft room sets it (extension/room.styles.ts). */
const DEMO_FONT_CSS = `${[
  [600, head600],
  [700, head700],
]
  .map(
    ([weight, file]) =>
      `@font-face{font-family:"Barlow Condensed";font-style:normal;font-weight:${weight};font-display:block;src:url(${file}) format("woff2")}`,
  )
  .join("")}.otc{--ot-font-head:"Barlow Condensed","Arial Narrow",system-ui,sans-serif}`;

const params = new URLSearchParams(location.search);
const state = params.get("state") ?? "mine";
const tabParam = params.get("tab");
const tab: TabId =
  tabParam === "odds" || tabParam === "opponents" || tabParam === "report" ? tabParam : "advice";
/** As in a draft room, with the server's "whom you'd get next" (#3248). */
const room = params.get("room") === "1";
const frozen = params.get("frozen") === "1";
/** `?find=jeff&pos=WR`: the finder already filled in (for stills and the browser tests). */
const posParam = params.get("pos");
const finderStart: FinderState = {
  query: (params.get("find") ?? "").slice(0, 60),
  position: (Position_VALUES as readonly string[]).includes(posParam ?? "")
    ? (posParam as Position)
    : null,
};
const FROZEN_NOW = Date.parse("2027-08-28T18:00:38Z");
const now = frozen ? () => FROZEN_NOW : Date.now;

const store = new DraftStore();
let slot: number | null = state === "picker" || state === "noorder" ? null : 7;
let picksMade = state === "waiting" || state === "firstlook" ? 26 : state === "gone" ? 27 : 30;
let collapsed = false;

/** The answer on the person's turn once the whole-draft check has run, which is what a
 * real draft shows. */
function checkedThrough(advice: ReturnType<typeof demoMessages>[2]) {
  if (!advice.advice.onTheClock) return advice;
  const inner = { ...advice.advice.advice, orderedBy: "planner" as const };
  return { ...advice, advice: { ...advice.advice, advice: inner } };
}

/** What waiting costs at each position, as the server sends it with the advice. */
const WAITS = (
  [
    ["QB", 318, 306, 0, 1],
    ["RB", 228, 172, 0, 2],
    ["WR", 214, 196, 2, 2],
    ["TE", 176, 151, 0, 1],
  ] as const
).map(([position, best, later, have, spots]) => ({
  position,
  now: best,
  later,
  have,
  spots,
  full: have >= spots,
}));

/** With what only the room's panel is asked to show here: what waiting costs and, on the
 * person's turn, whom each of the first three leads to. */
function forRoom(advice: ReturnType<typeof demoMessages>[2]) {
  if (!room) return advice;
  const waited = { ...advice, advice: { ...advice.advice, waiting: WAITS } };
  if (!advice.advice.onTheClock) return waited;
  const turn = (pickNo: number, position: Position, name: string, times: number) => ({
    pickNo,
    position,
    runs: 100,
    times,
    players: [{ playerId: `demo:${name}`, name, times, nflTeam: null }],
  });
  const inner = waited.advice.advice;
  const nextPicks = inner.options.slice(0, 3).map((option, i) => ({
    playerId: option.playerId,
    turns: [
      i === 1 ? turn(42, "WR", "Mike Evans", 44) : turn(42, "TE", "Harold Fannin", 55 - i),
      turn(55, "RB", "Rhamondre Stevenson", 34 - i),
    ],
  }));
  return { ...waited, advice: { ...waited.advice, advice: { ...inner, nextPicks } } };
}

/** The quick answer put one player first; the whole-draft check then put the other
 * first, by less than a point: a toss-up, and the name has changed. */
function feedTossUp(advice: ReturnType<typeof demoMessages>[2]): void {
  store.dispatch({ kind: "message", message: advice });
  const [first, second, ...rest] = advice.advice.advice.options;
  if (first === undefined || second === undefined) return;
  // A third within the whole-draft check's line (3 points a season): two names.
  const [third, ...others] = rest;
  const options = [
    { ...second, behindBest: 0 },
    { ...first, behindBest: 0.6 },
    ...(third === undefined ? [] : [{ ...third, behindBest: 2.4 }]),
    ...others,
  ];
  const inner = { ...advice.advice.advice, options, orderedBy: "planner" as const };
  const planned = { ...advice, advice: { ...advice.advice, advice: inner } };
  store.dispatch({ kind: "message", message: planned });
}

/** Between turns, none of the first three likely to last and a later one who is: the
 * list shows him apart ("If those three are gone…"). */
function feedFirstLook(advice: ReturnType<typeof demoMessages>[2]): void {
  // `?chances=30,40,90`: the chances (percent) to be there at the person's pick.
  const given = (params.get("chances") ?? "")
    .split(",")
    .map((text) => Number.parseInt(text, 10) / 100)
    .filter((chance) => Number.isFinite(chance));
  const chances = given.length > 0 ? given : [0.3, 0.4, 0.5, 0.6, 0.45, 0.85];
  const options = advice.advice.advice.options.map((option, index) => ({
    ...option,
    pHere: chances[index] ?? 0.2,
  }));
  const inner = { ...advice.advice.advice, options };
  store.dispatch({
    kind: "message",
    message: { ...advice, advice: { ...advice.advice, advice: inner } },
  });
}

/** Late in the draft with a WR spot still open and a bench player the best pick: the
 * card says why the open spot is passed over. */
function feedOpenSpot(
  live: ReturnType<typeof demoMessages>[0],
  availability: ReturnType<typeof demoMessages>[1],
  advice: ReturnType<typeof demoMessages>[2],
): void {
  const mine = advice.advice.managerId;
  const teams = live.snapshot.teams.map((team) =>
    team.managerId === mine
      ? {
          ...team,
          openSlots: { WR: 1, BN: 1 },
          entries: Array.from(
            { length: 14 },
            (_, at) => team.entries[at % team.entries.length] as (typeof team.entries)[number],
          ),
        }
      : team,
  );
  store.dispatch({ kind: "message", message: { ...live, snapshot: { ...live.snapshot, teams } } });
  store.dispatch({ kind: "message", message: availability });
  const [first, ...rest] = advice.advice.advice.options;
  if (first === undefined) return;
  const bench = { ...first, role: "bench" as const, slot: null, replaces: null, depth: 2 };
  const inner = { ...advice.advice.advice, options: [bench, ...rest], openSlots: ["WR" as const] };
  store.dispatch({
    kind: "message",
    message: { ...advice, advice: { ...advice.advice, advice: inner } },
  });
}

/** The player first on the list for pick 6.08 is taken by the next pick: the list is
 * still the old one, and the line says who is gone. */
function feedGone(options: Parameters<typeof demoMessages>[0]): void {
  const [early, availability, advice] = demoMessages({
    ...options,
    picksMade: options.picksMade - 1,
  });
  store.dispatch({ kind: "message", message: early });
  store.dispatch({ kind: "message", message: availability });
  store.dispatch({ kind: "message", message: advice });
  const [live] = demoMessages(options);
  const best = advice.advice.advice.options[0];
  if (best === undefined) return;
  const picks = live.snapshot.picks.map((pick, i) =>
    i === options.picksMade - 1
      ? {
          ...pick,
          player: {
            ...pick.player,
            platformId: best.playerId.replace("sleeper:", ""),
            playerKey: best.playerId,
            name: best.name,
            position: best.position,
            nflTeam: best.nflTeam,
          },
        }
      : pick,
  );
  store.dispatch({ kind: "message", message: { ...live, snapshot: { ...live.snapshot, picks } } });
}

/** The pick before the person's turn has just landed and took the player the advice
 * (worked out a pick earlier) says to take; new advice is still on its way. */
function feedStale(
  live: ReturnType<typeof demoMessages>[0],
  options: Parameters<typeof demoMessages>[0],
  picksMade: number,
): void {
  // The pick before the person's turn has just landed and took the player the
  // advice (worked out a pick earlier) says to take; new advice is still on its way.
  const [, oldReport, oldAdvice] = demoMessages({ ...options, picksMade: picksMade - 1 });
  const best = oldAdvice.advice.advice.options[0];
  const picks = live.snapshot.picks.map((pick, i) =>
    i === picksMade - 1 && best !== undefined
      ? {
          ...pick,
          player: {
            ...pick.player,
            platformId: best.playerId.replace("sleeper:", ""),
            playerKey: best.playerId,
            name: best.name,
            position: best.position,
            nflTeam: best.nflTeam,
          },
        }
      : pick,
  );
  store.dispatch({
    kind: "message",
    message: { ...live, snapshot: { ...live.snapshot, picks } },
  });
  store.dispatch({ kind: "message", message: oldReport });
  store.dispatch({ kind: "message", message: oldAdvice });
}

function feedReport(live: ReturnType<typeof demoMessages>[0]): void {
  // The draft is over: the final board, then the draft report.
  const snapshot = { ...live.snapshot, status: "complete" as const, onTheClock: null };
  store.dispatch({ kind: "message", message: { ...live, feed: "finished", snapshot } });
  store.dispatch({ kind: "message", message: demoDraftReport() });
}

type Live = ReturnType<typeof demoMessages>[0];
type Options = Parameters<typeof demoMessages>[0];

/** Before the draft starts, Sleeper may not have set the order: no team has a column. */
function feedNoOrder(live: Live): void {
  const snapshot = { ...live.snapshot, status: "pre_draft" as const, picks: [], picksMade: 0 };
  snapshot.context = { ...snapshot.context, slotToManagerId: {} };
  store.dispatch({ kind: "message", message: { ...live, snapshot } });
}

/** The states that are fed their own way, from the board's first message. */
const SPECIAL_STATES: Record<string, ((live: Live, options: Options) => void) | undefined> = {
  report: (live) => feedReport(live),
  noorder: (live) => feedNoOrder(live),
  stale: (live, options) => feedStale(live, options, options.picksMade ?? 0),
};

const AUCTION_STATES = new Set(["auction", "auctionbuy", "nominate", "nominating"]);

/** The auction: a player on the block, or (`nominate`, `nominating`) nobody up and the
 * draft saying whose turn it is to put one up: the person's, or team 4's. */
function feedAuction(options: Parameters<typeof demoMessages>[0]): void {
  const messages = demoAuctionMessages(options, state === "auctionbuy");
  for (const message of messages) store.dispatch({ kind: "message", message });
  if (state === "nominate" || state === "nominating") {
    const nominatingSlot = state === "nominate" ? (slot ?? 7) : 4;
    store.dispatch({ kind: "block", news: { block: null, at: now(), nominatingSlot } });
    return;
  }
  store.dispatch({ kind: "block", news: demoAuctionBlock(messages[1], now()) });
}

/** Our pick (31) was just made: the board has it, the answer is still the one for it. */
function feedTook(options: Parameters<typeof demoMessages>[0]): void {
  const [live, availability, advice] = demoMessages(options);
  const [after] = demoMessages({ ...options, picksMade: 31 });
  for (const message of [live, availability, advice, after]) {
    store.dispatch({ kind: "message", message });
  }
}

const OWN_FEEDS: Record<
  string,
  ((options: Parameters<typeof demoMessages>[0]) => void) | undefined
> = {
  gone: (options) => feedGone({ ...options, picksMade }),
  took: feedTook,
};

function feed(): void {
  const lastPickAt = new Date(now() - 38_000).toISOString();
  const options = { picksMade, slot: slot ?? 7, lastPickAt };
  const own = OWN_FEEDS[state];
  if (own !== undefined) {
    own(options);
    return;
  }
  if (AUCTION_STATES.has(state)) {
    feedAuction(options);
    return;
  }
  const [live, availability, plain] = demoMessages(options);
  const advice = forRoom(plain);
  const special = SPECIAL_STATES[state];
  if (special !== undefined) {
    special(live, options);
    return;
  }
  if (state === "openspot") {
    feedOpenSpot(live, availability, advice);
    return;
  }
  store.dispatch({ kind: "message", message: live });
  if (slot === null) return;
  store.dispatch({ kind: "message", message: availability });
  if (state === "firstlook") {
    feedFirstLook(advice);
    return;
  }
  if (state === "tossup") {
    feedTossUp(advice);
    return;
  }
  if (state === "checking") {
    // The first answer on the turn; the whole-draft check has not finished.
    store.dispatch({
      kind: "message",
      message: { ...advice, planPending: true },
    });
    return;
  }
  store.dispatch(
    state === "noadvice"
      ? {
          kind: "message",
          message: {
            type: "adviceUnavailable",
            detail: "advice is not set up here",
          },
        }
      : {
          kind: "message",
          message:
            state === "dynasty" || state === "rookie"
              ? demoDynasty(advice, state === "dynasty" ? "startup" : "rookie")
              : checkedThrough(advice),
        },
  );
  // Made-up news from the checks between picks (servers with them on only).
  if (state === "news") store.dispatch({ kind: "message", message: demoNews(advice) });
}

function drawBoard(): void {
  const board = document.getElementById("board");
  const round = document.getElementById("round");
  if (board === null || round === null) return;
  board.replaceChildren();
  const cells = Math.max(48, Math.ceil((picksMade + 1) / DEMO_TEAMS) * DEMO_TEAMS);
  for (let i = 0; i < cells; i += 1) {
    const row = Math.floor(i / DEMO_TEAMS);
    const column = i % DEMO_TEAMS;
    // A snake board: even rows run right to left.
    const pick = row % 2 === 0 ? i : row * DEMO_TEAMS + (DEMO_TEAMS - 1 - column);
    const player = pick < picksMade ? DEMO_PLAYERS[pick] : undefined;
    const cell = document.createElement("div");
    if (player !== undefined) {
      cell.dataset.pos = player.position;
      cell.textContent = `${player.name} · ${player.position}`;
    }
    board.append(cell);
  }
  round.textContent = `Round ${Math.ceil((picksMade + 1) / DEMO_TEAMS)} of 15`;
}

/** The demo's word on each team (a server keeps this per draft). */
let said: Readonly<Record<number, Presence>> = {};

const Pieces = room ? RoomPieces : Fragment;

function show(): void {
  const host = document.getElementById("overlay");
  if (host === null) return;
  host.style.cssText = collapsed
    ? "inset: auto 16px 16px auto; width: auto; border: 0; box-shadow: none; overflow: visible; border-radius: 20px;"
    : "";
  render(
    <>
      <style>{DEMO_FONT_CSS + PANEL_CSS}</style>
      <Pieces>
        {" "}
        <LivePanel
          waitCosts={room}
          store={store}
          slot={slot}
          collapsed={collapsed}
          initialTab={tab}
          initialFinder={finderStart}
          now={now}
          onChooseSlot={(chosen) => {
            slot = chosen;
            feed();
            show();
          }}
          onRetry={() => {
            store.dispatch({ kind: "status", status: { phase: "open" } });
            feed();
          }}
          onCollapse={(value) => {
            collapsed = value;
            show();
          }}
          onOpenSettings={() => undefined}
          tags={NO_MARKS}
          saveTag={saved}
          onSayPresence={(team, presence) => {
            // No server here: keep the word as the server would, and answer at once.
            said = { ...said, [team]: presence };
            const teams = Object.entries(said)
              .filter(([, word]) => word !== "auto")
              .map(([column, word]) => ({ slot: Number(column), presence: word }));
            store.dispatch({ kind: "saying", slot: team });
            store.dispatch({ kind: "said", teams });
          }}
        />
      </Pieces>{" "}
    </>,
    host,
  );
}

/** Nothing kept yet; the panel offers stars once it has the tags. */
const NO_MARKS = new Map<string, never>();

/** No server here: a star is kept as the server would keep it. The same function at every
 * draw, so the stars hold their state. */
function saved(): Promise<boolean> {
  return Promise.resolve(true);
}

if (state === "connecting") {
  store.dispatch({ kind: "status", status: { phase: "connecting", attempt: 1 } });
} else if (state === "offline") {
  store.dispatch({
    kind: "status",
    status: { phase: "stopped", reason: "gaveUp", detail: "" },
  });
} else if (state === "lost") {
  // The connection dropped 9 s ago with the person on the clock: the board stays.
  store.dispatch({ kind: "status", status: { phase: "open" }, at: now() - 12_000 });
  feed();
  store.dispatch({
    kind: "status",
    status: { phase: "waiting", attempt: 1, retryInMs: 5_000, why: "", code: 1006 },
    at: now() - 9_000,
  });
} else {
  store.dispatch({ kind: "status", status: { phase: "open" } });
  feed();
}
drawBoard();
show();

document.getElementById("next")?.addEventListener("click", () => {
  if (picksMade >= DEMO_PLAYERS.length - 12) return;
  picksMade += 1;
  feed();
  drawBoard();
});
document.getElementById("reset")?.addEventListener("click", () => {
  picksMade = 24;
  feed();
  drawBoard();
});
