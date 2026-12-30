/** One claim: its place, the player, the bid, the drop and what it waits on. */
import type { JSX } from "preact";

import type { WaiverPlayer } from "../core/api.gen";
import { Icon } from "../site/Icon";
import { dropAt } from "../ui/drop-at";
import { PlayerCell } from "../ui/PlayerPic";
import { faultText, type ClaimLine, type Fault, type Result } from "./claims-model";

export interface RowActions {
  readonly move: (id: string, to: number) => void;
  readonly change: (id: string, changes: Partial<Omit<ClaimLine, "id">>) => void;
  readonly remove: (id: string) => void;
}

export interface ClaimRowProps extends RowActions {
  readonly line: ClaimLine;
  readonly at: number;
  readonly lines: readonly ClaimLine[];
  readonly roster: readonly WaiverPlayer[];
  readonly faults: readonly Fault[];
  /** What the league says of him now: "free" needs no claim. */
  readonly owner: "free" | "taken" | "yours" | "waivers" | undefined;
  readonly result: Result;
  readonly site: string;
}

/** For a finger or a mouse; the arrows do the same from a keyboard. */
function Handle(props: { readonly onDrop: (at: number) => void }): JSX.Element {
  const at = (event: PointerEvent & { currentTarget: Element }): number => {
    const row = event.currentTarget.closest("li");
    const rows = [...(row?.parentElement?.children ?? [])].filter((li) => li !== row);
    const middles = rows.map((li) => {
      const box = li.getBoundingClientRect();
      return box.top + box.height / 2;
    });
    return dropAt(middles, event.clientY);
  };
  const mark = (handle: Element, on: boolean): void => {
    handle.closest("li")?.toggleAttribute("data-dragged", on);
  };
  return (
    <span
      class="otl-claim-handle"
      aria-hidden="true"
      title="Drag to move"
      onPointerDown={(e) => {
        e.preventDefault();
        e.currentTarget.setPointerCapture?.(e.pointerId);
        mark(e.currentTarget, true);
      }}
      onPointerUp={(e) => {
        if (e.currentTarget.closest("li[data-dragged]") === null) return;
        mark(e.currentTarget, false);
        props.onDrop(at(e));
      }}
      onPointerCancel={(e) => mark(e.currentTarget, false)}
    >
      <Icon name="grip-vertical" />
    </span>
  );
}

function ownerWords(owner: ClaimRowProps["owner"]): string | null {
  if (owner === "free") return "He's free now: add him now, no claim needed.";
  return owner === "taken" ? "Another team already has him." : null;
}

function Choices(props: ClaimRowProps): JSX.Element {
  const { line, lines, at, change } = props;
  const gone = line.drop !== null && !props.roster.some((p) => p.playerId === line.drop?.id);
  const drops = [
    ...props.roster.map((p) => ({ id: p.playerId, name: p.name })),
    ...(gone && line.drop !== null ? [line.drop] : []),
  ];
  return (
    <div class="otl-claim-choices">
      {line.bid !== null && (
        <label>
          Bid $
          <input
            type="number"
            inputMode="numeric"
            min={0}
            value={line.bid}
            aria-label={`Bid for ${line.name}`}
            onChange={(e) => {
              const bid = Math.floor(Number(e.currentTarget.value));
              change(line.id, { bid: Number.isFinite(bid) && bid > 0 ? bid : 0 });
            }}
          />
        </label>
      )}
      <select
        aria-label={`Who to drop for ${line.name}`}
        value={line.drop?.id ?? ""}
        onChange={(e) => {
          const drop = drops.find((d) => d.id === e.currentTarget.value) ?? null;
          change(line.id, { drop });
        }}
      >
        <option value="">Drop nobody</option>
        {drops.map((d) => (
          <option key={d.id} value={d.id}>
            Drop {d.name}
          </option>
        ))}
      </select>
      {at > 0 && (
        <select
          aria-label={`When to claim ${line.name}`}
          value={line.after ?? ""}
          onChange={(e) => change(line.id, { after: e.currentTarget.value || null })}
        >
          <option value="">Claim him either way</option>
          {lines.slice(0, at).map((l) => (
            <option key={l.id} value={l.id}>
              Only if I don't get {l.name}
            </option>
          ))}
        </select>
      )}
    </div>
  );
}

export function ClaimRow(props: ClaimRowProps): JSX.Element {
  const { line, at, result } = props;
  const player = { playerId: line.id, name: line.name, position: line.position, team: line.team };
  const owner = result === null ? ownerWords(props.owner) : null;
  return (
    <li class="otl-claim" data-result={result ?? undefined}>
      <div class="otl-claim-top">
        <Handle onDrop={(to) => props.move(line.id, to)} />
        <span class="otl-claim-at">{at + 1}</span>
        <PlayerCell source="sleeper" player={player} />
        {result !== null && <strong>{result === "won" ? "Won" : "Lost"}</strong>}
        <span class="otl-claim-moves">
          <button
            type="button"
            aria-label={`Move ${line.name} up`}
            disabled={at === 0}
            onClick={() => props.move(line.id, at - 1)}
          >
            <Icon name="arrow-up" />
          </button>
          <button
            type="button"
            aria-label={`Move ${line.name} down`}
            disabled={at === props.lines.length - 1}
            onClick={() => props.move(line.id, at + 1)}
          >
            <Icon name="arrow-down" />
          </button>
          <button
            type="button"
            aria-label={`Remove ${line.name}`}
            onClick={() => props.remove(line.id)}
          >
            <Icon name="x" />
          </button>
        </span>
      </div>
      <Choices {...props} />
      {owner !== null && <p class="otl-claim-fault">{owner}</p>}
      {props.faults.map((f) => (
        <p key={f.kind} class="otl-claim-fault">
          {faultText(f, props.site)}
        </p>
      ))}
    </li>
  );
}
