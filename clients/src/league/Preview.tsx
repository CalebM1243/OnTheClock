/**
 * This week's matchup in words, before it is played (issue #2201): a headline, a few facts,
 * both sides position by position and the league's other games. "Copy" and "Share" carry only
 * what the other manager may read.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { MatchupOut, PreviewOut } from "../core/api.gen";
import { Icon } from "../site/Icon";
import { showDialog, useOverPage } from "../site/over-page";
import { ProblemRow } from "../site/Problem";
import type { PreviewData } from "../share/preview-card";
import { ShareButton } from "../share/ShareButton";
import { loadBoth } from "./both-load";
import { Freshness, useLiveRead } from "./keep-current";
import { Loading } from "./Loading";
import { chosenLeague } from "./load";
import { dayAndTime } from "./move-row";
import { loadPreview, type LoadedPreview } from "./preview-load";
import { Left, leftData } from "./PreviewLeft";
import { Games as Rows, type PageMatchup, Positions, Teams, Watch } from "./PreviewMatchup";
import { PREVIEW_CSS } from "./preview.styles";
import type { TabProps } from "./types";

/** How many sentences stand open. */
const OPEN = 3;

export type PreviewProps = TabProps & {
  readonly leagueId: string;
  readonly from: HTMLElement | null;
  readonly onClose: () => void;
  /** This week's own numbers for the same game, when the page has current ones. */
  readonly page?: PageMatchup | undefined;
};

/** The text a leaguemate is sent: the headline and the facts, nothing about my plans. */
export function copiedText(preview: PreviewData): string {
  return [`Week ${preview.week}: ${preview.headline}`, ...preview.sentences].join("\n");
}

const game = (at: { away: string; home: string; kickoff: string }): string =>
  `${dayAndTime(at.kickoff)}, ${at.away} at ${at.home}`;

function Games({ preview }: { readonly preview: PreviewOut }): JSX.Element | null {
  const { first, last } = preview;
  if (first === null || last === null) return null;
  return (
    <p class="otl-note">
      {first.home === last.home
        ? `It is all in one game: ${game(first)}.`
        : `It starts ${game(first)}, and ends ${game(last)}.`}
    </p>
  );
}

/** The words: the first three open, the rest under "More". The sentence with the chance to
 * win is left to the bar above (the copied text keeps it). */
function Words(props: { readonly sentences: readonly string[] }): JSX.Element {
  const items = (list: readonly string[]): JSX.Element => (
    <ul class="otl-pre-facts">
      {list.map((sentence) => (
        <li key={sentence}>{sentence}</li>
      ))}
    </ul>
  );
  const rest = props.sentences.slice(OPEN);
  return (
    <>
      {items(props.sentences.slice(0, OPEN))}
      {rest.length > 0 && (
        <details class="otl-pre-more">
          <summary>More</summary>
          {items(rest)}
        </details>
      )}
    </>
  );
}

/** The other games: rows of teams where the page lists the same ones, else the sentences. */
function Around(props: {
  readonly preview: PreviewOut;
  readonly page: PageMatchup | undefined;
}): JSX.Element | null {
  const { others } = props.preview;
  if (others.length === 0) return null;
  const games = props.page?.others ?? [];
  return (
    <>
      <h3>Around the league</h3>
      {games.length === others.length ? (
        <Rows games={games} />
      ) : (
        <ul class="otl-pre-facts">
          {others.map((other) => (
            <li key={other}>{other}</li>
          ))}
        </ul>
      )}
    </>
  );
}

function Notes(props: {
  readonly preview: PreviewOut;
  readonly onOpen: (tab: string) => void;
}): JSX.Element {
  const { preview, onOpen } = props;
  return (
    <>
      <Games preview={preview} />
      <p class="otl-note">
        With the lineups as set
        {preview.started ? ` ${dayAndTime(preview.madeAt)}` : ""}.
        {preview.late ? " Made after the first kickoff." : ""}
      </p>
      {preview.state === "over" && (
        <p>
          <button type="button" class="otl-pre-go" onClick={() => onOpen("week-recap")}>
            The games are done: read the week recap →
          </button>
        </p>
      )}
      {preview.swapOpen && preview.state !== "over" && (
        <p>
          <button type="button" class="otl-pre-go" onClick={() => onOpen("lineup")}>
            Your Lineup page has a change to make →
          </button>
        </p>
      )}
    </>
  );
}

function Send({ data }: { readonly data: PreviewData }): JSX.Element {
  const [said, setSaid] = useState("");
  const copy = (): void => {
    const clipboard = navigator.clipboard;
    if (clipboard === undefined) return void setSaid("Copying isn't allowed here.");
    clipboard.writeText(copiedText(data)).then(
      () => setSaid("Copied."),
      () => setSaid("Copying didn't work. Try again."),
    );
  };
  return (
    <div class="otl-pre-send">
      <button type="button" class="ot-btn" onClick={copy}>
        Copy
      </button>
      <ShareButton
        load={() => import("../share/sheets").then((m) => m.PreviewShareSheet)}
        sheet={{ data }}
      />
      <span role="status">{said}</span>
    </div>
  );
}

interface BodyProps {
  readonly preview: PreviewOut;
  readonly onOpen: (tab: string) => void;
  readonly page?: PageMatchup | undefined;
  /** Both lineups, once read; without them there is nobody to watch. */
  readonly both?: MatchupOut | null;
}

/** After the first kickoff: what is left to play leads, the morning's words are folded. */
function Underway(props: BodyProps): JSX.Element {
  const { preview, onOpen, page, both = null } = props;
  const chance = page?.chance ?? preview.chance ?? null;
  const said = typeof preview.chance === "number" && preview.positions.length > 0;
  return (
    <>
      <Left preview={preview} page={page} chance={chance} both={both} />
      <Watch both={both} them={preview.them} />
      <details class="otl-pre-more">
        <summary>Said before kickoff</summary>
        <h3>{preview.headline}</h3>
        <Words sentences={preview.sentences.slice(said ? 1 : 0)} />
      </details>
      <Notes preview={preview} onOpen={onOpen} />
      <Send data={leftData(preview, page, both)} />
      <Around preview={preview} page={page} />
    </>
  );
}

/** Before the first kickoff, and for a finished week. */
function Ahead(props: BodyProps): JSX.Element {
  const { preview, onOpen, page, both = null } = props;
  const over = preview.state === "over";
  // A finished week keeps its words as they were; before that the bar holds the one chance.
  const chance = over ? null : (page?.chance ?? preview.chance ?? null);
  // The server writes the chance's sentence first, when there is a chance.
  const said = !over && typeof preview.chance === "number" && preview.positions.length > 0;
  return (
    <>
      <Teams preview={preview} page={page} chance={chance} />
      <Positions preview={preview} />
      <Watch both={both} them={preview.them} />
      <h3>{preview.headline}</h3>
      <Words sentences={preview.sentences.slice(said ? 1 : 0)} />
      <Notes preview={preview} onOpen={onOpen} />
      <Send data={preview} />
      <Around preview={preview} page={page} />
    </>
  );
}

const underway = (preview: PreviewOut, page: PageMatchup | undefined): boolean =>
  preview.state !== "over" && preview.them !== null && (page?.started ?? preview.started);

export function PreviewBody(props: BodyProps): JSX.Element {
  const { preview } = props;
  if (preview.state === "none") return <p class="ots-status">{preview.headline}.</p>;
  const page = props.page?.week === preview.week ? props.page : undefined;
  const both = props.both?.week === preview.week ? props.both : null;
  const Body = underway(preview, page) ? Underway : Ahead;
  return <Body {...props} page={page} both={both} />;
}

/** Both lineups of the game, for the players to watch. `null` until read, or when it can't be. */
function useBoth(props: PreviewProps, username: string | null): MatchupOut | null {
  const { fetch, serverUrl, token, platform, leagueId } = props;
  const [both, setBoth] = useState<MatchupOut | null>(null);
  useEffect(() => {
    let live = true;
    void loadBoth(fetch, serverUrl, token, platform, leagueId, username).then((answer) => {
      if (live && answer.kind === "ok") setBoth(answer.both);
    });
    return () => {
      live = false;
    };
  }, [serverUrl, token, platform, leagueId, username]);
  return both;
}

function Read(props: PreviewProps & { readonly onOpen: (tab: string) => void }): JSX.Element {
  const { fetch, serverUrl, token, platform, leagueId, storage, now } = props;
  const username = chosenLeague(storage, platform)?.username ?? null;
  const read = useLiveRead<LoadedPreview>({
    key: [serverUrl, token, platform, leagueId, username ?? ""].join("\u0000"),
    read: () => loadPreview(fetch, serverUrl, token, platform, leagueId, username),
    now,
    pace: () => null,
  });
  const both = useBoth(props, username);
  const answer = read.loaded;
  if (answer === null) return <Loading>Writing the preview…</Loading>;
  if (answer.kind !== "ok") {
    const message = "message" in answer ? answer.message : undefined;
    return <ProblemRow part="This week" message={message} onRetry={read.refresh} />;
  }
  return (
    <>
      <Freshness read={read} what="a newer preview" />
      <PreviewBody preview={answer.preview} onOpen={props.onOpen} page={props.page} both={both} />
    </>
  );
}

export function PreviewSheet(props: PreviewProps): JSX.Element {
  const { box, close } = useOverPage({
    tabHistory: props.tabHistory,
    from: props.from,
    onClose: props.onClose,
    show: (dialog) => {
      showDialog(dialog);
      dialog?.focus({ preventScroll: true });
    },
  });
  return (
    <dialog
      ref={box}
      class="otl-pre"
      tabIndex={-1}
      aria-labelledby="otl-pre-title"
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
      onClick={(e) => {
        if (e.target === box.current) close(); // the page around it
      }}
    >
      <style>{PREVIEW_CSS}</style>
      <div class="otl-pre-head">
        <h2 id="otl-pre-title">
          {props.page?.started === true ? "Who is still to play" : "This week's preview"}
        </h2>
        <button type="button" class="otl-pre-close" aria-label="Close" onClick={() => close()}>
          <Icon name="x" />
        </button>
      </div>
      <div class="otl-pre-body">
        <Read {...props} onOpen={(tab) => close(() => props.onOpenTab?.(tab))} />
      </div>
    </dialog>
  );
}
