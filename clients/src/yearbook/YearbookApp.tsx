/**
 * The yearbook (issue #2877), at /app/yearbook/: the chosen league's whole season in one
 * book, to read, print or keep. Everything in it is what a League page already shows.
 * Nothing is uploaded, and there is no public link.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import { chosenLeague, loadPlatform } from "../league/choice";
import { useEspnChoice } from "../league/espn-choice";
import type { Failure, LeagueFetch, Platform } from "../league/load";
import { Loading } from "../league/Loading";
import { PlayerOpener } from "../player/Tap";
import { keptEspnLeague } from "../site/espn-names";
import { Empty } from "../site/Empty";
import { PageHeader } from "../site/PageHeader";
import { Problem } from "../site/Problem";
import { SignInPage, useSignedOut } from "../site/SignInGate";
import { PicturesFrom } from "../ui/pics";
import { SiteFooter } from "../ui/SiteNav";
import { chatLines, seasonOf } from "./facts";
import {
  Awards,
  Cover,
  Draft,
  marks,
  Moves,
  Records,
  Scores,
  SeasonLine,
  Standings,
} from "./parts";
import { Teams } from "./parts";
import { readBook, type Book, type BookRead } from "./read";

export interface YearbookProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: LeagueFetch;
}

interface League {
  readonly platform: Platform;
  readonly leagueId: string;
  readonly username: string;
  readonly name: string;
}

/** The league the League page is on; `null` while ESPN's is looked for. */
function useLeague(props: YearbookProps, token: string): League | "none" | null {
  const { storage, serverUrl, fetch } = props;
  const platform = loadPlatform(storage);
  const espn = useEspnChoice({ serverUrl, storage, fetch, token, platform });
  if (platform === "espn") {
    if (espn.kind === "looking") return null;
    if (espn.kind !== "league") return "none";
    const name = keptEspnLeague(storage, espn.leagueId)?.name ?? "Our league";
    return { platform, leagueId: espn.leagueId, username: "", name };
  }
  const kept = platform === "sleeper" ? chosenLeague(storage, platform) : null;
  if (kept === null) return "none";
  return {
    platform,
    leagueId: kept.leagueId,
    username: kept.username,
    name: kept.name || "Our league",
  };
}

interface State {
  readonly book: Book | null;
  readonly done: boolean;
  readonly failed: Failure | null;
}

const START: State = { book: null, done: false, failed: null };

function useBook(read: BookRead | null, attempt: number): State {
  const [state, setState] = useState<State>(START);
  const { serverUrl, fetch, token, platform, leagueId, username } = read ?? {};
  useEffect(() => {
    setState(START);
    if (read === null) return undefined;
    let live = true;
    void readBook(
      read,
      (book, done) => setState({ book, done, failed: null }),
      () => live,
    ).then((failed) => {
      if (live && failed !== null) setState({ book: null, done: true, failed });
    });
    return () => {
      live = false;
    };
  }, [serverUrl, fetch, token, platform, leagueId, username, attempt]);
  return state;
}

interface Part {
  readonly id: string;
  readonly title: string;
  /** Starts a new sheet of paper. */
  readonly sheet?: boolean;
  readonly body: JSX.Element | null;
}

const hasAwards = (book: Book): boolean =>
  (book.awards?.teams.some((t) => t.badges.length > 0) ?? false) ||
  (book.prizes?.rows.some((r) => !r.provisional && r.winners.length > 0) ?? false);

/** Every part a book can have, in order; one with nothing in it (yet) has no body. */
function partsOf(league: string, book: Book): Part[] {
  const { card, ended, odds, draft, awards, prizes, built } = book;
  const made = seasonOf(card);
  const list = made === null ? [] : marks(card, made);
  return [
    {
      id: "cover",
      title: "Cover",
      body: ended === undefined ? null : <Cover {...{ league, card, ended, odds }} />,
    },
    {
      id: "standings",
      title: "Standings",
      sheet: true,
      body: card.luck === null ? null : <Standings card={card} odds={odds} />,
    },
    {
      id: "line",
      title: "The season",
      body:
        made === null || made.tables.length === 0 ? null : <SeasonLine card={card} made={made} />,
    },
    {
      id: "draft",
      title: "The draft",
      sheet: true,
      body: !draft || draft.picks.length === 0 ? null : <Draft report={draft} card={card} />,
    },
    {
      id: "awards",
      title: "Awards",
      body: hasAwards(book) ? <Awards {...{ card, awards, prizes }} /> : null,
    },
    {
      id: "moves",
      title: "Trades and pickups",
      body: card.moves.length === 0 ? null : <Moves card={card} />,
    },
    {
      id: "records",
      title: "Record book",
      body: list.length === 0 ? null : <Records list={list} />,
    },
    {
      id: "teams",
      title: "Every team",
      sheet: true,
      body: made === null ? null : <Teams card={card} made={made} built={built} />,
    },
    {
      id: "scores",
      title: "Every score",
      sheet: true,
      body: made === null ? null : <Scores card={card} made={made} />,
    },
  ];
}

function chatText(book: Book): string {
  const { card, ended, draft } = book;
  const made = seasonOf(card);
  const highest = made === null ? null : (marks(card, made)[0]?.words ?? null);
  const best = draft?.steals[0];
  return chatLines({
    card,
    champion: ended?.kind === "over" ? (ended.finish?.champion.name ?? null) : null,
    highest,
    pick: best === undefined ? null : `${best.name} at pick ${best.pickNo}`,
  });
}

function Do({ book, done }: { book: Book; done: boolean }): JSX.Element {
  const [copied, setCopied] = useState("");
  const copy = (): void => {
    void navigator.clipboard?.writeText(chatText(book)).then(
      () => setCopied("Copied."),
      () => setCopied("Couldn't copy."),
    );
  };
  return (
    <div class="oty-do">
      <button type="button" class="ot-btn ot-btn-primary" disabled={!done} onClick={() => print()}>
        Print or save as PDF
      </button>
      <button type="button" class="ot-btn" disabled={!done} onClick={copy}>
        Copy for the chat
      </button>
      <span role="status">{done ? copied : "Still reading your season…"}</span>
    </div>
  );
}

/** Weeks an ESPN league has that the extension never sent, said once. */
function Missing({ book }: { book: Book }): JSX.Element | null {
  const weeks = book.awards?.missingWeeks ?? [];
  if (weeks.length === 0) return null;
  return (
    <p class="otl-note">Not in this book, because they weren't read: weeks {weeks.join(", ")}.</p>
  );
}

export function BookView(props: { league: string; book: Book; done: boolean }): JSX.Element {
  const all = partsOf(props.league, props.book);
  const parts = all.filter((part) => part.body !== null);
  // While the season is still being read the list names every part, so that none of them moves
  // when one more comes in; what turns out empty goes at the end.
  const listed = props.done ? parts : all;
  return (
    <div class="oty">
      <nav class="oty-list" aria-label="Parts of the book">
        <ol>
          {listed.map((part) => (
            <li key={part.id}>
              {part.body === null ? (
                <span>{part.title}</span>
              ) : (
                <a href={`#${part.id}`}>{part.title}</a>
              )}
            </li>
          ))}
        </ol>
      </nav>
      <div class="oty-book">
        <Do book={props.book} done={props.done} />
        <Missing book={props.book} />
        {parts.map((part) => (
          <section
            key={part.id}
            id={part.id}
            class={part.sheet ? "ots-card oty-part oty-sheet" : "ots-card oty-part"}
            aria-labelledby={`${part.id}-title`}
          >
            <h2 id={`${part.id}-title`}>{part.title}</h2>
            {part.body}
          </section>
        ))}
      </div>
    </div>
  );
}

/** What a tapped player's card asks the server with, as on the League pages. */
type Place = Pick<YearbookProps, "serverUrl" | "storage" | "fetch"> & { readonly token: string };

function Body(props: {
  readonly league: League | "none" | null;
  readonly state: State;
  readonly onRetry: () => void;
  readonly place: Place;
}): JSX.Element {
  const { league, state } = props;
  if (league === "none") {
    return (
      <Empty heading="No league yet" action={{ label: "Open your league", href: "../league/" }}>
        Choose your league on the League page first.
      </Empty>
    );
  }
  const { failed, book } = state;
  if (failed !== null) {
    if (failed.kind === "stale") {
      return (
        <Empty heading="No book yet" action={{ label: "Open your league", href: "../league/" }}>
          {failed.message}
        </Empty>
      );
    }
    const message = failed.kind === "problem" ? failed.message : "";
    return <Problem page what="your season" message={message} onRetry={props.onRetry} />;
  }
  if (league === null || book === null) {
    return <Loading shape="card">Reading your season…</Loading>;
  }
  return (
    <PlayerOpener {...props.place} platform={league.platform}>
      <PicturesFrom platform={league.platform}>
        <BookView league={league.name} book={book} done={state.done} />
      </PicturesFrom>
    </PlayerOpener>
  );
}

export function YearbookApp(props: YearbookProps): JSX.Element {
  const { serverUrl, storage, fetch } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [attempt, setAttempt] = useState(0);
  const league = useLeague(props, token);
  const read =
    league === null || league === "none"
      ? null
      : {
          serverUrl,
          fetch,
          token,
          platform: league.platform,
          leagueId: league.leagueId,
          username: league.username,
        };
  const state = useBook(read, attempt);
  const needsKey = state.failed?.kind === "needs-key";
  const signedOut = useSignedOut(token, needsKey, league !== "none");
  if (signedOut) {
    const useKey = (key: string): void => {
      saveRemembered(storage, { ...loadRemembered(storage), token: key });
      setToken(key);
    };
    const wrong = state.failed?.kind === "needs-key" && state.failed.wrongKey;
    return <SignInPage page="yearbook" wrongKey={wrong} onKey={useKey} />;
  }
  return (
    <div class="ots-frame oty-frame">
      <PageHeader page={null} title="Yearbook" help="yearbook" back />
      <div class="ots-page">
        <Body
          league={league}
          state={state}
          onRetry={() => setAttempt((n) => n + 1)}
          place={{ serverUrl, storage, fetch, token }}
        />
      </div>
      <SiteFooter />
    </div>
  );
}
