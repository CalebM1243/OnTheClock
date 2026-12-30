import type { JSX } from "preact";

/** The spot to draft from, asked of the person while the league has set no order. */
export function Spot(props: {
  readonly teams: number;
  readonly spot: number;
  readonly onPick: (spot: number) => void;
}): JSX.Element {
  return (
    <label class="otl-first-spot">
      Your draft spot
      <select
        value={String(props.spot)}
        onChange={(event) => props.onPick(Number(event.currentTarget.value))}
      >
        <option value="0">Choose one</option>
        {Array.from({ length: props.teams }, (_, i) => (
          <option key={i} value={String(i + 1)}>
            {i + 1}
          </option>
        ))}
      </select>
    </label>
  );
}
