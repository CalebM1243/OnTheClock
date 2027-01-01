/** The pages of More as small tiles (issue #2536): icon, name, and your own figure where
 * there is one. A tile is as tall with its figure as without, so nothing moves when the
 * figures arrive. */
import type { JSX } from "preact";

import { Icon, type IconName } from "../site/Icon";
import { splitLine } from "./more-facts";

export interface MoreEntry {
  /** The tab's id, and the address it is pinned by. */
  readonly id: string;
  readonly label: string;
  readonly about: string;
  readonly icon: IconName;
  readonly line: string | null | undefined;
}

export interface TileActions {
  readonly onPick: (id: string) => void;
  /** As a finger or the keyboard lands on it. */
  readonly onSoon: (id: string) => void;
  /** Editing: a tap pins or unpins in place of opening. */
  readonly editing: boolean;
  readonly pinned: (id: string) => boolean;
  readonly onPin: (id: string) => void;
}

/** What a button is called and does: opening its page, or while editing, pinning it. */
export function pressProps(
  entry: MoreEntry,
  actions: TileActions,
): JSX.IntrinsicElements["button"] {
  if (actions.editing) {
    const pinned = actions.pinned(entry.id);
    return {
      "aria-label": `${entry.label}, ${pinned ? "pinned" : "not pinned"}`,
      "aria-pressed": pinned,
      onClick: () => actions.onPin(entry.id),
    };
  }
  return {
    "aria-label": entry.label,
    "aria-describedby": `otl-about-${entry.id}`,
    onClick: () => actions.onPick(entry.id),
    onPointerDown: () => actions.onSoon(entry.id),
    onFocus: () => actions.onSoon(entry.id),
  };
}

function Tile(props: {
  readonly entry: MoreEntry;
  readonly actions: TileActions;
  readonly fresh: boolean;
}): JSX.Element {
  const { entry, actions, fresh } = props;
  const about = `otl-about-${entry.id}`;
  const figure = entry.line ? splitLine(entry.line)?.figure : undefined;
  const inside = (
    <>
      <span class="otl-tile-icon">
        <Icon name={actions.editing && actions.pinned(entry.id) ? "check" : entry.icon} size={20} />
      </span>
      <span class="otl-tile-words">
        <strong>{entry.label}</strong>
        {figure !== undefined && (
          <span class={`otl-menu-figure${fresh ? " otl-menu-new" : ""}`} aria-hidden="true">
            {figure}
          </span>
        )}
        <span id={about} class="otl-sr">
          {entry.line ?? entry.about}
        </span>
      </span>
    </>
  );
  // A page beside League is a page of its own: a link, unless the tap would pin it.
  if (entry.id.startsWith("/app/") && !actions.editing) {
    return (
      <a class="otl-tile" href={entry.id} aria-label={entry.label} aria-describedby={about}>
        {inside}
      </a>
    );
  }
  return (
    <button type="button" class="otl-tile" {...pressProps(entry, actions)}>
      {inside}
    </button>
  );
}

export function TileGroup(props: {
  readonly title: string;
  readonly entries: readonly MoreEntry[];
  readonly actions: TileActions;
  readonly fresh: boolean;
  /** Editing "Yours": the pins can be put in order. */
  readonly onMove?: (id: string, by: -1 | 1) => void;
  /** A link after the pages. */
  readonly last?: JSX.Element | undefined;
}): JSX.Element | null {
  const { title, entries, actions, onMove } = props;
  if (entries.length === 0) return null;
  return (
    <div class="otl-menu-group">
      <h2>{title}</h2>
      <ul class="otl-tiles2">
        {entries.map((entry, at) => (
          <li key={entry.id}>
            <Tile entry={entry} actions={actions} fresh={props.fresh} />
            {onMove !== undefined && actions.editing && (
              <span class="otl-tile-move">
                <button
                  type="button"
                  aria-label={`Move ${entry.label} up`}
                  disabled={at === 0}
                  onClick={() => onMove(entry.id, -1)}
                >
                  Up
                </button>
                <button
                  type="button"
                  aria-label={`Move ${entry.label} down`}
                  disabled={at === entries.length - 1}
                  onClick={() => onMove(entry.id, 1)}
                >
                  Down
                </button>
              </span>
            )}
          </li>
        ))}
        {props.last !== undefined && <li>{props.last}</li>}
      </ul>
    </div>
  );
}
