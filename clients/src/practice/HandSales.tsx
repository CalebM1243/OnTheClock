/**
 * An auction the person enters by hand: who is up (so the panel prices him), then who won
 * him and for how much. Built for the room's speed: Enter moves from the name to the team
 * to the price and records the sale, a finger can tap a team, and every team's money and
 * most it can bid stay in sight. Any sale can be fixed where it stands.
 */
import type { ComponentChildren, JSX, RefObject } from "preact";
import { useEffect, useLayoutEffect, useRef, useState } from "preact/hooks";

import type { LeaguemateOut, SaleOut } from "../core/api.gen";
import { bareId } from "../core/player-id";
import type { Sender } from "./Board";
import { describe, EndDraft, useMatches } from "./Hand";
import {
  dollars,
  practiceState,
  putUpForBids,
  recordSale,
  undoPick,
  type Client,
  type PracticeState,
} from "./load";
import { teamMeant, type SaleTeam } from "./sale-team";

const UNLISTED = "unlisted";
const MOST_DOLLARS = 100_000;

interface Up {
  readonly playerId: string;
  readonly label: string;
}

interface Said {
  readonly playerId: string;
  readonly words: string;
}

interface Props {
  readonly api: Client;
  readonly draft: PracticeState;
  readonly onNew: () => void;
  readonly sender: Sender;
  readonly onGone: (status: number) => void;
  readonly keyForm?: ComponentChildren;
  /** What the panel says of the player up. */
  readonly said: Said | null;
}

const nameOf = (draft: PracticeState, team: LeaguemateOut): string =>
  team.slot === draft.slot ? "You" : team.name;

const teamsOf = (draft: PracticeState): readonly SaleTeam[] =>
  draft.leaguemates.map((team) => ({ slot: team.slot, name: nameOf(draft, team) }));

/** The most a team can bid: every other open spot keeps its dollar. */
const mostFor = (team: LeaguemateOut): number =>
  Math.max(0, (team.budgetLeft ?? 0) - Math.max(0, (team.spotsLeft ?? 0) - 1));

/** The name being typed and who it matches; Enter takes the first once it is known. */
function useName(props: Props, take: (playerId: string, label: string) => void) {
  const { api, draft, sender } = props;
  const [query, setQuery] = useState("");
  const wanted = useRef(false);
  const typed = query.trim();
  const { players, forQuery, problem } = useMatches(api, draft, typed, props.onGone);
  const ready = forQuery === typed;
  const first = ready && typed !== "" ? (players[0] ?? null) : null;
  const enterName = (): void => {
    if (typed === "") sender.setProblem("Type part of a name first.");
    else if (!ready) wanted.current = true;
    else if (first === null) {
      sender.setProblem("Nobody left matches that. Try part of the last name.");
    } else take(first.playerId, describe(first));
  };
  // Enter pressed before the matches for the typed name arrived: take them when they do.
  useEffect(() => {
    if (wanted.current && ready) enterName();
  }, [ready, forQuery, players]);
  return {
    query,
    type: (text: string) => {
      wanted.current = false;
      setQuery(text);
    },
    reset: () => {
      wanted.current = false;
      setQuery("");
    },
    players,
    first,
    looking: typed !== "" && !ready,
    problem,
    enterName,
  };
}

/** What is sent: the sale as filled in (or a word on what it lacks), and the undo. `done`
 * empties the boxes once the server has it. */
function saleSends(
  props: Props,
  filled: {
    readonly up: Up | null;
    readonly team: SaleTeam | null;
    readonly price: string;
    readonly saleNo: number;
  },
  done: { readonly sold: () => void; readonly undone: () => void },
): { readonly sell: () => void; readonly undo: () => void } {
  const { api, draft, sender } = props;
  const { up, team, price, saleNo } = filled;
  const fresh = (): Promise<PracticeState | null> =>
    practiceState(api, draft.draftId).then((a) => (a.ok ? a.value : null));
  const send = (call: () => ReturnType<typeof recordSale>, then: () => void): void => {
    sender.send(async () => {
      const answer = await call();
      if (answer.ok) then();
      return answer;
    }, fresh);
  };
  const sell = (): void => {
    const amount = dollars(price, MOST_DOLLARS);
    if (up === null) sender.setProblem("Say who is up first.");
    else if (team === null) sender.setProblem("Say who won him: a team's name or number.");
    else if (amount === null || amount < 1) sender.setProblem("Type the price in whole dollars.");
    else {
      const sale = { playerId: up.playerId, slot: team.slot, price: amount, saleNo };
      send(() => recordSale(api, draft.draftId, sale), done.sold);
    }
  };
  const undo = (): void => send(() => undoPick(api, draft.draftId, draft.picksMade), done.undone);
  return { sell, undo };
}

/** Focuses a box once it is on the page: the winner's and price's appear with the player. */
function useFocusNext(): { readonly next: (box: RefObject<HTMLInputElement | null>) => void } {
  const wanted = useRef<RefObject<HTMLInputElement | null> | null>(null);
  const [asked, setAsked] = useState(0);
  useLayoutEffect(() => {
    wanted.current?.current?.focus();
    wanted.current = null;
  }, [asked]);
  return {
    next: (box) => {
      wanted.current = box;
      setAsked((n) => n + 1);
    },
  };
}

/** The player up, and what was typed for him, set aside while an earlier sale is fixed. */
interface Aside {
  readonly up: Up;
  readonly winner: string;
  readonly price: string;
}

/** Not through the sender: the next box is typed in while this is on its way, and a player
 * the panel couldn't be told of can still be sold. */
function tellPanel(props: Props, playerId: string | null): void {
  void putUpForBids(props.api, props.draft.draftId, playerId).then((answer) => {
    if (!answer.ok && answer.status === 404) props.onGone(404);
  });
}

/** Holds the player who was up while a fix is open; `take` gives them back once. */
function useAside() {
  const held = useRef<Aside | null>(null);
  return {
    keep: (aside: Aside) => {
      held.current = aside;
    },
    drop: () => {
      held.current = null;
    },
    take: (): Aside | null => {
      const was = held.current;
      held.current = null;
      return was;
    },
  };
}

/** What is in the boxes under the name, and the boxes themselves. */
function useBoxes() {
  const [up, setUp] = useState<Up | null>(null);
  const [winner, setWinner] = useState("");
  const [price, setPrice] = useState("");
  const [fixing, setFixing] = useState<number | null>(null);
  const nameBox = useRef<HTMLInputElement>(null);
  const winnerBox = useRef<HTMLInputElement>(null);
  const priceBox = useRef<HTMLInputElement>(null);
  return {
    up,
    setUp,
    winner,
    setWinner,
    price,
    setPrice,
    fixing,
    setFixing,
    nameBox,
    winnerBox,
    priceBox,
  };
}

/** Fixing an earlier sale, and giving that up; `back` returns the boxes to how they were,
 * with the player who was up priced again. */
function corrections(
  props: Props,
  on: {
    readonly boxes: ReturnType<typeof useBoxes>;
    readonly aside: ReturnType<typeof useAside>;
    readonly focus: ReturnType<typeof useFocusNext>;
    readonly clear: () => void;
    readonly show: (playerId: string | null) => void;
  },
) {
  const { boxes, aside, focus, clear, show } = on;
  const { up, winner, price, fixing } = boxes;
  const back = (): void => {
    const was = aside.take();
    clear();
    if (was === null) return;
    boxes.setUp(was.up);
    boxes.setWinner(was.winner);
    boxes.setPrice(was.price);
    show(was.up.playerId === UNLISTED ? null : was.up.playerId);
    focus.next(boxes.winnerBox);
  };
  const fix = (sale: SaleOut): void => {
    props.sender.setProblem(null);
    if (fixing === null && up !== null) aside.keep({ up, winner, price });
    boxes.setUp({ playerId: sale.playerId, label: sale.name });
    boxes.setWinner(String(sale.slot));
    boxes.setPrice(String(sale.price));
    boxes.setFixing(sale.number);
    focus.next(boxes.priceBox);
  };
  const cancel = (): void => {
    props.sender.setProblem(null);
    if (fixing !== null) {
      back();
      return;
    }
    if (up !== null) show(null);
    clear();
  };
  return { back, fix, cancel };
}

/** The sale being entered (or, with `fixing`, corrected), and what its buttons do. */
function useSale(props: Props) {
  const { draft, sender } = props;
  const boxes = useBoxes();
  const { up, setUp, winner, setWinner, price, setPrice, fixing, setFixing } = boxes;
  const { nameBox, winnerBox, priceBox } = boxes;
  const show = (playerId: string | null): void => tellPanel(props, playerId);
  const clear = (): void => {
    name.reset();
    setUp(null);
    setWinner("");
    setPrice("");
    setFixing(null);
    nameBox.current?.focus();
  };
  const take = (playerId: string, label: string): void => {
    sender.setProblem(null);
    name.reset();
    aside.drop(); // the next player up takes the place of one set aside
    setWinner("");
    setPrice("");
    setUp({ playerId, label });
    setFixing(null);
    show(playerId === UNLISTED ? null : playerId);
    focus.next(winnerBox);
  };
  const name = useName(props, take);
  const focus = useFocusNext();
  const aside = useAside();
  useEffect(() => nameBox.current?.focus(), [draft.draftId]);

  const team = teamMeant(winner, teamsOf(draft), draft.slot);
  const saleNo = fixing ?? draft.picksMade + 1;
  const { back, fix, cancel } = corrections(props, { boxes, aside, focus, clear, show });
  const { sell, undo } = saleSends(
    props,
    { up, team, price, saleNo },
    // An undo leaves the boxes as they are, unless a fix was open: its sale may be gone.
    {
      sold: fixing === null ? clear : back,
      undone: () => {
        if (fixing !== null) back();
      },
    },
  );
  return {
    ...name,
    up,
    winner,
    setWinner,
    price,
    setPrice,
    fixing,
    nameBox,
    winnerBox,
    priceBox,
    team,
    take,
    sell,
    fix,
    undo,
    cancel,
  };
}

type Sale = ReturnType<typeof useSale>;

function TextField(props: {
  readonly label: string;
  readonly value: string;
  readonly box: RefObject<HTMLInputElement | null>;
  readonly onInput: (value: string) => void;
  readonly numeric?: boolean;
  readonly hint?: string;
}): JSX.Element {
  return (
    <label class="otp-field">
      {props.label}
      <input
        ref={props.box}
        type="text"
        value={props.value}
        placeholder={props.hint}
        inputMode={props.numeric === true ? "numeric" : "text"}
        enterKeyHint={props.numeric === true ? "done" : "next"}
        autocomplete="off"
        autocapitalize="off"
        spellcheck={false}
        onInput={(e) => props.onInput(e.currentTarget.value)}
      />
    </label>
  );
}

/** Step one: who is up. Enter takes the first match, which the line under it names. */
function NameBox({ sale }: { readonly sale: Sale }): JSX.Element {
  const typed = sale.query.trim() !== "";
  return (
    <form
      class="otp-enter"
      onSubmit={(event) => {
        event.preventDefault();
        sale.enterName();
      }}
    >
      <input
        ref={sale.nameBox}
        type="text"
        value={sale.query}
        placeholder="Who is up? Type a name"
        aria-label="Player up for bids"
        aria-describedby="otp-enter-takes"
        enterKeyHint="next"
        autocomplete="off"
        autocapitalize="off"
        spellcheck={false}
        onInput={(e) => sale.type(e.currentTarget.value)}
      />
      <button type="submit">Put him up</button>
      <p id="otp-enter-takes" class="otp-takes" role="status" aria-live="polite">
        {!typed ? (
          "Enter puts up the player you typed."
        ) : sale.looking ? (
          "Looking…"
        ) : sale.first === null ? (
          "Nobody left matches."
        ) : (
          <>
            Enter puts up <strong>{describe(sale.first)}</strong>
          </>
        )}
      </p>
    </form>
  );
}

/** The matches, for a finger, while a name is being typed. */
function Matches({ sale }: { readonly sale: Sale }): JSX.Element | null {
  if (sale.query.trim() === "" || sale.players.length === 0) return null;
  return (
    <ul class="otp-matches" aria-label="Players that match">
      {sale.players.slice(0, 5).map((player) => (
        <li key={player.playerId}>
          <button type="button" onClick={() => sale.take(player.playerId, describe(player))}>
            {describe(player)}
          </button>
        </li>
      ))}
    </ul>
  );
}

/** Step two: who won him and for how much. */
function SoldTo(props: {
  readonly sale: Sale;
  readonly said: Said | null;
  readonly busy: boolean;
}): JSX.Element | null {
  const { sale, said } = props;
  const { up, team, fixing } = sale;
  if (up === null) return null;
  const about = said !== null && bareId(said.playerId) === bareId(up.playerId) ? said.words : "";
  return (
    <form
      class="otp-sold"
      aria-label={fixing === null ? "Sold" : `Fix sale ${fixing}`}
      noValidate
      onSubmit={(event) => {
        event.preventDefault();
        // Enter in the team box with no price yet moves on to the price.
        if (sale.price.trim() === "" && team !== null) sale.priceBox.current?.focus();
        else sale.sell();
      }}
    >
      <p class="otp-sold-up">
        {fixing === null ? "Up: " : `Fixing sale ${fixing}: `}
        <strong>{up.label}</strong>
      </p>
      {about === "" || fixing !== null ? null : (
        <p class="otp-sold-said" role="status">
          {about}
        </p>
      )}
      <TextField
        label="Who won him?"
        hint="Name or number"
        value={sale.winner}
        box={sale.winnerBox}
        onInput={sale.setWinner}
      />
      <TextField
        label="Price in dollars"
        value={sale.price}
        box={sale.priceBox}
        onInput={sale.setPrice}
        numeric
      />
      <p class="otp-takes" aria-live="polite">
        {team === null ? "Type a team, or tap one below." : `Winner: ${team.name}`}
      </p>
      <div class="otp-sold-buttons">
        <button type="submit" disabled={props.busy}>
          {fixing === null ? "Sold" : "Save the fix"}
        </button>
        <button type="button" class="otp-secondary" onClick={sale.cancel}>
          Cancel
        </button>
      </div>
    </form>
  );
}

/** Every team's money left and the most it can bid; a tap names the winner. */
function Money(props: { readonly draft: PracticeState; readonly sale: Sale }): JSX.Element {
  const { draft, sale } = props;
  return (
    <ul class="otp-teams" aria-label="Money left">
      {draft.leaguemates.map((team) => (
        <li key={team.slot}>
          <button
            type="button"
            aria-pressed={sale.team?.slot === team.slot}
            disabled={sale.up === null || (team.spotsLeft === 0 && sale.fixing === null)}
            onClick={() => {
              sale.setWinner(String(team.slot));
              sale.priceBox.current?.focus();
            }}
          >
            <span class="otp-team-name">
              {team.slot}. {nameOf(draft, team)}
            </span>
            <span>
              {team.spotsLeft === 0
                ? "Roster full"
                : `$${team.budgetLeft ?? 0} left, can bid $${mostFor(team)}`}
            </span>
          </button>
        </li>
      ))}
    </ul>
  );
}

/** The sales, newest first, each with its fix. */
function Sales(props: { readonly draft: PracticeState; readonly sale: Sale }): JSX.Element | null {
  const { draft, sale } = props;
  const sales = [...(draft.sales ?? [])].reverse();
  if (sales.length === 0) return null;
  const teams = new Map(teamsOf(draft).map((team) => [team.slot, team.name]));
  return (
    <section class="otp-sales" aria-label="Sales so far">
      <h2>Sales so far</h2>
      <ul>
        {sales.map((made) => (
          <li key={made.number}>
            <span>
              {made.number}. <strong>{made.name}</strong> to {teams.get(made.slot)} for $
              {made.price}
            </span>
            {draft.complete ? null : (
              <button
                type="button"
                class="otp-secondary"
                aria-label={`Fix sale ${made.number}, ${made.name}`}
                onClick={() => sale.fix(made)}
              >
                Fix
              </button>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}

export function HandSales(props: Props): JSX.Element {
  const { draft, sender } = props;
  const sale = useSale(props);
  const last = draft.sales?.[draft.sales.length - 1];
  const problem = sender.problem ?? sale.problem;
  return (
    <section class="otp-board otp-hand" aria-label="Enter the sales">
      <header class="otp-head">
        <h1>Enter the sales</h1>
        <EndDraft api={props.api} draft={draft} onEnded={props.onNew} />
      </header>
      {draft.complete ? (
        <div class="otp-status otp-done" role="status">
          Every spot is sold. Your grade and season odds are on the panel's Report tab.
        </div>
      ) : null}
      {problem === null ? null : (
        <div class="otd-problem" role="alert">
          {problem}
        </div>
      )}
      {draft.notes.map((note) => (
        <p class="otp-note" key={note}>
          {note}
        </p>
      ))}
      {props.keyForm}
      {draft.complete ? null : (
        <>
          <NameBox sale={sale} />
          <Matches sale={sale} />
          <SoldTo sale={sale} said={props.said} busy={sender.busy} />
          <div class="otp-undo">
            <button
              type="button"
              class="otp-secondary"
              disabled={!draft.canUndo || sender.busy}
              onClick={sale.undo}
            >
              {last === undefined ? "Undo last sale" : `Undo ${last.name}`}
            </button>
            <button
              type="button"
              class="otp-secondary"
              onClick={() => sale.take(UNLISTED, "Someone not on the list")}
            >
              Someone not on this list
            </button>
          </div>
        </>
      )}
      <Money draft={draft} sale={sale} />
      <Sales draft={draft} sale={sale} />
    </section>
  );
}
