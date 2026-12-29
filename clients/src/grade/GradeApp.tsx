/**
 * The page /app/grade/ (#2108): paste the link of a finished Sleeper draft, see every
 * team's grade and place, and share one. No account. Team names are other people's words:
 * they are only ever drawn as text, and the shared card leaves them out.
 */
import { useEffect, useLayoutEffect, useRef, useState } from "preact/hooks";
import type { FunctionComponent, JSX } from "preact";

import type { GradeOut, GradeTeam } from "../core/api.gen";
import type { OwnGrade } from "../core/grade-card";
import { Icon } from "../site/Icon";
import { PageHeader } from "../site/PageHeader";
import { Problem } from "../site/Problem";
import { Skeleton } from "../site/Skeleton";
import { SiteFooter } from "../ui/SiteNav";
import { asked } from "./link";
import { gradeDraft, openSeason, type GradeFetch, type Season } from "./load";

export const NOT_A_LINK = "That isn't a Sleeper draft or league link.";
export const ESPN_DRAFTS = "ESPN drafts need our extension.";

type Phase =
  | { readonly kind: "waiting" }
  | { readonly kind: "grading" }
  | { readonly kind: "espn" }
  | { readonly kind: "refused"; readonly message: string }
  | { readonly kind: "graded"; readonly grade: GradeOut };

function Players({ team }: { readonly team: GradeTeam }): JSX.Element {
  return (
    <ol class="otgr-players">
      {team.players.map((player) => (
        <li key={player.pickNo}>
          <span class="otgr-pick">
            {player.price === null ? `Pick ${player.pickNo}` : `$${player.price}`}
          </span>
          <span class="otgr-player">{player.name}</span>
          <span class="otgr-meta">
            {[player.position, player.nflTeam].filter(Boolean).join(" · ")}
          </span>
        </li>
      ))}
    </ol>
  );
}

type Sheet = FunctionComponent<{ readonly own: OwnGrade; readonly onClose: () => void }>;

/** "Share this grade". The card's code is fetched at the first press. */
function Share({ own }: { readonly own: OwnGrade }): JSX.Element {
  const [open, setOpen] = useState<Sheet | null>(null);
  const [failed, setFailed] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const wasOpen = useRef(false);
  // Back to the button once the sheet is gone (Safari gives a tapped button no focus).
  useEffect(() => {
    if (wasOpen.current && open === null) button.current?.focus();
    wasOpen.current = open !== null;
  }, [open]);
  const press = (): void => {
    setFailed(false);
    import("./share").then(
      (found) => setOpen(() => found.GradeCardSheet),
      () => setFailed(true),
    );
  };
  const Open = open;
  return (
    <>
      <button ref={button} type="button" class="ot-btn otgr-share" onClick={press}>
        <Icon name="share" />
        Share this grade
      </button>
      {failed && (
        <p class="otgr-problem" role="alert">
          The share card didn't load. Try again.
        </p>
      )}
      {Open !== null && <Open own={own} onClose={() => setOpen(null)} />}
    </>
  );
}

function Team({ team, teams }: { readonly team: GradeTeam; readonly teams: number }): JSX.Element {
  const own = {
    team: {
      name: "My team",
      grade: team.grade,
      powerRank: team.place,
      playoffs: team.playoffs,
      winRate: team.winRate,
      lineup: team.lineup,
    },
    teams,
    draftId: "",
  };
  return (
    <li>
      <details class="otgr-team">
        <summary>
          <span class="otgr-place">{team.place}</span>
          <span class="otgr-name">{team.name}</span>
          <strong class="otgr-grade">{team.grade}</strong>
        </summary>
        <Players team={team} />
        <Share own={own} />
      </details>
    </li>
  );
}

function Results({ grade }: { readonly grade: GradeOut }): JSX.Element {
  // The keyboard and a screen reader go on to what arrived.
  const title = useRef<HTMLHeadingElement>(null);
  useLayoutEffect(() => title.current?.focus(), [grade]);
  return (
    <section class="ots-card otgr-results" aria-labelledby="otgr-results-title">
      <h2 id="otgr-results-title" ref={title} tabIndex={-1}>
        Draft grades
      </h2>
      <p class="ots-meaning">Tap a team to see its players.</p>
      <ol class="otgr-teams">
        {grade.teams.map((team) => (
          <Team key={team.place} team={team} teams={grade.teams.length} />
        ))}
      </ol>
      <p class="otgr-basis">
        Grades come from projections for the {grade.season} season. They promise nothing about
        winning.
      </p>
      <details class="otgr-how">
        <summary>How the grades work</summary>
        <p>
          We play the season many times over with each team's best lineup. A team's grade is how
          often it beats the others in a week.
        </p>
        <p>
          Preseason projections miss a lot: much of a season is luck, injuries and waiver moves.
          Treat one step between two grades as a lean, not a verdict.
        </p>
      </details>
      <p>
        <a class="ot-btn" data-kind="primary" href="/app/">
          Get this during your next draft
        </a>
      </p>
    </section>
  );
}

/** The paste box and what it got back. */
function Ask(props: { readonly get: GradeFetch; readonly season: string }): JSX.Element {
  const [pasted, setPasted] = useState("");
  const [phase, setPhase] = useState<Phase>({ kind: "waiting" });
  const busy = phase.kind === "grading";
  const submit = (event: Event): void => {
    event.preventDefault();
    if (busy || pasted.trim() === "") return;
    const found = asked(pasted);
    if (found.kind === "espn" || found.kind === "no") {
      setPhase(found.kind === "espn" ? { kind: "espn" } : { kind: "refused", message: NOT_A_LINK });
      return;
    }
    setPhase({ kind: "grading" });
    void gradeDraft(props.get, found.id, found.kind).then((result) =>
      setPhase(
        result.kind === "ok"
          ? { kind: "graded", grade: result.grade }
          : { kind: "refused", message: result.message },
      ),
    );
  };

  return (
    <>
      <section class="ots-card otgr-ask" aria-label="Your draft">
        <form class="otgr-form" onSubmit={submit}>
          <label for="otgr-link">Paste your Sleeper draft or league link</label>
          <input
            id="otgr-link"
            type="text"
            inputMode="url"
            autoComplete="off"
            autoCapitalize="off"
            spellcheck={false}
            maxLength={300}
            value={pasted}
            onInput={(event) => setPasted((event.target as HTMLInputElement).value)}
          />
          <button type="submit" class="ot-btn" data-kind="primary" aria-disabled={busy}>
            {busy ? "Grading…" : "Grade it"}
          </button>
        </form>
        <p class="ots-meaning">For finished {props.season} drafts.</p>
        <p class="otgr-said" role="status">
          {busy ? "Reading the draft and grading it. This takes a few seconds." : ""}
        </p>
        {phase.kind === "refused" && (
          <p class="otgr-problem" role="alert">
            {phase.message}
          </p>
        )}
        {phase.kind === "espn" && (
          <p class="otgr-problem" role="alert">
            {ESPN_DRAFTS} <a href="/app/extension/">Get the Chrome extension</a>
          </p>
        )}
      </section>
      {phase.kind === "graded" && <Results grade={phase.grade} />}
    </>
  );
}

function Closed(): JSX.Element {
  return (
    <section class="ots-card">
      <p>Draft grades aren't open yet.</p>
      <p>
        <a class="ot-btn" data-kind="primary" href="/app/practice/">
          Try a practice draft
        </a>
      </p>
    </section>
  );
}

export function GradeApp(props: { readonly get: GradeFetch }): JSX.Element {
  const [found, setFound] = useState<Season | null>(null);
  const [tries, setTries] = useState(0);
  useEffect(() => {
    let live = true;
    void openSeason(props.get).then((season) => {
      if (live) setFound(season);
    });
    return () => {
      live = false;
    };
  }, [props.get, tries]);

  return (
    <div class="ots-frame">
      <PageHeader page={null} title="Grade your draft" />
      {found === null && <Skeleton shape="card" />}
      {found?.kind === "closed" && <Closed />}
      {found?.kind === "failed" && (
        <Problem
          page
          what="your grade"
          message={found.message}
          onRetry={() => setTries((n) => n + 1)}
        />
      )}
      {found?.kind === "open" && <Ask get={props.get} season={found.season} />}
      <SiteFooter current="/app/grade/" />
    </div>
  );
}
