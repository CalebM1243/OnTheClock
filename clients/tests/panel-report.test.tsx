/** The draft panel's "Report a problem" (issue #1162): one quiet line at the end of every
 * tab's scrolling part, a button beside "Copy diagnostics" when the connection has failed,
 * and no text box: the panel only asks for the report page to be opened. */
import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { EMPTY_STATE, reduce } from "../src/core/state";
import { buildView } from "../src/core/view";
import { Panel, type PanelProps, type TabId } from "../src/ui/Panel";
import { NOW, demoState } from "./helpers";

afterEach(cleanup);

function show(state = demoState(), extra: Partial<PanelProps> = {}) {
  const onReportProblem = vi.fn();
  const handlers = { onChooseSlot: vi.fn(), onRetry: vi.fn(), onReportProblem };
  const result = render(<Panel view={buildView(state, 7, NOW)} {...handlers} {...extra} />);
  return { ...result, onReportProblem };
}

describe("the panel's report line", () => {
  it.each<TabId>(["advice", "odds", "opponents"])(
    "is the last thing in the scrolling part of the %s tab",
    (tab) => {
      const { container, onReportProblem } = show(demoState(), { initialTab: tab });
      const body = container.querySelector(".otc-body");
      const line = body?.querySelector(".otc-report");
      expect(line).not.toBeNull();
      expect(body?.lastElementChild).toBe(line);
      fireEvent.click(screen.getByRole("button", { name: /Report a problem/ }));
      expect(onReportProblem).toHaveBeenCalledOnce();
    },
  );

  it("tells a screen reader that it opens in a new tab, and holds no text box", () => {
    const { container } = show();
    expect(
      screen.getByRole("button", { name: "Report a problem (opens in a new tab)" }),
    ).toBeTruthy();
    expect(container.querySelector("textarea, input")).toBeNull();
  });

  it("is not shown where the page gives no way to open the report page", () => {
    const onChooseSlot = vi.fn();
    const { container } = render(
      <Panel view={buildView(demoState(), 7, NOW)} onChooseSlot={onChooseSlot} onRetry={vi.fn()} />,
    );
    expect(container.querySelector(".otc-report")).toBeNull();
    expect(screen.queryByText(/Report a problem/)).toBeNull();
  });

  it("sits beside Copy diagnostics when the connection has failed", () => {
    const waiting = { phase: "waiting", attempt: 3, retryInMs: 2000, why: "" } as const;
    const lost = reduce(demoState(), { kind: "status", status: waiting, at: NOW - 30_000 });
    const { onReportProblem } = show(lost, { onCopyDiagnostics: () => Promise.resolve(true) });
    const copy = screen.getByText("Copy diagnostics");
    const beside = copy.parentElement?.querySelector("button:not(:first-child)");
    expect(beside?.textContent).toBe("Report a problem");
    fireEvent.click(screen.getAllByText("Report a problem")[0] as HTMLElement);
    expect(onReportProblem).toHaveBeenCalledOnce();
  });

  it("is beside Copy diagnostics on the start screen too, and not twice", () => {
    const stopped = reduce(EMPTY_STATE, {
      kind: "status",
      status: { phase: "stopped", reason: "notFound", detail: "" },
      at: NOW,
    });
    show(stopped, { onCopyDiagnostics: () => Promise.resolve(true) });
    expect(screen.getAllByText("Report a problem")).toHaveLength(1);
  });
});
