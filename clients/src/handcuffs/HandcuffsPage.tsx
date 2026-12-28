/**
 * The handcuffs page: should you draft your running back's backup, and who the backups
 * are. Drawn into the built HTML (`draw.tsx`); the server puts the 32 rows in as it serves
 * it. Every number here has a row in `docs/CLAIMS.md`.
 */
import type { ComponentChildren, JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { Handcuffs, HandcuffTeam } from "../core/api.gen";
import { nameMatches, searchForm } from "../core/finder";
import { NextStep } from "../site/NextStep";
import { PageHeader } from "../site/PageHeader";
import { REPO_URL } from "../stats/words";
import { PlayerOpener, TapName } from "../player/Tap";
import { PlayerPic } from "../ui/PlayerPic";
import { SiteFooter } from "../ui/SiteNav";

export const HEADING = "Should you handcuff your running back?";
export const ANSWER = "Usually not in the draft";
export const NO_LIST = "The team list isn't ready yet. Try again in a few minutes.";
export const FIND = "Find your running back";
export const NO_MATCH = "No starter or backup by that name.";
/** How long the box must hold still before the number of matches is said. */
export const SAY_COUNT_MS = 700;

/** A back's name, a way into his picture and team where the list has his id. */
function Back(props: {
  readonly name: string;
  readonly id: string | null | undefined;
  readonly role: string;
  readonly team: string;
}): JSX.Element {
  const { name, id, role, team } = props;
  const facts = { tiles: [{ name: "Role", value: role }] };
  return <TapName player={{ playerId: id ?? "", name, position: "RB", team, facts }} />;
}

export function TeamRow(props: {
  readonly team: HandcuffTeam;
  /** Who has the backup in the person's league; left out, nothing is said. */
  readonly who?: string | undefined;
}): JSX.Element {
  const { team, who } = props;
  const code = team.logo.toUpperCase();
  return (
    // The letters are for a logo that fails before the script can swap in the disc.
    <li class="oth-row" style={{ "--letters": `"${code}"` }}>
      <PlayerPic
        player={{ playerId: "", name: team.name, position: "DEF", team: code }}
        source="espn"
        size="s"
      />
      <span class="oth-who">
        <span class="oth-team">{team.name}</span>
        <b>
          <Back name={team.starter} id={team.starterId} role="Starter" team={code} />
        </b>
        <span class="oth-backup">
          Backup: <Back name={team.backup} id={team.backupId} role="Backup" team={code} />
          {who === undefined ? null : <span class="oth-who-has"> · {who}</span>}
        </span>
      </span>
    </li>
  );
}

function Figure(props: { readonly value: string; readonly words: string }): JSX.Element {
  return (
    <p class="oth-figure">
      <b>{props.value}</b>
      <span>{props.words}</span>
    </p>
  );
}

function Answer(): JSX.Element {
  return (
    <section class="ots-card oth-lead" aria-labelledby="oth-answer">
      <h2 id="oth-answer">{ANSWER}</h2>
      <div class="oth-figures">
        <Figure value="−13.2" words="points in 2025 (range −17.0 to −9.6)" />
        <Figure value="−4.6" words="points in 2026, 13 weeks (range −7.6 to −1.6)" />
      </div>
      <p class="oth-small">
        What drafting the backup late cost a season, against the pick our advice made, over these
        drafts. A different season could differ by more.
      </p>
      <NextStep />
    </section>
  );
}

/** Drafting him is the answer above; this is the other question. Only what the test of
 * late pickups showed (docs/CLAIMS.md). */
function PickedUpLate(): JSX.Element {
  return (
    <section class="ots-card oth-card" aria-labelledby="oth-late">
      <h2 id="oth-late">Picking him up late in the season</h2>
      <p>
        We replayed past Sleeper leagues from 2022 to 2025, for teams near the top with a weak bench
        in weeks 11 to 14. Picking up your own handcuff did about the same as keeping your worst
        healthy bench player, and worse than adding the best free agent.
      </p>
      <p>
        A backup who really takes over is worth more. It is hard to know which one will before your
        starter gets hurt.
      </p>
    </section>
  );
}

function HowOften(): JSX.Element {
  return (
    <section class="ots-card oth-card" aria-labelledby="oth-often">
      <h2 id="oth-often">How often it matters</h2>
      <p>Starting running backs, 303 team seasons from 2015 to 2024:</p>
      <div class="oth-figures">
        <Figure value="68%" words="missed at least one week" />
        <Figure value="30%" words="missed four or more" />
        <Figure value="15%" words="missed eight or more" />
      </div>
      <p>On average a starter missed 3.1 weeks.</p>
      <p>
        With the starter out, the backup scored 8.5 PPR points a week (5.6 when the starter played;
        the starter himself averaged 13.6). He had 12 or more in 29% of those weeks, 20 or more in
        10%, and no touches in 23%.
      </p>
      <p>
        It can pay off. One example: in 2022 Seattle's Rashaad Penny missed 11 weeks, and Kenneth
        Walker scored 12 or more in 8 of them.
      </p>
    </section>
  );
}

/** The teams where the typed text is part of the starter's or backup's name, or of the
 * team's name or letters. Nothing typed keeps every team. */
export function teamsFound(teams: readonly HandcuffTeam[], query: string): readonly HandcuffTeam[] {
  if (searchForm(query) === "") return teams;
  return teams.filter((t) =>
    [t.starter, t.backup, t.name, t.team].some((words) => nameMatches(query, words)),
  );
}

/** The search box under the title, with what it finds right below it (design review of
 * #1459). The box appears once the script runs: without scripts it could do nothing, and
 * the full list is at the end of the page. Its room is kept, so nothing moves. */
function Find(props: {
  readonly teams: readonly HandcuffTeam[];
  readonly words: Words;
}): JSX.Element {
  const { teams, words } = props;
  const [ready, setReady] = useState(false);
  const [query, setQuery] = useState<string | null>(null);
  const [said, setSaid] = useState("");
  const typed = searchForm(query ?? "") !== "";
  const hits = typed ? teamsFound(teams, query ?? "") : [];
  useEffect(() => setReady(true), []);
  useEffect(() => {
    // Nothing is said until the person has typed, and nothing for an emptied box.
    setSaid("");
    if (!typed) return undefined;
    const count = hits.length === 1 ? "1 team" : `${hits.length} teams`;
    const timer = setTimeout(() => setSaid(hits.length === 0 ? NO_MATCH : count), SAY_COUNT_MS);
    return () => clearTimeout(timer);
  }, [query]);
  return (
    <div class="oth-find">
      {ready && teams.length > 0 ? (
        <label>
          <span>{FIND}</span>
          <input
            type="search"
            autoComplete="off"
            autoCapitalize="off"
            spellcheck={false}
            maxLength={60}
            placeholder="Player or team"
            value={query ?? ""}
            onInput={(e) => setQuery(e.currentTarget.value)}
          />
        </label>
      ) : null}
      <span class="ot-sr" role="status">
        {said}
      </span>
      {hits.length > 0 ? (
        <ul class="ots-card oth-list oth-hits">
          {hits.map((team) => (
            <TeamRow key={team.team} team={team} who={words.get(team.team)} />
          ))}
        </ul>
      ) : null}
      {typed && hits.length === 0 ? <p class="oth-nomatch">{NO_MATCH}</p> : null}
    </div>
  );
}

function EveryTeam(props: { readonly list: Handcuffs | null; readonly words: Words }): JSX.Element {
  const { list, words } = props;
  const teams = list?.teams ?? [];
  return (
    <section class="ots-card oth-card" aria-labelledby="oth-every">
      <h2 id="oth-every">Every team's backup</h2>
      <p class="oth-date">{list?.line ?? ""}</p>
      <ul class="oth-list">
        {teams.length === 0 ? (
          <li class="oth-none">{NO_LIST}</li>
        ) : (
          teams.map((team) => <TeamRow key={team.team} team={team} who={words.get(team.team)} />)
        )}
      </ul>
    </section>
  );
}

/** Who has each club's backup, by the club's code. */
type Words = ReadonlyMap<string, string>;
const NO_WORDS: Words = new Map();

export function HandcuffsPage(props: {
  readonly list: Handcuffs | null;
  /** The signed-in person's own backs, above everything else. */
  readonly yours?: ComponentChildren;
  readonly words?: Words;
  /** The list was asked for and did not come. */
  readonly missing?: boolean;
  /** False once it is known nobody's own backs are coming: no room is kept for them. */
  readonly room?: boolean;
}): JSX.Element {
  const { list, words = NO_WORDS } = props;
  // No teams to search, and none on their way: the search box's room would stay an empty
  // gap under the title. While the list is still being read the room is kept.
  const nothingToFind = props.missing === true || list?.teams.length === 0;
  return (
    <PlayerOpener platform="sleeper">
      <div class="ots-frame">
        <PageHeader
          page={null}
          heading={HEADING}
          help="handcuffs"
          line="A handcuff is the backup behind your starting running back. Tested on real drafts and real results."
        />
        <div class="ots-page">
          {nothingToFind ? null : <Find teams={list?.teams ?? []} words={words} />}
          {props.yours ??
            (props.room === false ? null : <div class="oth-yours-room" aria-hidden="true" />)}
          <Answer />
          <HowOften />
          <PickedUpLate />
          <EveryTeam list={list} words={words} />
          <details class="ots-card oth-fold">
            <summary>How this works</summary>
            <p>
              The draft test forced the advice to take the backup of its best running back in the
              last six rounds, in real Sleeper drafts scored on real results.
            </p>
            <p>
              "How often it matters" counts all 32 starters, not only drafted ones, in regular
              fantasy weeks. The starter is the one on the Week 1 depth chart. "Missed" means no
              touches that week. Only the named backup is counted, not whoever else stepped in.
            </p>
            <p>
              "Picking him up late" adds the backup to teams in real past leagues and works out
              their title chance with and without him. It is a second look at results, not a
              promise.
            </p>
            <p>
              Depth charts come from{" "}
              <a href="https://github.com/nflverse/nflverse-data" rel="noreferrer">
                nflverse
              </a>{" "}
              (CC BY 4.0) and are read once a day.
            </p>
            <p>
              <a href={`${REPO_URL}docs/STRATEGIES.md`} rel="noreferrer">
                How we tested
              </a>
            </p>
          </details>
        </div>
        <SiteFooter from="handcuffs" />
      </div>
    </PlayerOpener>
  );
}
