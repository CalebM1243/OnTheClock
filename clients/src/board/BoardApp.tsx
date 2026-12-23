/**
 * The prep board page (`/app/board/`): every player in value tiers for a format, the
 * players the room drafts much earlier or later than our value, whose ADP is moving,
 * and the person's own tags and notes (which the live panel shows as badges).
 *
 * The format is chosen here as plain settings (scoring, lineup, league size): no league
 * link or name is asked for or sent.
 */
import type { JSX } from "preact";
import { useEffect, useMemo, useState } from "preact/hooks";

import type { BoardOut, BoardPlayer, NoteOut } from "../core/api.gen";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import {
  loadBoard,
  loadFormat,
  loadNotes,
  saveFormat,
  saveNote,
  type BoardFetch,
  type Format,
  type Result,
} from "./load";
import { NotesView } from "./NotesView";
import { GapsView, MoversView, TiersView, type NoteActions } from "./views";
import { PageHeader } from "../site/PageHeader";
import { SiteFooter } from "../ui/SiteNav";

export interface BoardAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: BoardFetch;
}

type View = "tiers" | "gaps" | "movers" | "notes";
const VIEWS: readonly { readonly id: View; readonly label: string }[] = [
  { id: "tiers", label: "Tiers" },
  { id: "gaps", label: "Sleepers & reaches" },
  { id: "movers", label: "ADP movers" },
  { id: "notes", label: "My notes" },
];

export function BoardApp(props: BoardAppProps): JSX.Element {
  const { serverUrl, storage, fetch } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [format, setFormat] = useState<Format>(() => loadFormat(storage));
  const [view, setView] = useState<View>("tiers");
  const [attempt, setAttempt] = useState(0);
  const [board, setBoard] = useState<Result<BoardOut> | null>(null);
  const notes = useNotes(props, token, attempt);

  useEffect(() => {
    let live = true;
    setBoard(null);
    void loadBoard(fetch, serverUrl, token, format).then((result) => {
      if (live) setBoard(result);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, format, attempt]);

  const useKey = (key: string): void => {
    saveRemembered(storage, { ...loadRemembered(storage), token: key });
    setToken(key);
  };
  const choose = (next: Format): void => {
    saveFormat(storage, next);
    setFormat(next);
  };
  return (
    <div class="ots-frame">
      <PageHeader page={"board"} title="prep board" />
      <FormatBar format={format} onChange={choose} />
      <div class="otl-platforms otb-views" role="group" aria-label="Board view">
        {VIEWS.map((v) => (
          <button
            key={v.id}
            type="button"
            aria-pressed={view === v.id}
            onClick={() => setView(v.id)}
          >
            {v.label}
          </button>
        ))}
      </div>
      <Body
        board={board}
        view={view}
        notes={notes}
        onKey={useKey}
        onRetry={() => setAttempt((n) => n + 1)}
      />
      <SiteFooter />
    </div>
  );
}

interface NotesState extends NoteActions {
  readonly problem: string;
}

/** The person's notes: read once per key, saved one at a time. A failed save keeps
 * what was there and says why. */
function useNotes(props: BoardAppProps, token: string, attempt: number): NotesState {
  const { serverUrl, fetch } = props;
  const [byId, setById] = useState<ReadonlyMap<string, NoteOut>>(new Map());
  const [problem, setProblem] = useState("");
  useEffect(() => {
    let live = true;
    void loadNotes(fetch, serverUrl, token).then((result) => {
      if (!live || result.kind !== "ok") return;
      setById(new Map(result.value.map((n) => [n.playerId, n])));
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, attempt]);
  const save: NoteActions["save"] = async (playerId, tag, note) => {
    const result = await saveNote(fetch, serverUrl, token, playerId, tag, note);
    if (result.kind !== "ok") {
      setProblem(result.kind === "problem" ? result.message : "Your access key is needed.");
      return false;
    }
    setProblem("");
    setById((old) => {
      const next = new Map(old);
      if (result.value === null) next.delete(playerId);
      else next.set(playerId, result.value);
      return next;
    });
    return true;
  };
  return { byId, save, problem };
}

const TEAM_SIZES = [8, 10, 12, 14, 16] as const;

function FormatBar(props: {
  readonly format: Format;
  readonly onChange: (format: Format) => void;
}): JSX.Element {
  const { format, onChange } = props;
  const set = (patch: Partial<Format>): void => onChange({ ...format, ...patch });
  return (
    <form class="otb-format" aria-label="League format" onSubmit={(e) => e.preventDefault()}>
      <label>
        Scoring
        <select
          value={format.scoring}
          onChange={(e) =>
            set({ scoring: (e.target as HTMLSelectElement).value as Format["scoring"] })
          }
        >
          <option value="ppr">PPR</option>
          <option value="half">Half PPR</option>
          <option value="std">Standard</option>
        </select>
      </label>
      <label>
        Lineup
        <select
          value={format.superflex ? "sf" : "1qb"}
          onChange={(e) => set({ superflex: (e.target as HTMLSelectElement).value === "sf" })}
        >
          <option value="1qb">One QB</option>
          <option value="sf">Superflex</option>
        </select>
      </label>
      <label>
        Teams
        <select
          value={String(format.teams)}
          onChange={(e) => set({ teams: Number((e.target as HTMLSelectElement).value) })}
        >
          {(TEAM_SIZES as readonly number[])
            .concat(
              TEAM_SIZES.includes(format.teams as (typeof TEAM_SIZES)[number])
                ? []
                : [format.teams],
            )
            .map((n) => (
              <option key={n} value={String(n)}>
                {n}
              </option>
            ))}
        </select>
      </label>
      <label>
        Passing TD
        <select
          value={String(format.passTd)}
          onChange={(e) => set({ passTd: (e.target as HTMLSelectElement).value === "6" ? 6 : 4 })}
        >
          <option value="4">4 points</option>
          <option value="6">6 points</option>
        </select>
      </label>
    </form>
  );
}

function Body(props: {
  readonly board: Result<BoardOut> | null;
  readonly view: View;
  readonly notes: NotesState;
  readonly onKey: (key: string) => void;
  readonly onRetry: () => void;
}): JSX.Element {
  const { board, notes } = props;
  if (board === null)
    return (
      <p class="ots-status" role="status">
        Building your board…
      </p>
    );
  if (board.kind === "needs-key") return <KeyForm wrongKey={board.wrongKey} onKey={props.onKey} />;
  if (board.kind === "problem")
    return (
      <div class="ots-status">
        <p class="otd-problem" role="alert">
          {board.message}
        </p>
        <button type="button" onClick={props.onRetry}>
          Try again
        </button>
      </div>
    );
  return (
    <>
      <About board={board.value} />
      {notes.problem !== "" && (
        <p class="otd-problem" role="alert">
          {notes.problem}
        </p>
      )}
      <Chosen board={board.value} view={props.view} notes={notes} />
    </>
  );
}

function Chosen(props: {
  readonly board: BoardOut;
  readonly view: View;
  readonly notes: NoteActions;
}): JSX.Element {
  const { board, view, notes } = props;
  const byId = useMemo(
    () => new Map<string, BoardPlayer>(board.players.map((p) => [p.playerId, p])),
    [board],
  );
  switch (view) {
    case "tiers":
      return <TiersView board={board} notes={notes} />;
    case "gaps":
      return <GapsView board={board} notes={notes} />;
    case "movers":
      return <MoversView board={board} notes={notes} />;
    case "notes":
      return <NotesView board={board} players={byId} notes={notes} />;
  }
}

/** One line on where the numbers come from, so nobody mistakes them for magic. */
function About(props: { readonly board: BoardOut }): JSX.Element {
  const { board } = props;
  const season = board.standsInFor
    ? `${board.season ?? "last"} season projections, standing in ${
        board.unread
          ? `because ${board.standsInFor}'s could not be read`
          : `until ${board.standsInFor}'s are out`
      }`
    : `${board.season ?? "This"} season projections`;
  return (
    <p class="otb-about">
      {season}
      {board.source ? ` (${board.source})` : ""}, valued for your format the way the live advice
      does it{board.researchUsed ? ", with our research applied" : ""}. ADP is Sleeper's list for
      the format.
    </p>
  );
}

function KeyForm(props: {
  readonly wrongKey: boolean;
  readonly onKey: (key: string) => void;
}): JSX.Element {
  const [value, setValue] = useState("");
  return (
    <form
      class="otd-setup"
      onSubmit={(event) => {
        event.preventDefault();
        const key = value.trim();
        if (key !== "") props.onKey(key);
      }}
    >
      <p>
        The prep board is open to invited users. <a href="../">Sign in on the draft panel</a>, or
        enter your access key.
      </p>
      <label>
        Access key
        <input
          type="password"
          autocomplete="off"
          maxLength={512}
          value={value}
          onInput={(event) => setValue((event.target as HTMLInputElement).value)}
        />
      </label>
      {props.wrongKey && (
        <p class="otd-problem" role="alert">
          That key didn't work. Check you copied all of it (it starts with otc_), or ask the person
          who invited you for a new one.
        </p>
      )}
      <button type="submit">Show my board</button>
    </form>
  );
}
