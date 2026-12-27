/** The person's own tagged players, grouped by tag, newest note first in each group. */
import type { JSX } from "preact";
import { useContext } from "preact/hooks";

import type { BoardOut, BoardPlayer } from "../core/api.gen";
import { NotesFile } from "./NotesFile";
import { TAG_LABEL, TAGS, type Tag } from "./model";
import { HurtTargetsNotice, PlayerRow, RookiesContext, type NoteActions } from "./views";

export function NotesView(props: {
  readonly board: BoardOut;
  readonly players: ReadonlyMap<string, BoardPlayer>;
  readonly notes: NoteActions;
}): JSX.Element {
  const { board, players, notes } = props;
  const rookies = useContext(RookiesContext);
  // A star taken off stays in place until that is saved, so a failure is seen on it.
  const noted = [...(notes.saved ?? notes.byId).values()];
  if (noted.length === 0 && notes.readFailed)
    return (
      <section class="ots-card otb-section" data-plain="true" aria-labelledby="otb-mine-title">
        <h2 id="otb-mine-title">My notes</h2>
        <p role="alert" class="otd-problem">
          Your notes couldn't be read just now, so this page can't show them. Reload in a moment.
          Nothing is lost.
        </p>
        <NotesFile board={board} notes={notes} />
      </section>
    );
  if (noted.length === 0)
    return (
      <section class="ots-card otb-section" data-plain="true" aria-labelledby="otb-mine-title">
        <h2 id="otb-mine-title">My notes</h2>
        <p>
          Nothing tagged yet. Press the star beside a player to put them on My list. To tag them
          Avoid, My bargain or Watch, or add a line of your own, tap the player and choose Write a
          note. The draft panel shows your tags next to its picks.
        </p>
        <p>Have a notes file from before? Load it here.</p>
        <NotesFile board={board} notes={notes} />
      </section>
    );
  const groups: { tag: Tag | null; label: string }[] = [
    ...TAGS.map((tag) => ({ tag, label: TAG_LABEL[tag] })),
    { tag: null, label: "Notes without a tag" },
  ];
  const offBoard = noted.filter((n) => !players.has(n.playerId)).length;
  return (
    <section class="ots-card otb-section" data-plain="true" aria-labelledby="otb-mine-title">
      <h2 id="otb-mine-title">My notes</h2>
      <NotesFile board={board} notes={notes} />
      <HurtTargetsNotice board={board} notes={notes} />
      {groups.map(({ tag, label }) => {
        const rows = noted
          .filter((n) => n.tag === tag)
          .map((n) => players.get(n.playerId))
          .filter((p): p is BoardPlayer => p !== undefined)
          .sort((a, b) => a.valueRank - b.valueRank);
        if (rows.length === 0) return null;
        return (
          <div key={label} class={`otb-group otb-tag-${tag ?? "none"}-group`}>
            <h3>
              {label} <span class="otb-tier-size">{rows.length}</span>
            </h3>
            <ol class="otb-rows">
              {rows.map((p) => (
                <PlayerRow key={p.playerId} player={p} board={board} notes={notes} />
              ))}
            </ol>
          </div>
        );
      })}
      {offBoard > 0 && (
        <p class="otb-empty">
          {offBoard} noted player{offBoard === 1 ? " is" : "s are"} not on this board (
          {rookies ? "not a rookie" : "too deep for this format"}). Their notes are kept.
        </p>
      )}
    </section>
  );
}
