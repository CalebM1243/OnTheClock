/** The person's own tagged players: "My list" in their order, then Avoid and the untagged. */
import type { JSX } from "preact";
import { useContext, useState } from "preact/hooks";

import type { BoardOut, BoardPlayer, NoteOut } from "../core/api.gen";
import { StarShape } from "../ui/tags";
import { NotesFile } from "./NotesFile";
import { TAG_LABEL, type Tag } from "./model";
import { LIST_TAGS } from "../core/my-list";
import { MyListGroup } from "./MyListGroup";
import { SinceCard } from "./SinceLooked";
import { newsOf, SinceContext } from "./use-since";
import { HurtTargetsNotice, PlayerRow, RookiesContext, type NoteActions } from "./views";

export { SINCE_CSS } from "./SinceLooked";

export function NotesView(props: {
  readonly board: BoardOut;
  readonly players: ReadonlyMap<string, BoardPlayer>;
  readonly notes: NoteActions;
}): JSX.Element {
  const { board, players, notes } = props;
  const rookies = useContext(RookiesContext);
  const since = useContext(SinceContext);
  // Over the list only when the view opens with something to tell: nothing moves later.
  const [newsFirst] = useState(newsOf(since) > 0);
  const changes = since !== null && <SinceCard since={since} listed />;
  // A star taken off stays in place until that is saved, so a failure is seen on it.
  const noted = [...(notes.saved ?? notes.byId).values()];
  if (noted.length === 0 && notes.readFailed)
    return (
      <section class="ots-card otb-section" data-plain="true" aria-labelledby="otb-mine-title">
        <h2 id="otb-mine-title">My list</h2>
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
        <h2 id="otb-mine-title">My list</h2>
        {newsOf(since) > 0 && changes}
        <Nothing />
        <p>Have a notes file from before? Load it here.</p>
        <NotesFile board={board} notes={notes} />
      </section>
    );
  const groups: { tag: Tag | null; label: string }[] = [
    { tag: "avoid", label: TAG_LABEL.avoid },
    { tag: null, label: "Notes without a tag" },
  ];
  const offBoard = noted.filter((n) => !players.has(n.playerId)).length;
  return (
    <section class="ots-card otb-section" data-plain="true" aria-labelledby="otb-mine-title">
      <h2 id="otb-mine-title" class={titleClass(noted, players)}>
        My list
      </h2>
      <HurtTargetsNotice board={board} notes={notes} />
      {newsFirst && changes}
      <Mine board={board} notes={notes} noted={noted} players={players} />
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
      {!newsFirst && changes}
      {/* After the list: it is what people come for, and these are used now and then. */}
      <NotesFile board={board} notes={notes} />
    </section>
  );
}

/** With listed players the list's own heading says "My list", so this one is only heard. */
function titleClass(noted: readonly NoteOut[], players: ReadonlyMap<string, BoardPlayer>) {
  const listed = (n: NoteOut): boolean =>
    n.tag !== null && LIST_TAGS.includes(n.tag) && players.has(n.playerId);
  return noted.some(listed) ? "ot-sr" : undefined;
}

/** What stands where the list will be: the one thing to press, then what else there is. */
function Nothing(): JSX.Element {
  return (
    <div class="otb-nothing">
      <span class="otb-nothing-star" aria-hidden="true">
        <StarShape />
      </span>
      <p>
        <strong>Nothing tagged yet.</strong> Press the star beside a player to put them on My list.
      </p>
      <p>
        <a href="/app/this-or-that/">Make your list</a>
      </p>
      <p class="otb-empty">
        To tag them Avoid, My bargain or Watch, or add a line of your own, tap the player and choose
        Write a note. The draft panel shows your tags next to its picks.
      </p>
    </div>
  );
}

/** "My list": everyone with one of the list's tags, in the person's order. */
function Mine(props: {
  readonly board: BoardOut;
  readonly notes: NoteActions;
  readonly noted: readonly NoteOut[];
  readonly players: ReadonlyMap<string, BoardPlayer>;
}): JSX.Element | null {
  const listed = props.noted.filter((n) => n.tag !== null && LIST_TAGS.includes(n.tag));
  const rows = listed.flatMap((n) => props.players.get(n.playerId) ?? []);
  if (rows.length === 0) return null;
  return (
    <MyListGroup
      board={props.board}
      notes={props.notes}
      rows={rows}
      listed={listed.map((n) => n.playerId)}
    />
  );
}
