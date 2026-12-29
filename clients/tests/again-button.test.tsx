/** Where a person on a keyboard is left when "Try again" goes away under them. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import type { JSX } from "preact";
import { afterEach, describe, expect, it } from "vitest";

import { Freshness, type Fresh } from "../src/league/keep-current";
import { Loading } from "../src/league/Loading";
import { useHeadingOnNew } from "../src/site/AgainButton";
import { NO_CONNECTION } from "../src/site/problem-words";
import { Problem, ProblemRow } from "../src/site/Problem";

afterEach(cleanup);

type State = "failed" | "loading" | "here";

function Page(props: { readonly state: State }): JSX.Element {
  return (
    <main>
      <h1>League</h1>
      {props.state === "failed" ? (
        <Problem what="your trades" message={NO_CONNECTION} onRetry={() => {}} />
      ) : props.state === "loading" ? (
        <Loading>Reading your trades…</Loading>
      ) : (
        <section>
          <h2 data-page-heading>Find a trade</h2>
          <button type="button">Other</button>
        </section>
      )}
    </main>
  );
}

const here = (): string => document.activeElement?.textContent ?? "";
const again = (): HTMLElement => screen.getByRole("button", { name: "Try again" });

describe("Try again keeps the keyboard's place", () => {
  it("waits on the loading line, then ends on the page's heading", async () => {
    const { rerender } = render(<Page state="failed" />);
    again().focus();
    rerender(<Page state="loading" />);
    await waitFor(() => expect(here()).toContain("Reading your trades…"));
    rerender(<Page state="here" />);
    await waitFor(() => expect(here()).toBe("Find a trade"));
  });

  it("is on the new button when it fails again", async () => {
    const { rerender } = render(<Page state="failed" />);
    again().focus();
    rerender(<Page state="loading" />);
    await waitFor(() => expect(here()).toContain("Reading your trades…"));
    rerender(<Page state="failed" />);
    await waitFor(() => expect(document.activeElement).toBe(again()));
  });

  it("leaves alone a person who has moved on, and one who was elsewhere", async () => {
    const { rerender } = render(<Page state="failed" />);
    rerender(<Page state="here" />);
    await Promise.resolve();
    expect(document.activeElement).toBe(document.body);

    rerender(<Page state="failed" />);
    again().focus();
    rerender(<Page state="loading" />);
    await waitFor(() => expect(here()).toContain("Reading your trades…"));
    const other = document.body.appendChild(document.createElement("button"));
    other.focus();
    rerender(<Page state="here" />);
    await new Promise((done) => setTimeout(done));
    expect(document.activeElement).toBe(other);
    other.remove();
  });

  it("holds for one part of a card: its own heading, not the page's", async () => {
    const Card = (props: { readonly lost: boolean }): JSX.Element => (
      <main>
        <h1>League</h1>
        <section>
          <h2>Waiver moves</h2>
          {props.lost ? <ProblemRow part="Waiver moves" onRetry={() => {}} /> : <p>None</p>}
        </section>
      </main>
    );
    const { rerender } = render(<Card lost />);
    again().focus();
    rerender(<Card lost={false} />);
    await waitFor(() => expect(here()).toBe("Waiver moves"));
  });

  it("holds for the line that says the answer is old", async () => {
    const read = (part: Partial<Fresh>): Fresh => ({
      arrivedAt: Date.now(),
      checking: false,
      failed: false,
      refresh: () => {},
      ...part,
    });
    const Tab = (props: { readonly part: Partial<Fresh> }): JSX.Element => (
      <main>
        <h1>Lineup</h1>
        <Freshness read={read(props.part)} what="a newer lineup" />
        <h2 data-page-heading>Best lineup</h2>
      </main>
    );
    const { rerender } = render(<Tab part={{ failed: true }} />);
    again().focus();
    fireEvent.click(again());
    rerender(<Tab part={{ checking: true }} />);
    await new Promise((done) => setTimeout(done));
    rerender(<Tab part={{ failed: true }} />);
    await waitFor(() => expect(document.activeElement).toBe(again()));
    rerender(<Tab part={{ checking: true }} />);
    await new Promise((done) => setTimeout(done));
    rerender(<Tab part={{}} />);
    await waitFor(() => expect(here()).toBe("Best lineup"));
  });
});

describe("a view that takes the place of another", () => {
  const View = (props: { readonly view: string | undefined }): JSX.Element => {
    useHeadingOnNew(props.view);
    return (
      <main>
        <h1>Draft</h1>
        {props.view === "form" && <button type="button">Open</button>}
      </main>
    );
  };

  it("goes on from the page's heading when the button went with the old one", async () => {
    const { rerender } = render(<View view="form" />);
    screen.getByRole("button").focus();
    rerender(<View view="draft" />);
    await waitFor(() => expect(here()).toBe("Draft"));
  });

  it("takes nothing as the page opens, or from a person who is elsewhere", async () => {
    const { rerender } = render(<View view={undefined} />);
    rerender(<View view="form" />);
    await new Promise((done) => setTimeout(done));
    expect(document.activeElement).toBe(document.body);
    const other = document.body.appendChild(document.createElement("button"));
    other.focus();
    rerender(<View view="draft" />);
    await new Promise((done) => setTimeout(done));
    expect(document.activeElement).toBe(other);
    other.remove();
  });
});
