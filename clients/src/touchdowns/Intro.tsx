/** What the page's numbers mean, and its two choices. Its own file, so the build's first
 * screen can draw it too (site/first-screen.tsx). */
import type { JSX } from "preact";

import { GROUPS, type Group, type Weeks } from "./load";

interface IntroProps {
  readonly group: Group;
  readonly weeks: Weeks;
  readonly onGroup?: (group: Group) => void;
  readonly onWeeks?: (weeks: Weeks) => void;
}

export function TouchdownsIntro(props: IntroProps): JSX.Element {
  return (
    <section class="ots-card">
      <p>
        Expected is what an average player scores from the same spots on the field. A gap often
        evens out. It doesn&apos;t say when, and our projections don&apos;t use it. Good players can
        beat the average for years.
      </p>
      <Choices {...props} />
    </section>
  );
}

function Choices(props: IntroProps): JSX.Element {
  return (
    <div class="ot-td-choices">
      <label>
        Who
        <select
          value={props.group}
          onChange={(e) => props.onGroup?.((e.target as HTMLSelectElement).value as Group)}
        >
          {GROUPS.map(([value, words]) => (
            <option key={value} value={value}>
              {words}
            </option>
          ))}
        </select>
      </label>
      <label>
        Weeks
        <select
          value={props.weeks}
          onChange={(e) => props.onWeeks?.((e.target as HTMLSelectElement).value as Weeks)}
        >
          <option value="season">The season</option>
          <option value="4">The last four</option>
        </select>
      </label>
    </div>
  );
}
