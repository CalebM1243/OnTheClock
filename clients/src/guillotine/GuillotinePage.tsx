/**
 * The guillotine survival calculator (#1379), a public page: four numbers, the chance of
 * not scoring lowest this week, and a table of the same chance for other league sizes. All of it is worked
 * out here (`survive.ts`); nothing typed is sent anywhere. It is drawn into its HTML at
 * build time (`draw.tsx`), so it reads without scripts.
 */
import type { JSX } from "preact";
import { useMemo, useState } from "preact/hooks";

import { googleStartHref, useAccountProbe } from "../site/account-probe";
import { PageHeader } from "../site/PageHeader";
import { BrowserFirst } from "../ui/BrowserFirst";
import { SiteFooter } from "../ui/SiteNav";
import { outChance, percent, survival, type Answer, type Week } from "./survive";

/** The week the page opens on. */
export const EXAMPLE = { teams: "12", mine: "104.5", average: "110", lowest: "98" };
type Typed = typeof EXAMPLE;

const FIELDS: readonly { readonly key: keyof Typed; readonly label: string }[] = [
  { key: "teams", label: "Teams left" },
  { key: "mine", label: "Your projection" },
  { key: "average", label: "League average" },
  { key: "lowest", label: "Lowest other team" },
];

/** A typed number (a comma works as the point), or NaN for anything else. */
const read = (text: string): number =>
  text.trim() === "" ? Number.NaN : Number(text.trim().replace(",", "."));

export const weekOf = (typed: Typed): Week => ({
  teams: read(typed.teams),
  mine: read(typed.mine),
  average: read(typed.average),
  lowest: read(typed.lowest),
});

export function GuillotinePage(): JSX.Element {
  const [typed, setTyped] = useState<Typed>(EXAMPLE);
  const week = weekOf(typed);
  const answer = useMemo(() => survival(week), [week.teams, week.mine, week.average, week.lowest]);
  return (
    <div class="ots-frame">
      <PageHeader page={null} heading="Guillotine survival calculator" help="guillotine" />
      <div class="ots-page">
        <form class="otgl-fields" onSubmit={(e) => e.preventDefault()}>
          {FIELDS.map(({ key, label }) => (
            <label key={key}>
              <span>{label}</span>
              <input
                name={key}
                type="text"
                inputMode={key === "teams" ? "numeric" : "decimal"}
                autoComplete="off"
                value={typed[key]}
                onInput={(e) => {
                  const value = e.currentTarget.value;
                  setTyped((now) => ({ ...now, [key]: value }));
                }}
              />
            </label>
          ))}
        </form>
        <Result answer={answer} final={week.teams === 2} />
        <OwnOdds />
        <EveryoneTable week={answer.ok ? week : null} />
        <Checked />
        <HowItWorks />
      </div>
      <SiteFooter from="guillotine" />
    </div>
  );
}

/** The answer in the warm lead card, or the sentence saying why there is none. */
function Result(props: { readonly answer: Answer; readonly final: boolean }): JSX.Element {
  const { answer } = props;
  const word = props.final ? "win" : "survive";
  return (
    <section class="ots-card otl-leadcard otgl-answer" aria-live="polite" aria-atomic="true">
      {answer.ok ? (
        <>
          <p class="otgl-big">
            <strong class="ots-big">{percent(1 - answer.out)}</strong> to {word}
          </p>
          <span class="otgl-bar" aria-hidden="true">
            <i style={{ width: `${(1 - answer.out) * 100}%` }} />
          </span>
          <p class="otgl-note">
            An average team: {percent(1 - answer.usual)}.
            {props.final ? " With two left, only your number and theirs count." : ""}
          </p>
        </>
      ) : (
        <p class="otgl-why">{answer.why}</p>
      )}
    </section>
  );
}

/** As on the other public pages (`site/NextStep.tsx`): amber only when there is something
 * to do now, here seeing your own league's odds where you are signed in or anyone may.
 * Otherwise a quiet link to the front page, which says where it goes (#1457). Both are as
 * high, so nothing moves. */
function OwnOdds(): JSX.Element {
  const account = useAccountProbe();
  let href: string | null = null;
  if (account?.signedIn === true) href = "../league/";
  else if (account?.google === true && account.signup === "open") {
    href = googleStartHref("/app/league/");
  }
  const row = (
    <p class="ot-next">
      {href === null ? (
        <a class="ot-next-how" href="../">
          See what Handcuff does
        </a>
      ) : (
        <a class="ot-btn" data-kind="primary" data-wrap="true" href={href}>
          See your own league's odds
        </a>
      )}
    </p>
  );
  // Signed out, the button goes to Google, which refuses inside other apps (#1704).
  if (href === null || account?.signedIn === true) return row;
  return <BrowserFirst href={href}>{row}</BrowserFirst>;
}

export const TABLE_TEAMS = [18, 12, 8, 4, 2] as const;
export const TABLE_ABOVE = [-20, -10, 0, 10, 20] as const;
const ROW_NAMES = ["20 below", "10 below", "Average", "10 above", "20 above"] as const;
/** The projection everyone else has in the table; only the difference matters. */
const OTHERS = 110;

/** "under 1%" wraps in a narrow cell: the table writes it as Playoff odds does. */
const short = (text: string): string => text.replace("under ", "<").replace("over ", ">");

/** Each cell is the chance to survive, `[row][column]`: the answer's own sum, so one
 * minus the unrounded chance of going out, then rounded (#1457). */
export function tableRows(): readonly (readonly string[])[] {
  return TABLE_ABOVE.map((above) =>
    TABLE_TEAMS.map((teams) =>
      short(percent(1 - outChance(OTHERS + above, Array<number>(teams - 1).fill(OTHERS)))),
    ),
  );
}

const nearest = (list: readonly number[], value: number): number =>
  list.reduce(
    (best, x, i) => (Math.abs(x - value) < Math.abs((list[best] ?? 0) - value) ? i : best),
    0,
  );

/** The row and column closest to what was typed. */
export function nearestCell(week: Week): { readonly row: number; readonly column: number } {
  const others =
    week.teams === 2 ? week.lowest : (week.average * week.teams - week.mine) / (week.teams - 1);
  return {
    row: nearest(TABLE_ABOVE, week.mine - others),
    column: nearest(TABLE_TEAMS, week.teams),
  };
}

function EveryoneTable({ week }: { readonly week: Week | null }): JSX.Element {
  const rows = useMemo(tableRows, []);
  const at = week === null ? null : nearestCell(week);
  const yours = <span class="ot-sr"> (nearest to yours)</span>;
  return (
    <section class="ots-card">
      <h2>Chance to survive</h2>
      <p class="otgl-note">
        If every other team had the same projection. Your answer above also counts the lowest team.
      </p>
      <table class="otgl-table">
        <thead>
          <tr>
            <th scope="col">Yours</th>
            {TABLE_TEAMS.map((teams, column) => (
              <th key={teams} scope="col" data-near={at?.column === column}>
                {teams}
                <span class="ot-sr"> teams</span>
                {at?.column === column ? yours : null}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((cells, row) => (
            <tr key={ROW_NAMES[row]}>
              <th scope="row" data-near={at?.row === row}>
                {ROW_NAMES[row]}
                {at?.row === row ? yours : null}
              </th>
              {cells.map((cell, column) => (
                <td key={column}>{cell}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

/** The check on real leagues (docs/LINEUP.md, the guillotine odds). */
export const CHECKED = [
  { said: "under 10%", average: "5.1%", out: "5.2%", weeks: "23,042" },
  { said: "10% to 20%", average: "14.0%", out: "14.8%", weeks: "8,739" },
  { said: "20% to 30%", average: "24.2%", out: "24.0%", weeks: "2,711" },
  { said: "30% to 45%", average: "36.1%", out: "34.5%", weeks: "1,364" },
  { said: "45% and up", average: "61.2%", out: "60.2%", weeks: "849" },
] as const;

function Checked(): JSX.Element {
  return (
    <section class="ots-card">
      <h2>Were the chances right?</h2>
      <p class="otgl-note">
        How often teams went out, against the chance we gave. We checked them on 290 real Sleeper
        guillotine leagues from 2025, using the projections Sleeper saved. A poor projection gives a
        poor answer.
      </p>
      <table class="otgl-table">
        <thead>
          <tr>
            <th scope="col">We said</th>
            <th scope="col">On average</th>
            <th scope="col">Went out</th>
            <th scope="col">Times checked</th>
          </tr>
        </thead>
        <tbody>
          {CHECKED.map((r) => (
            <tr key={r.said}>
              <th scope="row">{r.said}</th>
              <td>{r.average}</td>
              <td>{r.out}</td>
              <td>{r.weeks}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

function HowItWorks(): JSX.Element {
  return (
    <section class="ots-card">
      <h2>How guillotine leagues work</h2>
      <p>
        In a guillotine league (also called Chopped or Knockout), the lowest scoring team is out
        each week and its players go to waivers, where the teams still in can get them. The last
        team left wins.
      </p>
      <h3>What to do with your chance</h3>
      <p>
        When it is high, spend on points you can start this week. When it is low, you can keep your
        waiver money (FAAB) for later. In ESPN Knockout leagues with waiver money, Handcuff also has
        a bid rule. It is not shown to beat active managers.
      </p>
      <p>
        <a class="otgl-guide" href="../guide/#guillotine">
          Read about the bid rule
        </a>
      </p>
      <p class="otgl-note">
        Each team's score is treated as a bell curve around its projection, with the usual spread of
        a fantasy team (20.9 points). The lowest other team is set where you say, and the rest share
        what is left of the average.
      </p>
    </section>
  );
}
