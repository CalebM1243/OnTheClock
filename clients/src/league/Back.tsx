import type { JSX } from "preact";

import { Icon } from "../site/Icon";

/** The way back from a page to the one it was opened from: "‹ More", "‹ All leagues". With
 * `title` it is the page's title too on an upright phone, where the one above the tabs isn't
 * drawn: "‹ Playoff odds" (league/styles.ts). */
export function Back(props: {
  readonly to: string;
  readonly title?: string;
  readonly onBack: () => void;
}): JSX.Element {
  const { to, title } = props;
  return (
    <button
      type="button"
      class="ot-btn otl-back"
      aria-label={title === undefined ? `Back to ${to}` : `Back to ${to} from ${title}`}
      onClick={props.onBack}
    >
      <Icon name="chevron-left" />
      <span class={title === undefined ? undefined : "otl-back-to"}>{to}</span>
      {title !== undefined && <span class="otl-back-title">{title}</span>}
    </button>
  );
}
