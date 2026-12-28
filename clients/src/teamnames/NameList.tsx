/** Ten names at a time: tap one to copy it, the star keeps it on this device. */
import type { JSX } from "preact";

import { page, SHOWN, tooLong } from "./ideas";

export interface Shelf {
  readonly kept: readonly string[];
  readonly onKeep: (name: string) => void;
  readonly onCopy: (name: string) => void;
}

export function Name({
  name,
  shelf,
}: {
  readonly name: string;
  readonly shelf: Shelf;
}): JSX.Element {
  const kept = shelf.kept.includes(name);
  const long = tooLong(name);
  return (
    <li class="otn-row">
      <button type="button" class="otn-copy" onClick={() => shelf.onCopy(name)}>
        <span class="otn-name">{name}</span>
        {long === null ? null : <span class="otn-long">{long}</span>}
      </button>
      <button
        type="button"
        class="otn-star"
        aria-pressed={kept}
        aria-label={`Keep ${name}`}
        onClick={() => shelf.onKeep(name)}
      >
        {kept ? "★" : "☆"}
      </button>
    </li>
  );
}

export function NameList(props: {
  readonly names: readonly string[];
  readonly from: number;
  readonly onMore: (from: number) => void;
  readonly shelf: Shelf;
}): JSX.Element {
  const { names, from, shelf } = props;
  return (
    <>
      <ul class="otn-list">
        {page(names, from).map((name) => (
          <Name key={name} name={name} shelf={shelf} />
        ))}
      </ul>
      {names.length > SHOWN ? (
        <button
          type="button"
          class="ot-btn otn-more"
          onClick={() => props.onMore((from + SHOWN) % names.length)}
        >
          Show me others
        </button>
      ) : null}
    </>
  );
}
