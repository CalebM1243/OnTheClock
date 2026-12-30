/** The setup's two choices of time: a pick clock, and how the other teams' picks come. */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import type { TextStore } from "../dashboard/remembered";
import { CLOCKS, loadClock, saveClock, usable, type ClockChoice } from "./clock";

/** The times to choose from, the league's own first after "Off". */
export function clockOptions(
  league: number | null,
  chosen: number | null,
): readonly (readonly [string, string])[] {
  const own = usable(league);
  const rest = CLOCKS.filter((n) => n !== own);
  // One kept from another league is still what this draft would start with.
  if (chosen !== null && chosen !== own && !CLOCKS.includes(chosen)) rest.push(chosen);
  return [
    ["", "Off"],
    ...(own === null ? [] : [[String(own), `${own} seconds, as in your league`] as const]),
    ...rest.sort((a, b) => a - b).map((n) => [String(n), `${n} seconds`] as const),
  ];
}

export function ClockFields(props: {
  readonly storage: TextStore;
  /** The league's own time for a pick, where one is known. */
  readonly league: number | null;
}): JSX.Element {
  const { storage, league } = props;
  const [choice, setChoice] = useState(() => loadClock(storage));
  const choose = (next: ClockChoice): void => {
    saveClock(storage, next);
    setChoice(next);
  };
  const { seconds, oneAtATime } = choice;
  return (
    <div class="otp-time">
      <label>
        Pick clock
        <select
          value={seconds === null ? "" : String(seconds)}
          onChange={(event) => {
            const { value } = event.currentTarget;
            // A clock is for practicing the wait too.
            if (value === "") choose({ ...choice, seconds: null });
            else choose({ seconds: Number(value), oneAtATime: true });
          }}
        >
          {clockOptions(league, seconds).map(([value, words]) => (
            <option key={value} value={value}>
              {words}
            </option>
          ))}
        </select>
      </label>
      <label>
        Other teams pick
        <select
          value={oneAtATime ? "one" : "all"}
          onChange={(event) =>
            choose({ ...choice, oneAtATime: event.currentTarget.value === "one" })
          }
        >
          <option value="all">At once</option>
          <option value="one">One at a time</option>
        </select>
      </label>
    </div>
  );
}
