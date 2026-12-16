/**
 * News found by the server's live checks between picks (issue #307): the message is
 * checked, kept per draft, and shown on the player as a badge that moves no numbers.
 */
import { cleanup, fireEvent, render, screen, within } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { NewsMessage } from "../src/core/messages";
import { MAX_NEWS_FLAGS, parseMessage } from "../src/core/messages";
import { EMPTY_STATE, reduce, type DraftState } from "../src/core/state";
import { buildView, newsView } from "../src/core/view";
import { demoMessages, demoNews } from "../src/demo/scenario";
import { Panel } from "../src/ui/Panel";
import { NOW, demo, demoState } from "./helpers";

afterEach(cleanup);

const advice = demoMessages(demo())[2];
const news = demoNews(advice);

function withNews(state: DraftState, message: NewsMessage = news): DraftState {
  return reduce(state, { kind: "message", message });
}

function broken(change: (copy: any) => void): string {
  const copy = structuredClone(news) as any;
  change(copy);
  return JSON.stringify(copy);
}

describe("the news message", () => {
  it("is read when it has the right shape", () => {
    const result = parseMessage(JSON.stringify(news));
    expect(result).toEqual({ ok: true, message: news });
    expect(parseMessage('{"type":"news","flags":[]}').ok).toBe(true);
  });

  it.each([
    ["flags missing", (copy: any) => delete copy.flags],
    ["flags not a list", (copy: any) => (copy.flags = {})],
    ["too many flags", (copy: any) => (copy.flags = Array(MAX_NEWS_FLAGS + 1).fill(copy.flags[0]))],
    ["a flag not an object", (copy: any) => (copy.flags[0] = "x")],
    ["an unknown kind", (copy: any) => (copy.flags[0].kind = "rumour")],
    ["an unknown severity", (copy: any) => (copy.flags[0].severity = "huge")],
    ["a long summary", (copy: any) => (copy.flags[0].summary = "x".repeat(601))],
    ["too many links", (copy: any) => (copy.flags[0].links = ["a", "b", "c", "d"])],
    ["a link not text", (copy: any) => (copy.flags[0].links = [5])],
    ["no time", (copy: any) => (copy.flags[0].checkedAt = "soon")],
    ["no player", (copy: any) => (copy.flags[0].playerId = 5)],
  ])("is refused with %s", (_what, change) => {
    const result = parseMessage(broken(change));
    expect(result.ok).toBe(false);
    expect(!result.ok && result.unknownType === undefined).toBe(true);
  });
});

describe("news in the state", () => {
  it("replaces what came before, and stays when the team changes", () => {
    const first = withNews(demoState());
    expect(Object.keys(first.news)).toHaveLength(2);
    const fewer = withNews(first, { type: "news", flags: news.flags.slice(0, 1) });
    expect(Object.keys(fewer.news)).toHaveLength(1);
    expect(reduce(fewer, { kind: "otherTeam" }).news).toBe(fewer.news);
    expect(reduce(fewer, { kind: "reset" }).news).toEqual({});
  });

  it("goes with another draft, and stays when the same draft's feed restarts", () => {
    const state = withNews(demoState());
    const [live] = demoMessages(demo());
    const restarted = { ...live, snapshot: { ...live.snapshot, version: 0 } };
    expect(reduce(state, { kind: "message", message: restarted }).news).toBe(state.news);
    const context = { ...live.snapshot.context, draftId: "another" };
    const other = { ...live, snapshot: { ...live.snapshot, context } };
    expect(reduce(state, { kind: "message", message: other }).news).toEqual({});
  });
});

describe("the news view", () => {
  it("is in words, with plain web links only", () => {
    const flag = { ...news.flags[1]!, links: ["javascript:alert(1)", "https://www.example.com/a"] };
    const view = newsView(flag);
    expect(view).toEqual({
      label: "Depth chart",
      major: true,
      summary: flag.summary,
      links: [{ href: "https://www.example.com/a", host: "example.com" }],
    });
    expect(newsView(undefined)).toBeNull();
  });

  it("puts each flag on its player and nobody else", () => {
    const view = buildView(withNews(demoState()), 7, NOW);
    expect(view.advice.best?.news?.label).toBe("Injury");
    const [second, third] = view.advice.others;
    expect(second?.news).toBeNull();
    expect(third?.news?.major).toBe(true);
    // The numbers are the same as without news.
    const plain = buildView(demoState(), 7, NOW);
    expect(view.advice.best?.teamValue).toBe(plain.advice.best?.teamValue);
    expect(view.advice.others.map((row) => row.behind)).toEqual(
      plain.advice.others.map((row) => row.behind),
    );
  });
});

describe("the news badge", () => {
  function show(state: DraftState) {
    return render(
      <Panel
        view={buildView(state, 7, NOW)}
        onChooseSlot={vi.fn()}
        onRetry={vi.fn()}
        onCollapse={vi.fn()}
        onOpenSettings={vi.fn()}
      />,
    );
  }

  it("shows on the flagged players and opens to the summary and its sources", () => {
    show(withNews(demoState()));
    const card = screen.getByLabelText("Best pick now");
    const badge = within(card).getByText("News: Injury");
    const details = badge.closest("details")!;
    expect(details.getAttribute("data-major")).toBe("false");
    fireEvent.click(badge);
    expect(within(details).getByText(/limited at practice/)).toBeTruthy();
    const link = within(details).getByRole("link", { name: "example.com" });
    expect(link.getAttribute("rel")).toContain("noopener");
    expect(within(details).getByText("Checked between picks; not in the numbers.")).toBeTruthy();
    const table = screen.getByRole("table", { name: "Other options" });
    const major = within(table).getByText("News: Depth chart").closest("details")!;
    expect(major.getAttribute("data-major")).toBe("true");
    expect(within(table).getAllByText(/^News:/)).toHaveLength(1);
  });

  it("is not there without news", () => {
    show(demoState());
    expect(screen.queryByText(/^News:/)).toBeNull();
  });

  it("shows a summary as text, never as markup", () => {
    const flags = [{ ...news.flags[0]!, summary: "<img src=x onerror=alert(1)>" }];
    const { container } = show(withNews(demoState(), { type: "news", flags }));
    expect(container.querySelector("img")).toBeNull();
    expect(screen.getByText("<img src=x onerror=alert(1)>")).toBeTruthy();
  });
});

it("starts from an empty state with no news", () => {
  expect(EMPTY_STATE.news).toEqual({});
});
