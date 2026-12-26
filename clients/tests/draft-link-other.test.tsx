/** A draft opened straight by a link still mentions another of your drafts (#1573). */
import { cleanup, render, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { useOtherDrafts, type ReadOwn } from "../src/dashboard/draft-memory";

afterEach(cleanup);

function Probe(props: { readonly following: boolean; readonly read: ReadOwn }) {
  const drafts = useOtherDrafts(props.following, props.read);
  const other = drafts.line("91", () => undefined).otherDraft?.(0);
  return <p>{other?.name ?? "none"}</p>;
}

const league = {
  draftId: "92",
  draftStart: null,
  formatName: "",
  guillotine: false,
  lastSeason: false,
  leagueId: "2",
  name: "Family",
  previousLeagueId: null,
  season: null,
  status: "drafting",
  teams: 10,
};

describe("another draft on a page opened by a link", () => {
  it("reads the leagues once while following, and names the one that is on", async () => {
    const read = vi.fn(() => Promise.resolve([league]));
    const { container, rerender } = render(<Probe following read={read} />);
    await waitFor(() => expect(container.textContent).toBe("Family"));
    rerender(<Probe following read={read} />);
    expect(read).toHaveBeenCalledTimes(1);
  });

  it("asks nothing before a draft is followed", () => {
    const read = vi.fn(() => Promise.resolve([league]));
    render(<Probe following={false} read={read} />);
    expect(read).not.toHaveBeenCalled();
  });
});
