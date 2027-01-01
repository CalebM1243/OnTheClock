/**
 * The "Share past drafts" button on ESPN league pages and its consent box. Text only
 * (`textContent`), in a shadow root so ESPN's styles and ours don't mix. Nothing is read
 * or sent until the button is pressed, and nothing is shared without pressing "Share"
 * under the text that says what that does.
 */
import { webDigest, type Digest } from "../core/espn";
import { leaguePageFromUrl, type LeaguePage } from "../core/espn-waivers";
import { accountId } from "./espn-league";
import type { ReadJson } from "./espn-scouting";
import type { NoteAction, NoteView } from "./espn-league-note";
import { readShare, SHARE_MESSAGE, type ShareAnswer, type ShareRequest } from "./espn-share";

export const PANEL_ID = "ontheclock-espn-share";

export const CONSENT_TITLE = "Share this league's past drafts with Handcuff?";
/** Which words were agreed to, sent with a share: 2 is the first that says the drafts are
 * shown back, and the server shows only drafts shared under it. */
export const CONSENT_WORDING = 2;
export const CONSENT_LINES: readonly string[] = [
  "Sent: each finished draft of this league (this season's and up to three earlier ones): " +
    "every pick, the draft order, the league's settings and scoring, and a scrambled code " +
    "for each manager.",
  "Not sent: your ESPN password or cookies, ESPN account ids, or any person's, team's or " +
    "league's name.",
  "Handcuff keeps the drafts for your account, encrypted, with the league and " +
    "managers replaced by codes. Whoever runs Handcuff may use them to improve the pick " +
    "predictions.",
  "Handcuff shows them back to you in your league's pages.",
  "Delete them any time here or on your account page. Drafts already copied into a training " +
    "set are removed if you ask whoever runs Handcuff.",
  "These drafts include your leaguemates' picks, so only share if your league is fine with it.",
];

const CSS = `
  :host { color-scheme: light dark; }
  button { font: inherit; cursor: pointer; border-radius: 8px; padding: 10px 14px;
    border: 1px solid light-dark(#e8dac5, #443229); background: light-dark(#fffdf9, #261b17); color: light-dark(#2a1911, #f8f1e6); }
  button.go { background: #0e6b43; border-color: #0e6b43; color: #ffffff; }
  button:disabled { cursor: default; opacity: 0.6; }
  .box { width: min(360px, calc(100vw - 32px)); max-height: 70vh; overflow: auto;
    margin-bottom: 8px; padding: 14px; border-radius: 12px; background: light-dark(#fffdf9, #261b17);
    color: light-dark(#2a1911, #f8f1e6); border: 1px solid light-dark(#e8dac5, #443229); }
  h2 { margin: 0 0 8px; font-size: 15px; }
  p { margin: 0 0 8px; }
  .row { display: flex; gap: 8px; flex-wrap: wrap; }
  .root { display: flex; flex-direction: column; align-items: flex-end; }
  .note { width: min(360px, calc(100vw - 32px)); margin-bottom: 8px; padding: 12px 14px;
    border-radius: 12px; background: light-dark(#fffdf9, #261b17); color: light-dark(#2a1911, #f8f1e6); border: 1px solid light-dark(#e8dac5, #443229); }
  .note h2 { margin: 0 0 4px; font-size: 14px; }
  .note .row { margin-top: 8px; }
  .main { display: flex; flex-direction: column; align-items: flex-end; }
`;

export interface SharePanelDeps {
  readonly document: Document;
  readonly href: () => string;
  readonly cookies: () => string;
  readonly read: ReadJson;
  readonly send: (request: ShareRequest) => Promise<ShareAnswer>;
  readonly setInterval: (callback: () => void, ms: number) => unknown;
  readonly digest?: Digest;
  /** Whether a click came from the person, not from a script on the page (default:
   * the browser's `isTrusted`; tests, whose clicks never are, pass their own). */
  readonly trusted?: (event: Event) => boolean;
  readonly today?: () => Date;
}

type Attributes = { readonly className?: string; readonly onClick?: () => void };

export class SharePanel {
  private host: HTMLElement | null = null;
  private root: HTMLElement | null = null;
  private slot: HTMLElement | null = null;
  private shadow: ShadowRoot | null = null;
  /** True while the box shows a step with no buttons (sharing, deleting): Escape waits. */
  private busy = false;
  /** The person pressed something in the panel since the league last changed. */
  private engaged = false;

  /** What the panel shows. Its shadow root is closed: page scripts can't reach it. */
  get content(): HTMLElement | null {
    return this.root;
  }
  private leagueId: string | null = null;
  /** Counts what the box shows, so a late answer can't replace a newer view. */
  private view = 0;

  constructor(private readonly deps: SharePanelDeps) {}

  start(): void {
    this.check();
    this.deps.setInterval(() => this.check(), 2_000);
  }

  private page(): LeaguePage | null {
    return leaguePageFromUrl(this.deps.href(), this.deps.today?.());
  }

  /** Show the button on a league page, and start over when the league changes. */
  check(): void {
    const page = this.page();
    if (page === null) {
      this.host?.remove();
      this.host = this.root = this.slot = this.shadow = null;
      this.leagueId = null;
      this.engaged = false;
      this.busy = false;
      return;
    }
    if (this.host !== null && this.leagueId === page.leagueId) return;
    this.leagueId = page.leagueId;
    this.engaged = false;
    this.slot?.replaceChildren();
    this.mount();
    this.closed(false);
  }

  private mount(): void {
    if (this.host !== null) return;
    const doc = this.deps.document;
    const host = doc.createElement("div");
    host.id = PANEL_ID;
    host.style.cssText =
      "all: initial; position: fixed; right: 16px; bottom: 16px; z-index: 2147483000; " +
      "font: 13px/1.4 system-ui, sans-serif;";
    const shadow = host.attachShadow({ mode: "closed" });
    const style = doc.createElement("style");
    style.textContent = CSS;
    const outer = doc.createElement("div");
    outer.className = "root";
    const slot = doc.createElement("div");
    slot.setAttribute("role", "status");
    slot.setAttribute("aria-live", "polite");
    const root = doc.createElement("div");
    root.className = "main";
    outer.append(slot, root);
    outer.addEventListener("keydown", (event) => this.keydown(event));
    shadow.append(style, outer);
    this.shadow = shadow;
    doc.documentElement.append(host);
    this.host = host;
    this.root = root;
    this.slot = slot;
  }

  /** Show a note above the button about this league (null: take it away). Text only. */
  setNote(
    view: NoteView | null,
    handlers: { run: (action: NoteAction) => void; close: () => void },
  ): void {
    if (this.slot === null) return;
    if (view === null) {
      this.slot.replaceChildren();
      return;
    }
    const note = this.element("div", "", { className: "note" });
    note.append(this.element("h2", view.title), ...view.lines.map((l) => this.element("p", l)));
    const row = this.element("div", "", { className: "row" });
    const offer = view.offer;
    if (offer !== undefined) {
      row.append(this.button(offer.label, () => handlers.run(offer.run), "go"));
    }
    const action = view.action;
    if (action !== null) {
      row.append(this.button(action.label, () => handlers.run(action.run), "go"));
    }
    row.append(this.button("Close", handlers.close));
    note.append(row);
    this.slot.replaceChildren(note);
  }

  private element(tag: string, text: string, attributes: Attributes = {}): HTMLElement {
    const made = this.deps.document.createElement(tag);
    made.textContent = text;
    if (attributes.className !== undefined) made.className = attributes.className;
    const onClick = attributes.onClick;
    if (onClick !== undefined) {
      // The panel is in ESPN's page: a script there must not be able to press it.
      made.addEventListener("click", (event) => {
        if (this.isTrusted(event)) {
          this.engaged = true;
          onClick();
        }
      });
    }
    return made;
  }

  private isTrusted(event: Event): boolean {
    return (this.deps.trusted ?? ((e: Event) => e.isTrusted))(event);
  }

  /** Escape closes the box when focus is in it, except while sharing or deleting. */
  private keydown(event: KeyboardEvent): void {
    if (event.key !== "Escape" || !this.isTrusted(event)) return;
    if (this.busy || (this.root?.querySelector(".box") ?? null) === null) return;
    event.stopPropagation();
    event.preventDefault();
    this.closed(true);
  }

  /**
   * Whether the panel may move focus now: focus is already inside it, or the person just
   * pressed something here and nothing else on the page has focus (Safari doesn't focus a
   * button on click). Never when the person is somewhere else on ESPN's page.
   */
  private mayFocus(): boolean {
    if ((this.shadow?.activeElement ?? null) !== null) return true;
    const active = this.deps.document.activeElement;
    return this.engaged && (active === null || active === this.deps.document.body);
  }

  private button(text: string, onClick: () => void, className = ""): HTMLElement {
    const made = this.element("button", text, { className, onClick });
    made.setAttribute("type", "button");
    return made;
  }

  /** Show the button. `refocus`: the person closed the box, so put focus back on it. */
  private closed(refocus: boolean): void {
    const focus = refocus && this.mayFocus();
    this.view += 1;
    this.busy = false;
    const button = this.button("Share past drafts", () => void this.open());
    this.root?.replaceChildren(button);
    if (focus) button.focus();
  }

  private box(title: string, lines: readonly string[], buttons: readonly HTMLElement[]): number {
    const focus = this.mayFocus();
    const box = this.element("div", "", { className: "box" });
    // Named by its heading and described by its lines; not modal, focus is never trapped.
    const heading = this.element("h2", title);
    heading.id = "share-title";
    heading.setAttribute("tabindex", "-1");
    const paragraphs = lines.map((line, i) => {
      const p = this.element("p", line);
      p.id = `share-line-${i}`;
      return p;
    });
    box.setAttribute("role", "dialog");
    box.setAttribute("aria-labelledby", heading.id);
    if (paragraphs.length > 0) {
      box.setAttribute("aria-describedby", paragraphs.map((p) => p.id).join(" "));
    }
    box.append(heading, ...paragraphs);
    const row = this.element("div", "", { className: "row" });
    row.append(...buttons);
    box.append(row);
    this.busy = buttons.length === 0;
    this.root?.replaceChildren(box);
    if (focus) heading.focus();
    this.view += 1;
    return this.view;
  }

  private close(): HTMLElement {
    return this.button("Close", () => this.closed(true));
  }

  private async ask(request: ShareRequest): Promise<ShareAnswer> {
    try {
      return await this.deps.send(request);
    } catch {
      return { ok: false, problem: "The extension didn't answer: reload this page." };
    }
  }

  private request(action: "status" | "delete"): ShareRequest {
    return { kind: SHARE_MESSAGE, action, leagueId: this.leagueId ?? "" };
  }

  /** The button was pressed: say what the league shares now, or ask for consent. */
  private async open(): Promise<void> {
    const view = this.box("Past drafts", ["Checking…"], [this.close()]);
    const answer = await this.ask(this.request("status"));
    if (view !== this.view) return;
    if (!answer.ok) this.box("Can't share yet", [answer.problem], [this.close()]);
    else if (answer.shared) this.shared(answer.seasons, []);
    else {
      this.box(CONSENT_TITLE, CONSENT_LINES, [
        this.button("Share", () => void this.share(), "go"),
        this.button("Cancel", () => this.closed(true)),
      ]);
    }
  }

  private async share(): Promise<void> {
    const page = this.page();
    if (page === null || page.leagueId !== this.leagueId) return;
    const view = this.box("Sharing…", ["Reading this league's drafts from ESPN."], []);
    let made: Awaited<ReturnType<typeof readShare>>;
    try {
      made = await readShare(
        page,
        accountId(this.deps.cookies()),
        this.deps.read,
        this.deps.digest ?? webDigest,
      );
    } catch {
      made = { problem: "Nothing was shared: couldn't read the league from ESPN." };
    }
    // The person moved to another league while it was read: send nothing.
    if (view !== this.view) return;
    if ("problem" in made) {
      this.box("Not shared", [made.problem], [this.close()]);
      return;
    }
    const answer = await this.ask({
      kind: SHARE_MESSAGE,
      action: "share",
      leagueId: page.leagueId,
      snapshot: { ...made.snapshot, wording: CONSENT_WORDING },
    });
    if (view !== this.view) return;
    if (!answer.ok) this.box("Not shared", [answer.problem], [this.close()]);
    else if (answer.shared) this.shared(answer.seasons, answer.notes);
    else {
      const why = answer.notes.length > 0 ? answer.notes : ["No draft could be read."];
      this.box("Nothing was saved", why, [this.close()]);
    }
  }

  private shared(seasons: readonly string[], notes: readonly string[]): void {
    const count = `${seasons.length} season${seasons.length === 1 ? "" : "s"}`;
    this.box(
      "This league is shared",
      [`Saved ${count}: ${seasons.join(", ")}.`, ...notes.map((note) => `Left out ${note}.`)],
      [this.button("Delete them", () => void this.remove()), this.close()],
    );
  }

  private async remove(): Promise<void> {
    const view = this.box("Deleting…", [], []);
    const answer = await this.ask(this.request("delete"));
    if (view !== this.view) return;
    if (answer.ok) {
      this.box("Deleted", ["Your copy of this league's drafts is deleted."], [this.close()]);
    } else this.box("Not deleted", [answer.problem], [this.close()]);
  }
}
