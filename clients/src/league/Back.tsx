import type { JSX } from "preact";

import { Icon } from "../site/Icon";

/** The way back from a page to the one it was opened from: "‹ More", "‹ All leagues". */
export function Back(props: { readonly to: string; readonly onBack: () => void }): JSX.Element {
  return (
    <button
      type="button"
      class="ot-btn otl-back"
      aria-label={`Back to ${props.to}`}
      onClick={props.onBack}
    >
      <Icon name="chevron-left" />
      {props.to}
    </button>
  );
}
