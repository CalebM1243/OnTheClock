/** The share sheet for the picture, fetched at the first press. */
import type { JSX } from "preact";

import { pastYearCard, type PastYearCard } from "../share/past-year-card";
import { ShareSheet } from "../share/ShareSheet";

export function PastYearSheet(props: PastYearCard & { readonly onClose: () => void }): JSX.Element {
  const { season, teams, seat, onClose } = props;
  return <ShareSheet card={pastYearCard({ season, teams, seat })} onClose={onClose} />;
}
