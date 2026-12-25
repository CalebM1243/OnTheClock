/**
 * The handcuffs page: should you draft your running back's backup, and who the backups
 * are. Drawn into the built HTML (`draw.tsx`); the server puts the 32 rows in as it serves
 * it. Every number here has a row in `docs/CLAIMS.md`.
 */
import type { JSX } from "preact";

import type { Handcuffs, HandcuffTeam } from "../core/api.gen";
import { NextStep } from "../site/NextStep";
import { PageHeader } from "../site/PageHeader";
import { REPO_URL } from "../stats/words";
import { PlayerPic } from "../ui/PlayerPic";
import { SiteFooter } from "../ui/SiteNav";

export const HEADING = "Should you handcuff your running back?";
export const ANSWER = "Usually not in the draft";
export const NO_LIST = "The team list isn't ready yet. Try again in a few minutes.";

export function TeamRow({ team }: { readonly team: HandcuffTeam }): JSX.Element {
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
        <b>{team.starter}</b>
        <span class="oth-backup">Backup: {team.backup}</span>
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

export function HandcuffsPage({ list }: { readonly list: Handcuffs | null }): JSX.Element {
  const teams = list?.teams ?? [];
  return (
    <div class="ots-frame">
      <PageHeader
        page={null}
        heading={HEADING}
        line="A handcuff is the backup behind your starting running back. Tested on real drafts and real results."
      />
      <div class="ots-page">
        <Answer />
        <HowOften />
        <PickedUpLate />
        <section class="ots-card oth-card" aria-labelledby="oth-every">
          <h2 id="oth-every">Every team's backup</h2>
          <p class="oth-date">{list?.line ?? ""}</p>
          <ul class="oth-list">
            {teams.length === 0 ? (
              <li class="oth-none">{NO_LIST}</li>
            ) : (
              teams.map((team) => <TeamRow key={team.team} team={team} />)
            )}
          </ul>
        </section>
        <details class="ots-card oth-fold">
          <summary>How this works</summary>
          <p>
            The draft test forced the advice to take the backup of its best running back in the last
            six rounds, in real Sleeper drafts scored on real results.
          </p>
          <p>
            "How often it matters" counts all 32 starters, not only drafted ones, in regular fantasy
            weeks. The starter is the one on the Week 1 depth chart. "Missed" means no touches that
            week. Only the named backup is counted, not whoever else stepped in.
          </p>
          <p>
            "Picking him up late" adds the backup to teams in real past leagues and works out their
            title chance with and without him. It is a second look at results, not a promise.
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
      <SiteFooter />
    </div>
  );
}
