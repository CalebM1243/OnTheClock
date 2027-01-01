import type { ComponentChildren, JSX } from "preact";

import { Icon, type IconName } from "../site/Icon";

/** One row of a list: an icon, what it is, one line about it, and its number when it has one. */
export function PageRow(props: {
  readonly icon: IconName;
  readonly name: string;
  readonly about: string;
  readonly href?: string;
  readonly onClick?: () => void;
  readonly figure?: ComponentChildren;
}): JSX.Element {
  const inside = (
    <>
      <span class="otl-menu-tile">
        <Icon name={props.icon} size={22} />
      </span>
      <span class="otl-menu-text">
        <strong>{props.name}</strong> <span>{props.about}</span>
      </span>{" "}
      {props.figure}
      <span class="otl-menu-go">
        <Icon name="chevron-right" />
      </span>
    </>
  );
  return (
    <li>
      {props.href === undefined ? (
        <button type="button" onClick={props.onClick}>
          {inside}
        </button>
      ) : (
        <a href={props.href}>{inside}</a>
      )}
    </li>
  );
}
