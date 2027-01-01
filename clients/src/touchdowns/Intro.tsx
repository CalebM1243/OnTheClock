/** The page's two choices, with nothing over the tables but them (#2265). Their own file, so the build's first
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
