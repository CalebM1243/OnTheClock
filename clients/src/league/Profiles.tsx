/**
 * Managers: who stands out, then every team in one table that sorts by its columns: how
 * well its manager set the lineup, used the waiver wire and traded. Read from the same
 * graded card as the Trades tab; teams are labelled by their team name, never by an account.
 */
import type { ComponentChildren, JSX } from "preact";
import { useState } from "preact/hooks";

import type { ManagerProfileOut, RegretTeamOut } from "../core/api.gen";
import { Icon } from "../site/Icon";
import { TeamDisc } from "../site/TeamDisc";
import { More } from "./More";
import { efficiency } from "./Regret";
import { Figure, TeamRow, toneOf } from "./TeamRow";

type RegretTeam = Pick<RegretTeamOut, "team" | "actual" | "best">;
type Profile = ManagerProfileOut;

/** A regular-season record, for the order of teams that are level. */
export interface TeamRecord {
  readonly team: number;
  readonly wins: number;
  readonly ties: number;
  readonly pointsFor: number;
}

export function percent(value: number): string {
  return `${Math.round(value * 100)}%`;
}

function signed(value: number): string {
  const rounded = value.toFixed(1);
  return value > 0 ? `+${rounded}` : rounded.replace("-", "\u2212");
}

interface Badge {
  readonly label: string;
  /** What earned it, in a few words. */
  readonly why: (profile: Profile) => string;
  /** The number behind it. */
  readonly number: (profile: Profile) => { readonly big: string; readonly under: string };
}

const lineupShare = (p: Profile): { big: string; under: string } => ({
  big: p.lineupEfficiency === null ? "" : percent(p.lineupEfficiency),
  under: "best lineup",
});
const tradePoints = (p: Profile): { big: string; under: string } => ({
  big: signed(p.tradeNet),
  under: "points",
});

/** Badge code (from the server) -> the words shown and the number behind it. */
export const BADGES: Readonly<Record<string, Badge>> = {
  sharp_lineups: {
    label: "Sharp lineups",
    why: () => "Best lineups in the league",
    number: lineupShare,
  },
  trade_shark: {
    label: "Trade shark",
    why: () => "Gained the most from trades",
    number: tradePoints,
  },
  sniper: {
    label: "Waiver sniper",
    why: () => "Best share of pickups that helped",
    number: (p) => ({ big: percent(p.hitRate ?? 0), under: `of ${p.pickups}` }),
  },
  wire_hawk: {
    label: "Busiest on waivers",
    why: () => "Picked up the most players",
    number: (p) => ({ big: String(p.pickups), under: "pickups" }),
  },
  trader: {
    label: "Trade machine",
    why: () => "Made the most trades",
    number: (p) => ({ big: String(p.trades), under: "trades" }),
  },
  sloppy_lineups: {
    label: "Lineup slips",
    why: () => "Furthest from the best lineup",
    number: lineupShare,
  },
  trade_victim: {
    label: "Fleeced",
    why: () => "Lost the most in trades",
    number: tradePoints,
  },
  regret: {
    label: "Drop regret",
    why: (p) =>
      p.dropRegret === null
        ? "Dropped a player who then scored big"
        : `Dropped ${p.dropRegret.player}`,
    number: (p) => ({
      big: p.dropRegret === null ? "" : p.dropRegret.points.toFixed(0),
      under: "pts for others",
    }),
  },
};

export interface ProfilesProps {
  readonly profiles: readonly Profile[];
  readonly label: (team: number) => string;
  readonly records?: readonly TeamRecord[] | undefined;
  /** Lineup regret's points, so both pages show one share (issue #2467). */
  readonly regret?: readonly RegretTeam[] | undefined;
  /** Best ball: every lineup is the best one, so nothing is said of lineups. */
  readonly bestBall?: boolean;
}

/** The server's share is rounded once already, so rounding it again can end a percent away
 * from the Lineup regret page: take the share from the same points that page does. */
function sharedShare(profiles: readonly Profile[], regret: readonly RegretTeam[]): Profile[] {
  return profiles.map((p) => {
    const points = regret.find((t) => t.team === p.team);
    if (points === undefined || p.lineupEfficiency === null) return p;
    return { ...p, lineupEfficiency: efficiency(points) / 100 };
  });
}

export function Profiles(props: ProfilesProps): JSX.Element {
  const { label } = props;
  const profiles = sharedShare(props.profiles, props.regret ?? []);
  if (profiles.length === 0) {
    return (
      <p class="ots-status">
        No manager profiles yet: a league needs a played week, and ESPN leagues need the extension
        to read it first.
      </p>
    );
  }
  const earned = Object.entries(BADGES).flatMap(([code, badge]) =>
    profiles.filter((p) => p.badges.includes(code)).map((profile) => ({ code, badge, profile })),
  );
  return (
    <div class="otl-page">
      {earned.length > 0 && <StandsOut earned={earned} label={label} />}
      <section class="ots-card" aria-labelledby="otl-managers-title">
        <h2 id="otl-managers-title" {...(earned.length === 0 ? { "data-page-heading": "" } : {})}>
          Every manager
        </h2>
        <ManagerTable {...props} profiles={profiles} />
      </section>
      <More label="How this works">
        <p class="otl-note">
          A pickup counts as added points when the lineup a manager could have set (starters picked
          by their season average, paid their real points that week) scored more with him than
          without. Badges go only to a clear leader; a tie earns none.
          {props.bestBall !== true &&
            " Best lineup is points started over the points of the best lineup the roster allowed each week; benched is the difference."}
        </p>
      </More>
    </div>
  );
}

function StandsOut(props: {
  readonly earned: readonly {
    readonly code: string;
    readonly badge: Badge;
    readonly profile: Profile;
  }[];
  readonly label: (team: number) => string;
}): JSX.Element {
  return (
    <section class="ots-card otl-topcard" aria-labelledby="otl-standout-title">
      <h2 id="otl-standout-title" data-page-heading>
        Who stands out
      </h2>
      <ul class="otl-teams ots-list2 otl-standouts">
        {props.earned.map(({ code, badge, profile }) => {
          const { big, under } = badge.number(profile);
          return (
            <li key={`${code}-${profile.team}`}>
              <TeamRow
                team={profile.team}
                name={props.label(profile.team)}
                right={big === "" ? undefined : <Figure under={under}>{big}</Figure>}
              >
                <span class="otl-team-sub">
                  <span class="otl-badge">{badge.label}</span> {badge.why(profile)}
                </span>
              </TeamRow>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

interface Column {
  readonly id: string;
  readonly head: string;
  /** What the table sorts by; null: not known, always last. */
  readonly value: (profile: Profile) => number | null;
  readonly cell: (profile: Profile) => ComponentChildren;
  /** Said under the table when no team has anything in this column. */
  readonly none: string;
  /** On a phone it is in the row's fold. */
  readonly folded: boolean;
}

const LINEUP: Column = {
  id: "lineup",
  head: "Best lineup",
  value: (p) => (p.lineupEfficiency === null ? null : Math.round(p.lineupEfficiency * 100)),
  cell: (p) =>
    p.lineupEfficiency === null ? (
      "Not known"
    ) : (
      <>
        {percent(p.lineupEfficiency)}
        <span class="otl-meter" aria-hidden="true">
          <span style={{ width: percent(Math.min(1, p.lineupEfficiency)) }} />
        </span>
      </>
    ),
  none: "How close each lineup came to the best one isn't known yet.",
  folded: false,
};

const COLUMNS: readonly Column[] = [
  LINEUP,
  {
    id: "pickups",
    head: "Pickups that helped",
    value: (p) => p.pickupHits,
    cell: (p) => (p.pickups === 0 ? "0" : `${p.pickupHits} of ${p.pickups}`),
    none: "No pickups yet.",
    folded: false,
  },
  {
    id: "bench",
    head: "Points benched",
    value: (p) => (p.lineupEfficiency === null ? null : Math.round(p.benchPoints)),
    cell: (p) => (p.lineupEfficiency === null ? "Not known" : p.benchPoints.toFixed(0)),
    none: "No points left on a bench yet.",
    folded: true,
  },
  {
    id: "trades",
    head: "Trades",
    value: (p) => p.trades,
    cell: (p) => (
      <>
        {p.trades}
        <span class="otl-mgr-net" data-tone={toneOf(p.tradeNet)}>
          {p.trades > 0 && `${signed(p.tradeNet)} pts`}
        </span>
      </>
    ),
    none: "No trades yet.",
    folded: true,
  },
];

/** The columns a best ball league goes without. */
const OF_LINEUPS: ReadonlySet<string> = new Set([LINEUP.id, "bench"]);

/** Nothing to compare: every team has 0, or nobody's number is known. */
function isBare(column: Column, profiles: readonly Profile[]): boolean {
  if (column.id === "pickups") return profiles.every((p) => p.pickups === 0);
  return profiles.every((p) => (column.value(p) ?? 0) === 0);
}

interface Sort {
  /** A column's id, or "team". */
  readonly by: string;
  readonly down: boolean;
}

/** The teams in the table's order. Level teams: the better record first. */
export function sorted(
  props: Pick<ProfilesProps, "profiles" | "label" | "records">,
  sort: Sort,
): Profile[] {
  const { profiles, label, records = [] } = props;
  const wins = (team: number): readonly [number, number] => {
    const row = records.find((r) => r.team === team);
    return row === undefined ? [0, 0] : [row.wins + row.ties / 2, row.pointsFor];
  };
  const byRecord = [...profiles].sort((a, b) => {
    const [x, y] = [wins(a.team), wins(b.team)];
    return y[0] - x[0] || y[1] - x[1];
  });
  const way = sort.down ? -1 : 1;
  if (sort.by === "team") {
    return byRecord.sort((a, b) => way * label(a.team).localeCompare(label(b.team)));
  }
  const column = COLUMNS.find((c) => c.id === sort.by) ?? LINEUP;
  return byRecord.sort((a, b) => {
    const [x, y] = [column.value(a), column.value(b)];
    if (x === null || y === null) return Number(x === null) - Number(y === null);
    return way * (x - y);
  });
}

function ManagerTable(props: ProfilesProps): JSX.Element {
  const { profiles } = props;
  const [sort, setSort] = useState<Sort>({
    by: props.bestBall === true ? "pickups" : LINEUP.id,
    down: true,
  });
  const all = props.bestBall === true ? COLUMNS.filter((c) => !OF_LINEUPS.has(c.id)) : COLUMNS;
  const columns = all.filter((column) => !isBare(column, profiles));
  // Without a lineup of any team, nobody knows what was benched either.
  const lineups = profiles.some((p) => p.lineupEfficiency !== null);
  const bare = all.filter((c) => !columns.includes(c) && (lineups || c.id !== "bench"));
  const regrets = profiles.some((p) => p.dropRegret !== null);
  const choose = (by: string): void =>
    setSort((now) => ({ by, down: now.by === by ? !now.down : by !== "team" }));
  const head = (id: string, words: string, folded: boolean): JSX.Element => (
    <th
      key={id}
      scope="col"
      data-folded={folded ? "" : undefined}
      aria-sort={sort.by === id ? (sort.down ? "descending" : "ascending") : undefined}
    >
      <button type="button" onClick={() => choose(id)}>
        {words}
        <span class="otl-sort" data-on={sort.by === id ? (sort.down ? "down" : "up") : undefined}>
          <Icon name="chevron-right" size={14} />
        </span>
      </button>
    </th>
  );
  return (
    <>
      <div class="otl-scroll">
        <table class="otl-table otl-mgr">
          <thead>
            <tr>
              {head("team", "Team", false)}
              {columns.map((column) => head(column.id, column.head, column.folded))}
              {regrets && (
                <th scope="col" data-folded="">
                  Biggest drop regret
                </th>
              )}
              <th scope="col" data-phone="">
                <span class="otl-sr">More</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {sorted(props, sort).map((profile) => (
              <Manager
                key={profile.team}
                profile={profile}
                name={props.label(profile.team)}
                columns={columns}
                regrets={regrets}
              />
            ))}
          </tbody>
        </table>
      </div>
      {bare.length > 0 && <p class="otl-note">{bare.map((c) => c.none).join(" ")}</p>}
    </>
  );
}

/** "Caleb Williams, 29 pts for others". */
const regretText = (regret: NonNullable<Profile["dropRegret"]>): string =>
  `${regret.player}, ${regret.points.toFixed(0)} pts for others`;

/** One team's row, and on a phone the fold under it with the columns that don't fit. */
function Manager(props: {
  readonly profile: Profile;
  readonly name: string;
  readonly columns: readonly Column[];
  /** Any team has a drop regret, so the column is there. */
  readonly regrets: boolean;
}): JSX.Element {
  const { profile, name, columns } = props;
  const [open, setOpen] = useState(false);
  const folded = columns.filter((column) => column.folded);
  const more = folded.length > 0 || profile.dropRegret !== null;
  const toggle = (): void => setOpen((now) => !now);
  return (
    <>
      <tr data-open={open ? "" : undefined} onClick={more ? toggle : undefined}>
        <td>
          <span class="otl-cell-team">
            <TeamDisc team={profile.team} name={name} size="s" />
            <span>{name}</span>
          </span>
        </td>
        {columns.map((column) => (
          <td key={column.id} class="num" data-folded={column.folded ? "" : undefined}>
            {column.cell(profile)}
          </td>
        ))}
        {props.regrets && (
          <td class="otl-mgr-regret" data-folded="">
            {profile.dropRegret === null ? "–" : regretText(profile.dropRegret)}
          </td>
        )}
        <td data-phone="">
          {more && (
            <button
              type="button"
              class="otl-mgr-more"
              aria-expanded={open}
              aria-label={`More about ${name}`}
              onClick={(event) => {
                event.stopPropagation(); // the row opens it too
                toggle();
              }}
            >
              <Icon name="chevron-right" size={18} />
            </button>
          )}
        </td>
      </tr>
      {open && (
        <tr class="otl-mgr-fold" data-phone="">
          <td colSpan={columns.length - folded.length + 2}>
            <dl>
              {folded.map((column) => (
                <div key={column.id}>
                  <dt>{column.head}</dt>
                  <dd>{column.cell(profile)}</dd>
                </div>
              ))}
              {profile.dropRegret !== null && (
                <div>
                  <dt>Biggest drop regret</dt>
                  <dd>{regretText(profile.dropRegret)}</dd>
                </div>
              )}
            </dl>
          </td>
        </tr>
      )}
    </>
  );
}
