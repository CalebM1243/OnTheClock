/**
 * Who is it? (issue #2880), at `/app/who-is-it/`: one player a day to guess from his
 * seasons, six tries. The result and the streak stay in this browser.
 */
import type { JSX, RefObject } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { Puzzle, PuzzlePlayer } from "../core/api.gen";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import type { LeagueFetch } from "../league/load";
import { focusHeading, useHeadingOnNew } from "../site/AgainButton";
import { PageHeader } from "../site/PageHeader";
import { Locked, SignInPage, useSignedOut } from "../site/SignInGate";
import { Skeleton } from "../site/Skeleton";
import { PlayerPic } from "../ui/PlayerPic";
import { SiteFooter } from "../ui/SiteNav";
import { clues, compare, matching, shareText, span, tally, words, type Clue } from "./game";
import { loadPuzzle, type Read } from "./load";
import { loadGames, over, saveGames, TRIES, type Game, type Games } from "./today";

export interface WhoIsItAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: LeagueFetch;
  /** Which earlier day to practice on; the tests choose it. */
  readonly pick?: (today: number) => number;
  readonly copy?: (text: string) => Promise<void>;
}

const anyEarlier = (today: number): number => 1 + Math.floor(Math.random() * (today - 1));

export function WhoIsItApp(props: WhoIsItAppProps): JSX.Element {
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
    return <SignInPage page="who-is-it" wrongKey={locked === true} onKey={useKey} />;
  }
  return (
    <div class="ots-frame">
      <PageHeader
        page={null}
        heading="Who is it?"
        help="whoisit"
        line="One great fantasy player a day. Six guesses."
      />
      <div class="ots-page">
        <Today {...props} token={token} onLock={setLocked} />
      </div>
      <SiteFooter />
    </div>
  );
}

function Today(
  props: WhoIsItAppProps & { readonly token: string; readonly onLock: (wrong: boolean) => void },
): JSX.Element {
  const { fetch, serverUrl, token, storage, pick = anyEarlier } = props;
  /** `null`: today's. */
  const [day, setDay] = useState<number | null>(null);
  const [read, setRead] = useState<Read | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [games, setGames] = useState<Games>(() => loadGames(storage));
  /** A practice game: it is not kept and doesn't count. */
  const [practice, setPractice] = useState<Game>({ guesses: [], won: false });
  useEffect(() => {
    let live = true;
    setRead(null);
    void loadPuzzle(fetch, serverUrl, token, day).then((found) => {
      if (live) setRead(found);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, day, attempt]);
  const result = useRef<HTMLHeadingElement>(null);
  const shownGame = read?.kind !== "ok" ? undefined : gameOf(read.puzzle, games, practice);
  // The last guess takes the box it was made in away: the keyboard goes on to the result.
  useHeadingOnNew(shownGame && over(shownGame), result);
  if (read === null) return <Skeleton shape="rows" />;
  if (read.kind === "needs-key") {
    return <Locked wrongKey={read.wrongKey} onLock={props.onLock} />;
  }
  if (read.kind === "problem") {
    return (
      <section class="ots-card">
        <p role="alert">{read.message}</p>
        <button type="button" class="ot-btn" onClick={() => setAttempt(attempt + 1)}>
          Try again
        </button>
      </section>
    );
  }
  const { puzzle } = read;
  const counts = puzzle.day === puzzle.today;
  const game = gameOf(puzzle, games, practice);
  const guess = (player: PuzzlePlayer): void => {
    const next: Game = {
      guesses: [...game.guesses, player.playerId],
      won: player.playerId === puzzle.answer.playerId,
    };
    if (!counts) {
      setPractice(next);
      return;
    }
    // Read again: another tab may have played since this one opened.
    const kept = { ...loadGames(storage), ...games, [String(puzzle.day)]: next };
    saveGames(storage, kept);
    setGames(kept);
  };
  const earlier = (next: number | null): void => {
    setPractice({ guesses: [], won: false });
    setDay(next);
    focusHeading();
  };
  return (
    <>
      {!counts && (
        <p class="otwi-note">
          Practice on an earlier day. It doesn't count.{" "}
          <button type="button" class="ot-btn" data-kind="quiet" onClick={() => earlier(null)}>
            Back to today's
          </button>
        </p>
      )}
      <Board puzzle={puzzle} game={game} onGuess={guess} />
      {over(game) && (
        <End {...props} title={result} puzzle={puzzle} game={game} games={counts ? games : null} />
      )}
      {puzzle.today > 1 && (over(game) || !counts) && (
        <button type="button" class="ot-btn" onClick={() => earlier(pick(puzzle.today))}>
          {counts ? "Practice on an earlier one" : "Another earlier one"}
        </button>
      )}
    </>
  );
}

/** The game on screen: today's as kept, or a practice one. */
function gameOf(puzzle: Puzzle, games: Games, practice: Game): Game {
  if (puzzle.day !== puzzle.today) return practice;
  return games[String(puzzle.day)] ?? { guesses: [], won: false };
}

function ClueLine({ clue }: { readonly clue: Clue }): JSX.Element {
  if (clue.kind === "text") return <li>{clue.text}</li>;
  const most = Math.max(1, ...clue.seasons.map((s) => s.points));
  return (
    <li>
      His other seasons, in points:
      <ul class="otwi-bars">
        {clue.seasons.map((s) => (
          <li key={s.year}>
            <span>{s.year}</span>
            <i aria-hidden="true" style={{ width: `${(Math.max(0, s.points) / most) * 100}%` }} />
            <span>{Math.round(s.points)}</span>
          </li>
        ))}
      </ul>
    </li>
  );
}

function Guessed(props: {
  readonly guess: PuzzlePlayer;
  readonly answer: PuzzlePlayer;
}): JSX.Element {
  const { guess, answer } = props;
  const right = guess.playerId === answer.playerId;
  return (
    <li class="otwi-guess">
      <strong>{guess.name}</strong>
      {right ? (
        <span class="otwi-square" data-yes="true">
          That's him
        </span>
      ) : (
        <span class="otwi-squares">
          {words(compare(guess, answer)).map(([text, yes]) => (
            <span key={text} class="otwi-square" data-yes={yes}>
              {text}
            </span>
          ))}
        </span>
      )}
    </li>
  );
}

function Board(props: {
  readonly puzzle: Puzzle;
  readonly game: Game;
  readonly onGuess: (player: PuzzlePlayer) => void;
}): JSX.Element {
  const { puzzle, game, onGuess } = props;
  const { answer, players } = puzzle;
  const byId = new Map(players.map((p) => [p.playerId, p]));
  const guessed = game.guesses.flatMap((id) => byId.get(id) ?? []);
  const wrong = guessed.filter((p) => p.playerId !== answer.playerId).length;
  const left = TRIES - game.guesses.length;
  return (
    <section class="ots-card">
      <h2>His best season</h2>
      <p class="otwi-line">
        {answer.position}. {answer.line}.
      </p>
      <ul class="otwi-clues" aria-live="polite">
        {clues(answer, wrong).map((clue, at) => (
          <ClueLine key={at} clue={clue} />
        ))}
      </ul>
      <ol class="otwi-guesses" aria-label="Your guesses">
        {guessed.map((p) => (
          <Guessed key={p.playerId} guess={p} answer={answer} />
        ))}
      </ol>
      {!over(game) && (
        <Guess players={players} taken={game.guesses} left={left} onGuess={onGuess} />
      )}
    </section>
  );
}

function Guess(props: {
  readonly players: readonly PuzzlePlayer[];
  readonly taken: readonly string[];
  readonly left: number;
  readonly onGuess: (player: PuzzlePlayer) => void;
}): JSX.Element {
  const [typed, setTyped] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const found = matching(props.players, typed, props.taken);
  const choose = (player: PuzzlePlayer): void => {
    setTyped("");
    props.onGuess(player);
  };
  return (
    <form
      class="otwi-form"
      onSubmit={(e) => {
        e.preventDefault();
        if (found[0] !== undefined) choose(found[0]);
      }}
    >
      <label>
        {props.left === 1 ? "Last guess" : `${props.left} guesses left`}
        <input
          ref={input}
          type="search"
          value={typed}
          placeholder="Type a name"
          autocomplete="off"
          onInput={(e) => setTyped(e.currentTarget.value)}
        />
      </label>
      {typed.trim().length >= 2 && found.length === 0 && (
        <p class="otwi-note" role="status">
          No player by that name is in the game.
        </p>
      )}
      <ul class="otwi-found">
        {found.map((p) => (
          <li key={p.playerId}>
            <button
              type="button"
              class="ot-btn"
              onClick={(e) => {
                // From the keyboard the list goes away under the focus. A tap is left
                // alone: the phone's keyboard would cover the new clue.
                if (e.detail === 0) input.current?.focus();
                choose(p);
              }}
            >
              <span>{p.name}</span>
              <span class="otwi-note">
                {p.position} · {span(p.years)}
              </span>
            </button>
          </li>
        ))}
      </ul>
    </form>
  );
}

function End(
  props: WhoIsItAppProps & {
    readonly puzzle: Puzzle;
    readonly game: Game;
    /** `null` for a practice game. */
    readonly games: Games | null;
    readonly title: RefObject<HTMLHeadingElement | null>;
  },
): JSX.Element {
  const { puzzle, game, games } = props;
  const { answer } = puzzle;
  const [said, setSaid] = useState("");
  const guesses = game.guesses.flatMap((id) => puzzle.players.find((p) => p.playerId === id) ?? []);
  const copy = props.copy ?? ((text: string) => navigator.clipboard.writeText(text));
  const share = (): void => {
    void Promise.resolve()
      .then(() => copy(shareText(puzzle.date, guesses, answer)))
      .then(
        () => setSaid("Copied. Paste it where you like."),
        () => setSaid("This browser didn't let it be copied."),
      );
  };
  const shown = {
    playerId: answer.playerId,
    name: answer.name,
    position: answer.position,
    team: answer.bestClub,
  };
  return (
    <section class="ots-card" aria-label="Result">
      <h2 aria-live="polite" ref={props.title}>
        {game.won ? `Got him in ${game.guesses.length} of ${TRIES}` : "Not this time"}
      </h2>
      <div class="otwi-who">
        <PlayerPic player={shown} source="sleeper" size="l" />
        <a href={`/app/seasons/?player=${answer.playerId}`}>{answer.name}</a>
      </div>
      {games !== null && (
        <>
          <Results games={games} today={puzzle.today} />
          <button type="button" class="ot-btn" data-kind="primary" onClick={share}>
            Share
          </button>
          <p class="otwi-note" role="status">
            {said}
          </p>
          <p class="otwi-note">Next one at midnight, Central time.</p>
        </>
      )}
    </section>
  );
}

function Results(props: { readonly games: Games; readonly today: number }): JSX.Element {
  const found = tally(props.games, props.today);
  const most = Math.max(1, ...found.spread);
  return (
    <>
      <p class="otwi-tally">
        <b>{found.streak}</b> in a row · <b>{found.won}</b> of {found.played} solved
      </p>
      <ul class="otwi-bars" aria-label="Guesses it took">
        {found.spread.map((count, at) => (
          <li key={at}>
            <span>
              {at + 1}
              <span class="ot-sr"> {at === 0 ? "guess" : "guesses"}</span>
            </span>
            <i aria-hidden="true" style={{ width: `${(count / most) * 100}%` }} />
            <span>{count}</span>
          </li>
        ))}
      </ul>
    </>
  );
}
