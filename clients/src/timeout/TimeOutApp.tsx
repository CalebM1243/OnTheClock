/**
 * How long is he out (issue #2230): how many weeks others with the same injury missed.
 * About others, never about one player: no date is given for anyone.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { Group, HurtPlayer, TimeOut } from "../core/api.gen";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import { useHold } from "../ui/hold";
import { Loading } from "../league/Loading";
import type { LeagueFetch } from "../league/load";
import { loadWhose, type Whose } from "../rankings/whose";
import { KeyForm } from "../site/KeyForm";
import { PageHeader } from "../site/PageHeader";
import { Problem } from "../site/Problem";
import { SignInPage, useSignedOut } from "../site/SignInGate";
import { wasSignedIn } from "../site/signed-in-note";
import { SiteFooter } from "../ui/SiteNav";
import { loadTimeOut, type Choice, type Loaded, type Position } from "./load";
import { again, headline } from "./words";

export interface TimeOutAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: LeagueFetch;
  /** The page's own query: `?part=` and `?position=` from a player's view. */
  readonly search?: string;
}

const POSITIONS: readonly (readonly [Position, string, string])[] = [
  ["ALL", "All", "players"],
  ["QB", "QB", "quarterbacks"],
  ["RB", "RB", "running backs"],
  ["WR", "WR", "wide receivers"],
  ["TE", "TE", "tight ends"],
];

/** The injury and position the address names; a hamstring at any position otherwise. */
function askedChoice(search: string | undefined): Choice {
  const query = new URLSearchParams(search);
  const part = query.get("part") ?? "";
  const position = POSITIONS.find(([id]) => id === query.get("position"))?.[0] ?? "ALL";
  return { part: /^[a-z]+$/.test(part) ? part : "hamstring", position };
}

export function TimeOutApp(props: TimeOutAppProps): JSX.Element {
  const { serverUrl, storage, fetch } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [choice, setChoice] = useState<Choice>(() => askedChoice(props.search));
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [attempt, setAttempt] = useState(0);
  const whose = useWhose(props, token);

  useEffect(() => {
    let live = true;
    void loadTimeOut(fetch, serverUrl, token, choice).then((got) => {
      if (live) setLoaded(got);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, choice, attempt]);

  const useKey = (key: string): void => {
    saveRemembered(storage, { ...loadRemembered(storage), token: key });
    setLoaded(null);
    setToken(key);
    setAttempt((n) => n + 1);
  };
  // My hurt players stand above the choices: drawn without them, these would then jump.
  const hold = useHold(loaded?.kind === "ok", whose !== undefined);
  const shown = hold ? null : loaded;
  const signedOut = useSignedOut(token, loaded?.kind === "needs-key");
  if (signedOut) {
    const wrong = loaded?.kind === "needs-key" && loaded.wrongKey;
    return <SignInPage page="timeout" wrongKey={wrong} onKey={useKey} />;
  }
  const pick = (change: Partial<Choice>): void => setChoice((was) => ({ ...was, ...change }));
  return (
    <div class="ots-frame">
      <PageHeader
        page={null}
        heading="How long out"
        help="timeout"
        line="What happened to others with the same injury."
      />
      <div class="ots-page">
        {shown === null && <Loading shape="rows">Counting the weeks…</Loading>}
        {loaded?.kind === "needs-key" && <KeyForm wrongKey={loaded.wrongKey} onKey={useKey} />}
        {loaded?.kind === "problem" && (
          <Problem
            page
            what="injury counts"
            message={loaded.message}
            onRetry={() => setAttempt((n) => n + 1)}
          />
        )}
        {shown?.kind === "ok" && (
          <Found timeOut={shown.timeOut} choice={choice} whose={whose ?? null} onPick={pick} />
        )}
      </div>
      <SiteFooter />
    </div>
  );
}

/** `undefined` while the rosters are being read. */
function useWhose(props: TimeOutAppProps, token: string): Whose | null | undefined {
  const { serverUrl, storage, fetch } = props;
  const [whose, setWhose] = useState<Whose | null | undefined>(undefined);
  useEffect(() => {
    if (token === "" && !wasSignedIn(storage)) {
      setWhose(null);
      return;
    }
    let live = true;
    void loadWhose(storage, fetch, serverUrl, token).then((found) => {
      if (live) setWhose(() => found);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, storage, token]);
  return whose;
}

interface PickerProps {
  readonly timeOut: TimeOut;
  readonly choice: Choice;
  readonly whose: Whose | null;
  readonly onPick: (change: Partial<Choice>) => void;
}

const labelOf = (timeOut: TimeOut, part: string): string =>
  timeOut.parts.find((p) => p.part === part)?.label ?? part;

/** A hurt player's injury and position, as the choices. */
function fill(player: HurtPlayer, timeOut: TimeOut, onPick: PickerProps["onPick"]): void {
  if (!timeOut.parts.some((p) => p.part === player.part)) return;
  onPick({ part: player.part, position: player.position as Position });
}

function Yours(props: PickerProps): JSX.Element | null {
  const { timeOut, whose, onPick } = props;
  const mine = timeOut.hurt.filter((p) => whose?.(p) === "yours");
  if (mine.length === 0) return null;
  return (
    <section class="ots-card" aria-label="Your hurt players">
      <h2>Your hurt players</h2>
      <ul class="otto-yours">
        {mine.map((player) => (
          <li key={player.playerId}>
            <button type="button" class="ot-btn" onClick={() => fill(player, timeOut, onPick)}>
              {player.name}: {labelOf(timeOut, player.part)}
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}

function Pickers(props: PickerProps): JSX.Element {
  const { timeOut, choice, onPick } = props;
  const filled = (id: string): void => {
    const player = timeOut.hurt.find((p) => p.playerId === id);
    if (player !== undefined) fill(player, timeOut, onPick);
  };
  return (
    <section class="ots-card otto-pickers">
      <label>
        Injury
        <select value={choice.part} onChange={(e) => onPick({ part: e.currentTarget.value })}>
          {timeOut.parts.map((p) => (
            <option key={p.part} value={p.part}>
              {p.label}
            </option>
          ))}
        </select>
      </label>
      {timeOut.hurt.length > 0 && (
        <label>
          Or a hurt player
          <select value="" onChange={(e) => filled(e.currentTarget.value)}>
            <option value="">Choose a player</option>
            {timeOut.hurt.map((p) => (
              <option key={p.playerId} value={p.playerId}>
                {p.name} ({p.position}, {labelOf(timeOut, p.part)})
              </option>
            ))}
          </select>
        </label>
      )}
      <div class="ot-chips otto-positions" role="group" aria-label="Position">
        {POSITIONS.map(([value, text]) => (
          <button
            key={value}
            type="button"
            aria-pressed={choice.position === value}
            onClick={() => onPick({ position: value })}
          >
            {text}
          </button>
        ))}
      </div>
    </section>
  );
}

/** Week by week: how many were back, as a table with a bar in each row. */
function Curve(props: { readonly back: readonly number[]; readonly caption: string }): JSX.Element {
  return (
    <table class="otto-curve">
      <caption class="ot-sr">{props.caption}</caption>
      <thead>
        <tr>
          <th scope="col">Weeks</th>
          <th scope="col">Back by then</th>
        </tr>
      </thead>
      <tbody>
        {props.back.map((share, at) => {
          const percent = Math.round(share * 100);
          return (
            <tr key={at}>
              <th scope="row">{at + 1}</th>
              <td>
                <span class="otto-cell">
                  <span class="otto-bar" aria-hidden="true">
                    <span style={{ width: `${percent}%` }} />
                  </span>
                  <span class="otto-share">{percent}%</span>
                </span>
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

function Told(props: {
  readonly title: string;
  readonly group: Group;
  readonly who: string;
}): JSX.Element {
  const { title, group } = props;
  const repeat = again(group);
  return (
    <section class="ots-card" aria-label={title}>
      <h2>{title}</h2>
      <p class="ots-headline">{headline(group, props.who)}</p>
      {repeat !== null && <p class="ots-head-sub">{repeat}</p>}
      {group.back && <Curve back={group.back} caption={`${title}: share back by week`} />}
    </section>
  );
}

function Found(props: PickerProps): JSX.Element {
  const { timeOut, choice } = props;
  const who = POSITIONS.find(([value]) => value === timeOut.position)?.[2] ?? "players";
  const part = labelOf(timeOut, timeOut.part);
  return (
    <>
      <Yours {...props} />
      <Pickers {...props} />
      <div class="otto-found" aria-live="polite">
        {timeOut.part === choice.part && (
          <>
            <Told title={`${part}: everyone`} group={timeOut.everyone} who={who} />
            <Told title="Not put on reserve" group={timeOut.offReserve} who={who} />
            <Told title="Put on reserve" group={timeOut.onReserve} who={who} />
          </>
        )}
      </div>
      <p class="otto-note">
        This is not medical advice. It is about others with the same injury, not about any one
        player. Counted from the NFL's injury reports and snap counts, {timeOut.first} to{" "}
        {timeOut.last} (reserve from 2020). A player still out when the season ended counts as not
        back.
      </p>
    </>
  );
}
