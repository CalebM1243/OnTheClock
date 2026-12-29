/** The share button of the Season preview, so the picture's code loads only when pressed. */
import type { JSX } from "preact";

import type { SeasonPreviewOut } from "../core/api.gen";
import { ShareButton } from "./OpenShare";

export function ShareSeasonPreview(props: { readonly preview: SeasonPreviewOut }): JSX.Element {
  return (
    <ShareButton
      label="Share this table"
      load={() => import("./sheets").then((m) => m.SeasonPreviewSheet)}
      sheet={{ preview: props.preview }}
    />
  );
}
