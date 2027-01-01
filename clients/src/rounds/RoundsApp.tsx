/**
 * What each round gives (#2878), at `/app/rounds/`: of the players usually drafted in a
 * round since 2015, how many finished among the best at their position. A record, not
 * advice.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { DraftRounds, RoundCell, RoundPick } from "../core/api.gen";
import { spotPicks } from "../core/pick-order";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import type { LeagueFetch } from "../league/load";
import { AuctionLine } from "../site/AuctionLine";
import { hasSavedLeague, loadSetup } from "../site/league-setup";
import { PageHeader } from "../site/PageHeader";
import { Problem } from "../site/Problem";
import { Locked, SignInPage, useSignedOut } from "../site/SignInGate";
import { Skeleton } from "../site/Skeleton";
import { PlayerPic } from "../ui/PlayerPic";
import { SiteFooter } from "../ui/SiteNav";
import {
  cellOf,
  ENOUGH,
  hits,
  loadRounds,
  MANY,
  POSITIONS,
  share,
  standsOut,
  type Cut,
  type Position,
  type Read,
  type Scoring,
} from "./load";

export interface RoundsAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: LeagueFetch;
}

/** The person's draft, where one is saved: its size, its scoring and their own picks. */
interface Mine {
  readonly teams: number;
  readonly scoring: Scoring;
  /** Their pick numbers; empty when their spot isn't known or the draft is an auction. */
  readonly picks: readonly number[];
}

const NO_LEAGUE: Mine = { teams: 12, scoring: "half", picks: [] };
/** No draft goes deeper than the rounds held. */
const DEEPEST_ROUND = 30;

export function mineOf(storage: TextStore): Mine {
  if (!hasSavedLeague(storage)) return NO_LEAGUE;
  const setup = loadSetup(storage);
  const picks = setup.auction
    ? []
    : spotPicks(setup.teams, DEEPEST_ROUND, setup.slot, setup.linear === true).map((p) => p.pickNo);
  return { teams: setup.teams, scoring: setup.scoring, picks };
}

export function RoundsApp(props: RoundsAppProps): JSX.Element {
  const { storage } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [locked, setLocked] = useState<boolean | null>(null);
  const signedOut = useSignedOut(token, locked !== null);
  const useKey = (key: string): void => {
    saveRemembered(storage, { ...loadRemembered(storage), token: key });
    setToken(key);
    setLocked(null);
  };
  if (signedOut) {
    return <SignInPage page="rounds" wrongKey={locked === true} onKey={useKey} />;
  }
  return (
    <div class="ots-frame">
      <PageHeader
        page={null}
        heading="What each round gives"
        help="rounds"
        line="How often a pick paid off, round by round."
      />
      <div class="ots-page">
        <AuctionLine storage={storage} />
        <Rounds {...props} token={token} onLock={setLocked} />
      </div>
      <SiteFooter from="rounds" />
    </div>
  );
}

function Rounds(
  props: RoundsAppProps & { readonly token: string; readonly onLock: (wrong: boolean) => void },
): JSX.Element {
  const { fetch, serverUrl, token } = props;
  const [mine] = useState(() => mineOf(props.storage));
  const [scoring, setScoring] = useState<Scoring>(mine.scoring);
  const [cut, setCut] = useState<Cut>(24);
  const [held, setHeld] = useState<{ scoring: Scoring; read: Read } | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    void loadRounds(fetch, serverUrl, token, scoring).then((read) => {
      if (live) setHeld({ scoring, read });
    });
    return () => {
      live = false;
    };
  }, [scoring, token, attempt]);
  const read = held?.read ?? null;
  if (read?.kind === "needs-key") {
    return <Locked wrongKey={read.wrongKey} onLock={props.onLock} />;
  }
  return (
    <>
      <Controls cut={cut} scoring={scoring} onCut={setCut} onScoring={setScoring} />
      {read === null && <Skeleton shape="rows" />}
      {read?.kind === "problem" && (
        <Problem
          page
          what="what each round gives"
          message={read.message}
          onRetry={() => {
            setHeld(null);
            setAttempt(attempt + 1);
          }}
        />
      )}
      {read?.kind === "ok" && (
        <Table answer={read.answer} cut={cut} mine={mine} busy={held?.scoring !== scoring} />
      )}
    </>
  );
}

function Controls(props: {
  readonly cut: Cut;
  readonly scoring: Scoring;
  readonly onCut: (cut: Cut) => void;
  readonly onScoring: (scoring: Scoring) => void;
}): JSX.Element {
  return (
    <section class="ots-card otro-controls">
      <div class="ot-seg" role="group" aria-label="Counts as paid off">
        {([12, 24] as const).map((cut) => (
          <button
            key={cut}
            type="button"
            aria-pressed={props.cut === cut}
            onClick={() => props.onCut(cut)}
          >
            Among the best {cut}
          </button>
        ))}
      </div>
      <label class="otro-scoring">
        <span>Scoring</span>
        <select
          value={props.scoring}
          onChange={(e) => props.onScoring(e.currentTarget.value as Scoring)}
        >
          <option value="ppr">PPR</option>
          <option value="half">Half PPR</option>
          <option value="std">Standard</option>
        </select>
      </label>
    </section>
  );
}

interface Open {
  readonly round: number;
  readonly position: Position;
}

/** A round's name: theirs for 12 teams, and by pick numbers in a draft of another size. */
function roundName(round: number, teams: number, per: number): string {
  return teams === per ? `Round ${round}` : `Picks ${(round - 1) * per + 1}–${round * per}`;
}

/** "your pick 3.05", or by number in a draft of another size. */
function yourPicks(round: number, mine: Mine, per: number): string {
  const here = mine.picks.filter((n) => n > (round - 1) * per && n <= round * per);
  if (here.length === 0) return "";
  const said = here.map((n) =>
    mine.teams === per ? `${round}.${String(n - (round - 1) * per).padStart(2, "0")}` : String(n),
  );
  return here.length === 1 ? `your pick ${said.join("")}` : `yours: ${said.join(", ")}`;
}

function Table(props: {
  readonly answer: DraftRounds;
  readonly cut: Cut;
  readonly mine: Mine;
  readonly busy: boolean;
}): JSX.Element {
  const { answer, cut, mine } = props;
  const [open, setOpen] = useState<Open | null>(null);
  const sentence = standsOut(answer, cut, mine.teams);
  const first = answer.years[0];
  const last = answer.years[answer.years.length - 1];
  return (
    <section class="ots-card" aria-busy={props.busy}>
      {sentence !== "" && <p class="otro-said">{sentence}</p>}
      <p class="otro-note">
        The share of players drafted in each round, {first} to {last}, who finished among the best{" "}
        {cut} at their position. Tap a number for the names.
      </p>
      <div class="otro-fit">
        <table class="otro-table">
          <thead>
            <tr>
              <th scope="col">
                <span class="ot-sr">Round</span>
              </th>
              {POSITIONS.map((p) => (
                <th key={p} scope="col">
                  {p}
                </th>
              ))}
            </tr>
          </thead>
          {answer.rounds.map(({ round }) => (
            <RoundRows
              key={round}
              answer={answer}
              round={round}
              cut={cut}
              mine={mine}
              open={open?.round === round ? open.position : null}
              onOpen={(position) => setOpen(position === null ? null : { round, position })}
            />
          ))}
        </table>
      </div>
      <p class="otro-note">
        Usual draft spots from{" "}
        <a href="https://fantasyfootballcalculator.com" rel="noreferrer">
          Fantasy Football Calculator
        </a>
        , in 12-team drafts. Finishes from{" "}
        <a href="https://github.com/nflverse/nflverse-data" rel="noreferrer">
          nflverse
        </a>{" "}
        (CC BY 4.0).
      </p>
    </section>
  );
}

function RoundRows(props: {
  readonly answer: DraftRounds;
  readonly round: number;
  readonly cut: Cut;
  readonly mine: Mine;
  readonly open: Position | null;
  readonly onOpen: (position: Position | null) => void;
}): JSX.Element {
  const { answer, round, cut, mine, open } = props;
  const picks = yourPicks(round, mine, answer.teams);
  const chosen = open === null ? undefined : cellOf(answer, round, open);
  return (
    <tbody>
      <tr data-mine={picks !== "" ? "true" : undefined}>
        <th scope="row">
          {roundName(round, mine.teams, answer.teams)}
          {picks !== "" && <span class="otro-mine">{picks}</span>}
        </th>
        {POSITIONS.map((position) => (
          <td key={position}>
            <Share
              cell={cellOf(answer, round, position)}
              cut={cut}
              label={`${MANY[position]}, ${roundName(round, mine.teams, answer.teams)}`}
              open={open === position}
              onClick={() => props.onOpen(open === position ? null : position)}
            />
          </td>
        ))}
      </tr>
      {open !== null && chosen !== undefined && (
        <tr>
          <td colSpan={POSITIONS.length + 1}>
            <Names
              cell={chosen}
              position={open}
              cut={cut}
              where={
                mine.teams === answer.teams
                  ? `in round ${round}`
                  : `with picks ${(round - 1) * answer.teams + 1}–${round * answer.teams}`
              }
            />
          </td>
        </tr>
      )}
    </tbody>
  );
}

function Share(props: {
  readonly cell: RoundCell | undefined;
  readonly cut: Cut;
  readonly label: string;
  readonly open: boolean;
  readonly onClick: () => void;
}): JSX.Element {
  const { cell, cut } = props;
  if (cell === undefined || cell.drafted === 0) {
    return <span class="otro-none">–</span>;
  }
  const part = share(cell, cut);
  const said =
    part === null ? `${hits(cell, cut)} of ${cell.drafted}` : `${Math.round(part * 100)}%`;
  return (
    <button
      type="button"
      class="otro-cell"
      data-few={cell.drafted < ENOUGH ? "true" : undefined}
      aria-expanded={props.open}
      style={{ "--share": String(part ?? 0) }}
      onClick={props.onClick}
    >
      <span class="ot-sr">{props.label}: </span>
      {said}
    </button>
  );
}

const SINGLE: Record<Position, string> = {
  RB: "backs",
  WR: "receivers",
  QB: "quarterbacks",
  TE: "tight ends",
};

function Names(props: {
  readonly cell: RoundCell;
  readonly position: Position;
  readonly cut: Cut;
  /** "in round 3", as the rows of the table are named. */
  readonly where: string;
}): JSX.Element {
  const { cell, position, cut, where } = props;
  return (
    <div class="otro-names">
      <p>
        <strong>
          {hits(cell, cut)} of {cell.drafted}
        </strong>{" "}
        {SINGLE[position]} drafted {where} finished among the best {cut}.
      </p>
      <div class="otro-two">
        <List heading="Best picks" picks={cell.best} position={position} />
        <List heading="Worst picks" picks={cell.worst} position={position} />
      </div>
    </div>
  );
}

function List(props: {
  readonly heading: string;
  readonly picks: readonly RoundPick[];
  readonly position: Position;
}): JSX.Element | null {
  const { heading, picks, position } = props;
  if (picks.length === 0) return null;
  return (
    <div>
      <h3>{heading}</h3>
      <ul>
        {picks.map((pick) => (
          <li key={`${pick.name}-${pick.year}`}>
            <PlayerPic
              player={{
                playerId: pick.playerId ?? pick.name,
                name: pick.name,
                position,
                team: pick.team,
              }}
              source="sleeper"
            />
            <span class="otro-who">
              {pick.playerId === null ? (
                <strong>{pick.name}</strong>
              ) : (
                <a href={`/app/seasons/?player=${pick.playerId}&position=${position}`}>
                  {pick.name}
                </a>
              )}
              <span class="otro-note">
                {pick.year} ·{" "}
                {pick.place === null ? "not in the best 60" : `${position}${pick.place}`}
              </span>
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}
