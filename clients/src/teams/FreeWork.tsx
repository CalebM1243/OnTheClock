/** "Free work" (#2716): every club's targets and carries that left since last season, the
 * most first by whichever is picked. A tap opens the club. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { MoverOut, OpenClubOut, OpenWorkOut } from "../core/api.gen";
import { Loading } from "../league/Loading";
import type { LeagueFetch } from "../league/load";
import { Problem } from "../site/Problem";
import { Locked } from "../site/SignInGate";
import { clubOf, teamHref } from "./clubs";
import { ClubLogo } from "./ClubLogo";
import { loadOpenWork, type LoadedOpenWork } from "./load";
import { percent } from "./words";

type By = "targetsFree" | "carriesFree";

const SORTS: readonly (readonly [By, string])[] = [
  ["targetsFree", "Targets"],
  ["carriesFree", "Carries"],
];

export function ordered(clubs: readonly OpenClubOut[], by: By): readonly OpenClubOut[] {
  return [...clubs].sort((a, b) => b[by] - a[by] || a.team.localeCompare(b.team));
}

const biggest = (label: string, mover: MoverOut | null): string | null =>
  mover === null ? null : `${label}: ${mover.name}`;

function Row(props: { readonly row: OpenClubOut }): JSX.Element {
  const { row } = props;
  const names = [biggest("Gone", row.gone), biggest("New", row.new)].filter(Boolean).join(" · ");
  return (
    <tr>
      <th scope="row">
        <a class="ont-club" href={teamHref(row.team)}>
          <ClubLogo code={row.team} />
          <span>
            {clubOf(row.team)?.name ?? row.team}
            {names !== "" && <small>{names}</small>}
          </span>
        </a>
      </th>
      <td>{percent(row.targetsFree)}</td>
      <td>{percent(row.carriesFree)}</td>
    </tr>
  );
}

function Table(props: { readonly found: OpenWorkOut }): JSX.Element {
  const [by, setBy] = useState<By>("targetsFree");
  const { found } = props;
  if (found.season === null) {
    return <p class="otl-note">Last season's numbers aren't ready yet.</p>;
  }
  return (
    <section class="ots-card ont-free" aria-labelledby="ont-free-title">
      <h2 id="ont-free-title">Free work</h2>
      <p>The share of each club's {found.season} targets and carries whose players have left.</p>
      <div class="ot-seg" role="group" aria-label="Sort by">
        {SORTS.map(([key, label]) => (
          <button type="button" key={key} aria-pressed={by === key} onClick={() => setBy(key)}>
            {label}
          </button>
        ))}
      </div>
      <table>
        <thead>
          <tr>
            <th scope="col">Club</th>
            <th scope="col">Targets</th>
            <th scope="col">Carries</th>
          </tr>
        </thead>
        <tbody>
          {ordered(found.clubs, by).map((row) => (
            <Row key={row.team} row={row} />
          ))}
        </tbody>
      </table>
      <p class="otl-note">Shares are of the whole club's season.</p>
    </section>
  );
}

export function FreeWork(props: {
  readonly fetch: LeagueFetch;
  readonly serverUrl: string;
  readonly token: string;
  readonly onLock: (wrongKey: boolean) => void;
}): JSX.Element {
  const { fetch, serverUrl, token } = props;
  const [attempt, setAttempt] = useState(0);
  const [loaded, setLoaded] = useState<LoadedOpenWork | null>(null);
  useEffect(() => {
    let live = true;
    setLoaded(null);
    void loadOpenWork(fetch, serverUrl, token).then((got) => {
      if (live) setLoaded(got);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, attempt]);
  if (loaded?.kind === "needs-key") {
    return <Locked wrongKey={loaded.wrongKey} onLock={props.onLock} />;
  }
  if (loaded === null) return <Loading shape="card">Adding up every club…</Loading>;
  if (loaded.kind === "problem") {
    return (
      <Problem
        page
        what="free work"
        message={loaded.message}
        onRetry={() => setAttempt((n) => n + 1)}
      />
    );
  }
  return <Table found={loaded.work} />;
}
