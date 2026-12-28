/** The share sheet for one team's grade, fetched at the first press. The card carries the
 * grade and place only, never anyone's team name (core/grade-card.ts). */
import type { JSX } from "preact";

import { gradeCardData, type OwnGrade } from "../core/grade-card";
import { gradeCard } from "../share/grade-card";
import { ShareSheet } from "../share/ShareSheet";

export function GradeCardSheet(props: {
  readonly own: OwnGrade;
  readonly onClose: () => void;
}): JSX.Element {
  return <ShareSheet card={gradeCard(gradeCardData(props.own))} onClose={props.onClose} />;
}
