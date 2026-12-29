/**
 * "Road to the draft" (#2706): the stretches of the NFL's off-season as stops, the one that is
 * on open. A list on a phone, a line on a computer; fetched only where it is shown.
 */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import { Icon } from "./Icon";
import { nextDate, roadAt, type Here, type Stretch } from "./off-season-road";
import { WHATS_NEW } from "./whats-new-list";

const NEWS_SHOWN = 3;

function Stop(props: {
  readonly stretch: Stretch;
  readonly index: number;
  readonly here: Here;
  readonly open: boolean;
  readonly onOpen: () => void;
}): JSX.Element {
  const { stretch, index, here, open, onOpen } = props;
  const past = index < here.at;
  const next = nextDate(stretch, here.today);
  const id = `ots-road-${index}`;
  return (
    <li>
      <button
        type="button"
        class="ots-road-stop"
        aria-expanded={open}
        aria-controls={id}
        aria-current={index === here.at ? "step" : undefined}
        data-past={past}
        onClick={onOpen}
      >
        <span class="ots-road-dot" aria-hidden="true">
          {past ? <Icon name="check" /> : null}
        </span>
        <span>{stretch.title}</span>
        {past ? <span class="ots-road-sr"> (done)</span> : null}
      </button>
      {open && (
        <div class="ots-road-panel" id={id}>
          <p>{stretch.says}</p>
          {next !== undefined && !past && (
            <p class="ots-road-next">
              Next: {next.what}, {next.when}
            </p>
          )}
          <ul>
            {stretch.links.map((l) => (
              <li key={l.href}>
                <a href={l.href}>{l.name}</a>
              </li>
            ))}
          </ul>
        </div>
      )}
    </li>
  );
}

function News({ since }: { readonly since: string }): JSX.Element | null {
  const news = WHATS_NEW.filter((entry) => entry.date > since).slice(0, NEWS_SHOWN);
  if (news.length === 0) return null;
  return (
    <div class="ots-road-news">
      <h3>New since last season</h3>
      <ul>
        {news.map((entry) => (
          <li key={entry.title}>
            <a href={entry.href}>{entry.title}</a>
          </li>
        ))}
      </ul>
      <a class="ots-road-all" href="/app/new/">
        All that's new
      </a>
    </div>
  );
}

function Road({ here }: { readonly here: Here }): JSX.Element {
  const [open, setOpen] = useState(here.at);
  return (
    <section class="ots-card ots-road" aria-labelledby="ots-road-title">
      <style>{ROAD_CSS}</style>
      <h2 id="ots-road-title">Road to the draft</h2>
      <ol>
        {here.road.stretches.map((stretch, index) => (
          <Stop
            key={stretch.from}
            stretch={stretch}
            index={index}
            here={here}
            open={index === open}
            onOpen={() => setOpen(index)}
          />
        ))}
      </ol>
      <News since={here.road.since} />
    </section>
  );
}

export function RoadToDraft({ now }: { readonly now: number }): JSX.Element | null {
  const here = roadAt(now);
  return here === null ? null : <Road here={here} />;
}

const ROAD_CSS = `
.ots-road h2 { margin: 0 0 var(--ot-space-2); font-size: var(--ot-text-lg); }
.ots-road h3 { margin: var(--ot-space-4) 0 var(--ot-space-1); font-size: var(--ot-text-base); }
.ots-road ol, .ots-road ul { list-style: none; margin: 0; padding: 0; }
.ots-road button.ots-road-stop { justify-content: flex-start; border-radius: 0; box-shadow: none; display: flex; align-items: center; gap: var(--ot-space-3); width: 100%; min-height: 44px; padding: 0; border: 0; background: none; color: var(--ot-text); font: inherit; font-weight: 400; text-align: left; cursor: pointer; }
.ots-road button.ots-road-stop[data-past="true"] { color: var(--ot-text-2); }
.ots-road button.ots-road-stop[aria-current="step"] { font-weight: 700; }
.ots-road-dot { flex: none; display: grid; place-items: center; width: 20px; height: 20px; border-radius: 50%; border: 2px solid var(--ot-line-strong); }
.ots-road-dot svg { width: 14px; height: 14px; }
.ots-road-stop[aria-current="step"] .ots-road-dot { border-color: var(--ot-accent-mark); background: var(--ot-accent-mark); }
.ots-road-sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
.ots-road-panel { padding: 0 0 var(--ot-space-3) 32px; }
.ots-road-panel p { margin: 0 0 var(--ot-space-2); }
.ots-road-next { font-weight: 600; }
.ots-road a { display: inline-flex; align-items: center; min-height: 44px; }
@media (min-width: 900px) {
  .ots-road ol { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); }
  .ots-road ol > li { display: contents; }
  .ots-road button.ots-road-stop { grid-row: 1; flex-direction: column; justify-content: flex-start; text-align: center; gap: var(--ot-space-1); }
  .ots-road-panel { grid-row: 2; grid-column: 1 / -1; padding: var(--ot-space-3) 0 0; }
}
`;
