/** The preseason's games as lists: the person's own players, then by club or position. */
import type { ComponentChildren, JSX } from "preact";
import { useState } from "preact/hooks";

import type { PreseasonOut } from "../core/api.gen";
import { Tap } from "../player/Tap";
import { ClubLink } from "../site/ClubLink";
import { ClubLogo } from "../teams/ClubLogo";
import { clubOf } from "../teams/clubs";
import { PlayerMeta } from "../ui/PlayerMeta";
import { PlayerPic } from "../ui/PlayerPic";
import {
  carriesWords,
  MANY,
  POSITIONS,
  rows,
  satOut,
  snapsWords,
  startedWords,
  starters,
  tabs,
  targetsWords,
  type Chosen,
  type Row,
} from "./words";

/** How many of a position are drawn before "Show all". */
const FIRST = 24;

type Named = Pick<Row, "playerId" | "name" | "position" | "team">;

/** A player's face and name; `did` is the line under them. Under a club's own heading the
 * club isn't said again on each row. */
function Who(props: {
  readonly row: Named;
  readonly inClub?: boolean;
  readonly did?: ComponentChildren;
}): JSX.Element {
  const { playerId, name, position, team } = props.row;
  const man = { playerId, name, position, team };
  return (
    <li class="otpre-man ot-taps">
      <Tap
        player={{ ...man, bySleeperId: true }}
        pic={<PlayerPic player={man} source="sleeper" />}
      />
      <span class="otpre-name">
        <b>{name}</b>
        <PlayerMeta
          player={{ position }}
          meets={props.inClub === true ? "" : <ClubLink code={team}>{team}</ClubLink>}
        />
        {props.did}
      </span>
    </li>
  );
}

function Man(props: { readonly row: Row; readonly inClub: boolean }): JSX.Element {
  const { row } = props;
  const started = startedWords(row);
  const did = (
    <span class="otpre-did">
      {started !== "" && <b class="otpre-started">{started}</b>}
      <span>{snapsWords(row)}</span>
      {row.targets > 0 && <span>{targetsWords(row.targets)}</span>}
      {row.carries > 0 && <span>{carriesWords(row.carries)}</span>}
    </span>
  );
  return <Who row={row} inClub={props.inClub} did={did} />;
}

function Men(props: { readonly men: readonly Row[]; readonly inClub?: boolean }): JSX.Element {
  return (
    <ul class="otpre-men">
      {props.men.map((row) => (
        <Man key={row.playerId} row={row} inClub={props.inClub === true} />
      ))}
    </ul>
  );
}

/** A club, closed until asked: thirty-two full lists are too much for a phone. */
function Club(props: { readonly code: string; readonly men: readonly Row[] }): JSX.Element {
  const [open, setOpen] = useState(false);
  const top = starters(props.men);
  const men = POSITIONS.flatMap((at) => props.men.filter((row) => row.position === at));
  return (
    <details class="ots-card otpre-fold otpre-club" onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>
        <ClubLogo code={props.code} />
        <span class="otpre-head">
          <span class="otpre-title">{clubOf(props.code)?.name ?? props.code}</span>
          {top !== "" && <span class="otpre-top">Started: {top}</span>}
        </span>
      </summary>
      {open && <Men men={men} inClub />}
    </details>
  );
}

function ByClub({ all }: { readonly all: readonly Row[] }): JSX.Element {
  const codes = [...new Set(all.map((row) => row.team))].sort();
  return (
    <>
      {codes.map((code) => (
        <Club key={code} code={code} men={all.filter((row) => row.team === code)} />
      ))}
    </>
  );
}

function Position(props: { readonly at: string; readonly men: readonly Row[] }) {
  const [all, setAll] = useState(false);
  if (props.men.length === 0) return null;
  const shown = all ? props.men : props.men.slice(0, FIRST);
  return (
    <section class="ots-card" aria-label={MANY[props.at]}>
      <h2>{MANY[props.at]}</h2>
      <Men men={shown} />
      {shown.length < props.men.length && (
        <button type="button" class="ot-btn" onClick={() => setAll(true)}>
          Show all {props.men.length} at {props.at}
        </button>
      )}
    </section>
  );
}

function SatOut(props: { readonly games: PreseasonOut; readonly pick: Chosen }) {
  const men = satOut(props.games.satOut, props.pick);
  if (men.length === 0) return null;
  return (
    <details class="ots-card otpre-fold otpre-sat">
      <summary>
        <span class="otpre-head">
          <span class="otpre-title">Sat out</span>
          <span class="otpre-top">Clubs often rest their starters.</span>
        </span>
      </summary>
      <ul class="otpre-men">
        {men.map((one) => (
          <Who
            key={one.playerId}
            row={one}
            did={
              props.pick === "all" &&
              one.games > 1 && <span class="otpre-did">{one.games} games</span>
            }
          />
        ))}
      </ul>
    </details>
  );
}

function Choices(props: {
  readonly label: string;
  readonly options: readonly (readonly [string, string])[];
  readonly chosen: string;
  readonly onChoose: (value: string) => void;
}): JSX.Element {
  return (
    <div class="ot-seg" role="group" aria-label={props.label}>
      {props.options.map(([value, label]) => (
        <button
          key={value}
          type="button"
          aria-pressed={props.chosen === value}
          onClick={() => props.onChoose(value)}
        >
          {label}
        </button>
      ))}
    </div>
  );
}

const WAYS = [
  ["club", "By club"],
  ["position", "By position"],
] as const;

export function Games(props: {
  readonly games: PreseasonOut;
  readonly listed: readonly string[];
}): JSX.Element {
  const { games, listed } = props;
  const weeks = tabs(games.lines);
  const [picked, setPicked] = useState<Chosen | null>(null);
  const [way, setWay] = useState("position");
  const [first, setFirst] = useState(true);
  const pick = picked ?? weeks[weeks.length - 1]?.week ?? "all";
  const all = rows(games.lines, pick);
  const yours = listed.flatMap((id) => all.filter((row) => row.playerId === id));
  const options = [
    ...weeks.map((tab) => [String(tab.week), tab.label] as const),
    ["all", "All games"] as const,
  ];
  return (
    <div class="otpre">
      <div class="otpre-choose">
        <Choices
          label="Game week"
          options={options}
          chosen={String(pick)}
          onChoose={(value) => setPicked(value === "all" ? "all" : Number(value))}
        />
        <Choices label="Group" options={WAYS} chosen={way} onChoose={setWay} />
        {listed.length > 0 && (
          <label class="otpre-first">
            <input
              type="checkbox"
              checked={first}
              onChange={(e) => setFirst(e.currentTarget.checked)}
            />
            My list first
          </label>
        )}
      </div>
      {first && yours.length > 0 && (
        <section class="ots-card" aria-label="Your list">
          <h2>Your list</h2>
          <Men men={yours} />
        </section>
      )}
      {way === "club" ? (
        <ByClub key={pick} all={all} />
      ) : (
        POSITIONS.map((at) => (
          <Position key={`${pick} ${at}`} at={at} men={all.filter((row) => row.position === at)} />
        ))
      )}
      <SatOut games={games} pick={pick} />
    </div>
  );
}
