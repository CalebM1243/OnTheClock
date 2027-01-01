/** The league's biggest steals and earliest reaches, under the power ranking (#2573). */
import type { JSX } from "preact";

import type { ReportSwing, ReportView } from "../core/report-view";
import { Face } from "./MyTeam";

function Swings(props: { readonly label: string; readonly rows: readonly ReportSwing[] }) {
  if (props.rows.length === 0) return null;
  return (
    <>
      <span class="otc-lineup-sub">{props.label}</span>
      <ul class="otc-report-picks" aria-label={props.label}>
        {props.rows.map((row) => (
          <li key={row.key}>
            <Face player={row.player} size="s" />
            <span class="otc-lineup-words">
              <span class="otc-lineup-name">{row.player.name}</span>
              <span class="otc-lineup-sub">
                {row.team}
                {row.mine && row.team !== "You" ? <span class="otc-badge">You</span> : null}
              </span>
            </span>
            <span class="otc-report-paid num">{row.words}</span>
          </li>
        ))}
      </ul>
    </>
  );
}

export function StealsReaches({ report }: { readonly report: ReportView }): JSX.Element | null {
  if (report.steals.length === 0 && report.reaches.length === 0) return null;
  return (
    <section aria-label="Steals and reaches">
      <div class="otc-report-head">
        <span class="otc-label">Steals and reaches</span>
      </div>
      <Swings label="Steals" rows={report.steals} />
      <Swings label="Reaches" rows={report.reaches} />
      <p class="otc-report-line">{report.swingNote}</p>
    </section>
  );
}
