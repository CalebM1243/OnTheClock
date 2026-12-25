/** The keeper page's two plain boxes. */
import type { JSX } from "preact";

export function NumberField(props: {
  readonly label: string;
  readonly hint?: string;
  readonly value: number;
  readonly min: number;
  readonly max: number;
  readonly onChange: (value: number) => void;
}): JSX.Element {
  return (
    <label>
      {props.label}
      {props.hint !== undefined && <small class="otk-hint">{props.hint}</small>}
      <input
        type="number"
        inputMode="numeric"
        min={props.min}
        max={props.max}
        value={props.value === 0 ? "" : props.value}
        onChange={(event) => {
          const n = Number((event.target as HTMLInputElement).value);
          if (Number.isInteger(n) && n >= props.min && n <= props.max) props.onChange(n);
        }}
      />
    </label>
  );
}

export function TextField(props: {
  readonly label: string;
  readonly value: string;
  readonly max: number;
  readonly id?: string;
  readonly onChange: (value: string) => void;
}): JSX.Element {
  return (
    <label>
      {props.label}
      <input
        {...(props.id === undefined ? {} : { id: props.id })}
        autocomplete="off"
        maxLength={props.max}
        value={props.value}
        onInput={(event) => props.onChange((event.target as HTMLInputElement).value)}
      />
    </label>
  );
}
