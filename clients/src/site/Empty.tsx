/** What a page shows when it has nothing yet: a small drawing of ours (a route on a
 * field), one heading, one sentence, one amber button and at most one link. A page with
 * nothing to show never looks broken. */
import type { ComponentChildren, JSX } from "preact";

/** A route on a field. */
function Route(): JSX.Element {
  return (
    <svg viewBox="0 0 128 72" fill="none" aria-hidden="true" focusable="false">
      <rect
        x="1"
        y="1"
        width="126"
        height="70"
        rx="10"
        fill="var(--ot-inset)"
        stroke="var(--ot-line)"
      />
      <path d="M44 1v70M72 1v70M100 1v70" stroke="var(--ot-line-strong)" stroke-dasharray="3 5" />
      <path
        d="M18 56c14-10 24 0 34-14s14-18 34-20"
        stroke="var(--ot-accent-mark)"
        stroke-width="3"
        stroke-linecap="round"
      />
      <path
        d="m80 14 8 8-9 6"
        stroke="var(--ot-accent-mark)"
        stroke-width="3"
        stroke-linecap="round"
        stroke-linejoin="round"
      />
      <path
        d="m12 50 10 10m0-10-10 10"
        stroke="currentColor"
        stroke-width="3"
        stroke-linecap="round"
      />
    </svg>
  );
}

export function Empty(props: {
  readonly heading: string;
  /** The heading's id (default `ots-empty-title`). */
  readonly headingId?: string;
  readonly children: ComponentChildren;
  /** The one amber button. */
  readonly action?: {
    readonly label: string;
    readonly onClick?: () => void;
    readonly href?: string;
    /** Another site: opens beside this page. */
    readonly newTab?: boolean;
  };
  /** The one link, under the button: a page, or something to do on this one. */
  readonly link?: { readonly label: string } & (
    { readonly href: string } | { readonly onClick: () => void }
  );
  /** Said between the sentence and the button. */
  readonly below?: ComponentChildren;
}): JSX.Element {
  const { action, link } = props;
  const id = props.headingId ?? "ots-empty-title";
  return (
    <section class="ots-empty" aria-labelledby={id}>
      <Route />
      <h2 id={id} data-page-heading>
        {props.heading}
      </h2>
      <p>{props.children}</p>
      {props.below}
      {action !== undefined &&
        (action.href !== undefined ? (
          <a
            class="ot-btn"
            data-kind="primary"
            href={action.href}
            {...(action.newTab === true ? { target: "_blank", rel: "noopener noreferrer" } : {})}
          >
            {action.label}
          </a>
        ) : (
          <button type="button" class="ot-btn" data-kind="primary" onClick={action.onClick}>
            {action.label}
          </button>
        ))}
      {link !== undefined &&
        ("href" in link ? (
          <a href={link.href}>{link.label}</a>
        ) : (
          <button type="button" class="ot-btn" data-kind="quiet" onClick={link.onClick}>
            {link.label}
          </button>
        ))}
    </section>
  );
}
