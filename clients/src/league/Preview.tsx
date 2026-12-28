/**
 * This week's matchup in words, before it is played (issue #2201): a headline, a few facts,
 * both sides position by position and the league's other games. "Copy" and "Share" carry only
 * what the other manager may read.
 */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import type { PreviewOut } from "../core/api.gen";
import { Icon } from "../site/Icon";
import { showDialog, useOverPage } from "../site/over-page";
import { ProblemRow } from "../site/Problem";
import { ShareButton } from "../share/ShareButton";
import { Freshness, useLiveRead } from "./keep-current";
import { Loading } from "./Loading";
import { chosenLeague } from "./load";
import { dayAndTime } from "./move-row";
import { loadPreview, type LoadedPreview } from "./preview-load";
import { PREVIEW_CSS } from "./preview.styles";
import type { TabProps } from "./types";

export type PreviewProps = TabProps & {
  readonly leagueId: string;
  readonly from: HTMLElement | null;
  readonly onClose: () => void;
};

/** The text a leaguemate is sent: the headline and the facts, nothing about my plans. */
export function copiedText(preview: PreviewOut): string {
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

function Positions({ preview }: { readonly preview: PreviewOut }): JSX.Element | null {
  if (preview.positions.length === 0) return null;
  return (
    <table>
      <caption>Expected points by position</caption>
      <thead>
        <tr>
          <th scope="col">Position</th>
          <th scope="col">{preview.me}</th>
          <th scope="col">{preview.them}</th>
        </tr>
      </thead>
      <tbody>
        {preview.positions.map((row) => (
          <tr key={row.position}>
            <th scope="row">{row.position}</th>
            <td data-ahead={row.mine > row.theirs}>{row.mine.toFixed(1)}</td>
            <td data-ahead={row.theirs > row.mine}>{row.theirs.toFixed(1)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Send({ preview }: { readonly preview: PreviewOut }): JSX.Element {
  const [said, setSaid] = useState("");
  const copy = (): void => {
    const clipboard = navigator.clipboard;
    if (clipboard === undefined) return void setSaid("Copying isn't allowed here.");
    clipboard.writeText(copiedText(preview)).then(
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
        sheet={{ data: preview }}
      />
      <span role="status">{said}</span>
    </div>
  );
}

export function PreviewBody(props: {
  readonly preview: PreviewOut;
  readonly onOpen: (tab: string) => void;
}): JSX.Element {
  const { preview, onOpen } = props;
  if (preview.state === "none") return <p class="ots-status">{preview.headline}.</p>;
  return (
    <>
      <h3>{preview.headline}</h3>
      <ul class="otl-pre-facts">
        {preview.sentences.map((sentence) => (
          <li key={sentence}>{sentence}</li>
        ))}
      </ul>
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
      <Send preview={preview} />
      <Positions preview={preview} />
      {preview.others.length > 0 && (
        <>
          <h3>Around the league</h3>
          <ul class="otl-pre-facts">
            {preview.others.map((other) => (
              <li key={other}>{other}</li>
            ))}
          </ul>
        </>
      )}
    </>
  );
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
  const answer = read.loaded;
  if (answer === null) return <Loading>Writing the preview…</Loading>;
  if (answer.kind !== "ok") {
    const message = "message" in answer ? answer.message : undefined;
    return <ProblemRow part="This week" message={message} onRetry={read.refresh} />;
  }
  return (
    <>
      <Freshness read={read} what="a newer preview" />
      <PreviewBody preview={answer.preview} onOpen={props.onOpen} />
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
        <h2 id="otl-pre-title">This week's preview</h2>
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
