/**
 * How old the best are (#2881), at `/app/ages/`: the ages of the best players at each
 * position since 1999, the person's own players marked beside the age each will be, and how
 * often the best of an age were there again a season later. A record, not advice.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { AgeBar, AgedSeason, Ages, AgesPosition, YourPlayer } from "../core/api.gen";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import type { LeagueFetch } from "../league/load";
import { PlayerOpener, Tap } from "../player/Tap";
import { loadSetup } from "../site/league-setup";
import { PageHeader } from "../site/PageHeader";
import { Locked, SignInPage, useSignedOut } from "../site/SignInGate";
import { Skeleton } from "../site/Skeleton";
import { PlayerPic } from "../ui/PlayerPic";
import { SiteFooter } from "../ui/SiteNav";
import { loadAges, loadAgeSeasons, type Read, type Scoring } from "./load";
import { useYours, type Yours } from "./use-yours";

export interface AgesAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: LeagueFetch;
}

type Cut = 12 | 24;
type Position = AgesPosition["position"];
const MANY: Record<string, string> = {
  QB: "Quarterbacks",
  RB: "Running backs",
  WR: "Wide receivers",
  TE: "Tight ends",
};
/** Fewer seasons of an age than this: the count is shown and no percent. */
export const ENOUGH = 15;

export function AgesApp(props: AgesAppProps): JSX.Element {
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
    return <SignInPage page="ages" wrongKey={locked === true} onKey={useKey} />;
  }
  return (
    <div class="ots-frame">
      <PageHeader
        page={null}
        heading="How old the best are"
        help="ages"
        line="The ages of the best players at each position since 1999."
      />
      <div class="ots-page">
        <PlayerOpener platform="sleeper">
          <Charts {...props} token={token} onLock={setLocked} />
        </PlayerOpener>
      </div>
      <SiteFooter from="ages" />
    </div>
  );
}

function Charts(
  props: AgesAppProps & { readonly token: string; readonly onLock: (wrong: boolean) => void },
): JSX.Element {
  const { fetch, serverUrl, token, storage } = props;
  const [scoring, setScoring] = useState<Scoring>(() => loadSetup(storage).scoring);
  const [cut, setCut] = useState<Cut>(12);
  const [held, setHeld] = useState<{ scoring: Scoring; read: Read<Ages> } | null>(null);
  const [attempt, setAttempt] = useState(0);
  const yours = useYours(fetch, serverUrl, token, storage);
  useEffect(() => {
    let live = true;
    void loadAges(fetch, serverUrl, token, scoring).then((read) => {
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
        <section class="ots-card">
          <p role="alert">{read.message}</p>
          <button
            type="button"
            class="ot-btn"
            onClick={() => {
              setHeld(null);
              setAttempt(attempt + 1);
            }}
          >
            Try again
          </button>
        </section>
      )}
      {read?.kind === "ok" && held !== null && (
        <Result answer={read.answer} cut={cut} yours={yours} page={props} scoring={held.scoring} />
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
    <section class="ots-card otag-controls">
      <div class="ot-seg" role="group" aria-label="Which seasons to count">
        {([12, 24] as const).map((cut) => (
          <button
            key={cut}
            type="button"
            aria-pressed={props.cut === cut}
            onClick={() => props.onCut(cut)}
          >
            Best {cut}
          </button>
        ))}
      </div>
      <label class="otag-scoring">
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

/** The bars to draw: the ages with seasons, and any a player of the person's will be. */
export function rowsOf(bars: readonly AgeBar[], mine: readonly YourPlayer[]): readonly AgeBar[] {
  const ages = [...bars.map((b) => b.age), ...mine.map((p) => p.age)];
  if (ages.length === 0) return [];
  const low = Math.min(...ages);
  return Array.from({ length: Math.max(...ages) - low + 1 }, (_, i) => {
    const age = low + i;
    return bars.find((b) => b.age === age) ?? { age, top12: 0, top24: 0, again: 0, of: 0 };
  });
}

const faceOf = (player: YourPlayer) => ({
  playerId: player.playerId,
  name: player.name,
  position: player.position,
  team: player.team,
});

interface PageProps {
  readonly answer: Ages;
  readonly cut: Cut;
  readonly yours: Yours | null;
  readonly page: AgesAppProps & { readonly token: string };
  readonly scoring: Scoring;
}

function Result(props: PageProps): JSX.Element {
  const { answer, cut, yours } = props;
  // A phone shows one position at a time: four charts in a column are pages of scrolling.
  const [picked, setPicked] = useState<Position>("RB");
  return (
    <>
      <section class="ots-card">
        <h2>The best {cut} of each season, by age</h2>
        <p class="otag-note">
          Seasons {answer.first} to {answer.last}, by age on 1 September. Tap a bar for the players.
        </p>
        {yours !== null && (
          <p class="otag-note">
            {yours.from === "roster" ? "Your players" : "Players on your list"} stand at the age
            they'll be on 1 September {answer.season}.
          </p>
        )}
        {answer.withoutBirthDate > 0 && (
          <p class="otag-note">{answer.withoutBirthDate} with no birth date are left out.</p>
        )}
        <div class="ot-seg otag-pick" role="group" aria-label="Position">
          {answer.positions.map((one) => (
            <button
              key={one.position}
              type="button"
              aria-pressed={picked === one.position}
              onClick={() => setPicked(one.position)}
            >
              {one.position}
            </button>
          ))}
        </div>
        <div class="otag-four">
          {answer.positions.map((one) => (
            <Chart
              key={`${one.position}-${props.scoring}`}
              one={one}
              picked={picked === one.position}
              {...props}
            />
          ))}
        </div>
      </section>
      <Later answer={answer} picked={picked} />
      <p class="otag-note">
        Numbers from{" "}
        <a href="https://github.com/nflverse/nflverse-data" rel="noreferrer">
          nflverse
        </a>{" "}
        (CC BY 4.0).
      </p>
    </>
  );
}

function Chart(
  props: PageProps & { readonly one: AgesPosition; readonly picked: boolean },
): JSX.Element {
  const { one, cut, yours } = props;
  const [open, setOpen] = useState<number | null>(null);
  const mine = yours?.players.filter((p) => p.position === one.position) ?? [];
  const count = (bar: AgeBar): number => (cut === 12 ? bar.top12 : bar.top24);
  const most = Math.max(1, ...one.bars.map(count));
  const name = MANY[one.position] ?? one.position;
  return (
    <div class="otag-chart" data-picked={props.picked}>
      <h3>{name}</h3>
      <ul>
        {rowsOf(one.bars, mine).map((bar) => (
          <li key={bar.age} class="ot-taps">
            <button
              type="button"
              class="otag-bar"
              aria-expanded={open === bar.age}
              disabled={count(bar) === 0}
              onClick={() => setOpen(open === bar.age ? null : bar.age)}
            >
              <span class="otag-age">
                <span class="ot-sr">{name}, age </span>
                {bar.age}
              </span>
              <span class="otag-track">
                <span style={{ width: `${(count(bar) / most) * 100}%` }} />
              </span>
              <span class="otag-count">{count(bar)}</span>
            </button>
            <span class="otag-faces">
              {mine
                .filter((p) => p.age === bar.age)
                .map((p) => (
                  <Tap key={p.playerId} player={faceOf(p)} alone />
                ))}
            </span>
            {open === bar.age && count(bar) > 0 && (
              <Behind age={bar.age} position={one.position} {...props} />
            )}
          </li>
        ))}
      </ul>
      <Extremes heading="Oldest" rows={one.oldest} position={one.position} />
      <Extremes heading="Youngest" rows={one.youngest} position={one.position} />
    </div>
  );
}

/** The players and years behind one bar. */
function Behind(props: PageProps & { readonly age: number; readonly position: Position }) {
  const { age, position, cut, scoring } = props;
  const { fetch, serverUrl, token } = props.page;
  const [rows, setRows] = useState<readonly AgedSeason[] | string | null>(null);
  useEffect(() => {
    let live = true;
    void loadAgeSeasons(fetch, serverUrl, token, position, age, scoring).then((got) => {
      if (!live) return;
      if (got.kind === "ok") setRows(got.answer.rows);
      else setRows(got.kind === "problem" ? got.message : "Sign in again to see the players.");
    });
    return () => {
      live = false;
    };
  }, []);
  if (rows === null) return <p class="otag-note otag-behind">Reading…</p>;
  if (typeof rows === "string") return <p class="otag-behind">{rows}</p>;
  return (
    <div class="otag-behind" role="region" aria-label={`${MANY[position]} at ${age}`} tabIndex={0}>
      <Names rows={rows.filter((r) => r.rank <= cut)} position={position} />
    </div>
  );
}

function Names(props: { readonly rows: readonly AgedSeason[]; readonly position: string }) {
  const { rows, position } = props;
  return (
    <ul class="otag-names">
      {rows.map((row) => (
        <li key={`${row.playerId}-${row.year}`}>
          <PlayerPic player={{ ...row, position }} source="sleeper" />
          <span class="otag-who">
            <a href={`/app/seasons/?player=${row.playerId}&position=${position}`}>{row.name}</a>
            <span class="otag-note">
              {row.year} · {position}
              {row.rank} · age {row.age}
            </span>
          </span>
        </li>
      ))}
    </ul>
  );
}

function Extremes(props: {
  readonly heading: string;
  readonly rows: readonly AgedSeason[];
  readonly position: string;
}): JSX.Element {
  return (
    <>
      <h4>{props.heading}</h4>
      <Names rows={props.rows} position={props.position} />
    </>
  );
}

function Later(props: { readonly answer: Ages; readonly picked: Position }): JSX.Element {
  const { answer } = props;
  return (
    <section class="ots-card">
      <h2>What a season later looked like</h2>
      <div class="otag-four">
        {answer.positions.map((one) => (
          <div class="otag-chart" key={one.position} data-picked={props.picked === one.position}>
            <h3>{MANY[one.position] ?? one.position}</h3>
            <ul>
              {one.bars
                .filter((bar) => bar.of > 0)
                .map((bar) => {
                  const share = bar.again / bar.of;
                  const enough = bar.of >= ENOUGH;
                  return (
                    <li key={bar.age} class="otag-bar">
                      <span class="otag-age">
                        <span class="ot-sr">Age </span>
                        {bar.age}
                      </span>
                      <span class="otag-track">
                        {enough && <span style={{ width: `${share * 100}%` }} />}
                      </span>
                      <span class="otag-count">
                        {enough ? `${Math.round(share * 100)}%` : `${bar.again} of ${bar.of}`}
                      </span>
                    </li>
                  );
                })}
            </ul>
          </div>
        ))}
      </div>
      <p class="otag-note">
        Of the best 24 at each age from {answer.first} to {answer.last - 1}, the share who were
        among the best 24 again the next season.
      </p>
    </section>
  );
}
