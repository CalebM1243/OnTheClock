import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { NO_CONNECTION, OUR_SIDE, readableDetail } from "../src/site/problem-words";
import { plainProblem, Problem, ProblemRow } from "../src/site/Problem";

afterEach(cleanup);

describe("what a failed read says", () => {
  it("keeps the status for a report and never the server's trouble", () => {
    expect(plainProblem("The server answered 500. Try again soon.")).toEqual({
      sentence: OUR_SIDE,
      code: "Error 500",
      offline: false,
    });
    expect(plainProblem("Couldn't reach the server. Try again in a moment.")).toEqual({
      sentence: NO_CONNECTION,
      code: null,
      offline: true,
    });
    expect(plainProblem("We couldn't find that draft.").sentence).toBe(
      "We couldn't find that draft.",
    );
  });

  it("shows a refusal the server wrote for people, and nothing from a fault", () => {
    expect(readableDetail(503, "Your account was kept.")).toBe("Your account was kept.");
    for (const [status, detail] of [
      [500, "Internal Server Error"],
      [503, "the server's models folder has no archetypes.json"],
      [422, 'Traceback (most recent call last): File "/app/x.py"'],
      [502, "upstream said no"],
      [404, 5],
      [404, "x".repeat(301)],
    ] as const)
      expect(readableDetail(status, detail)).toBeNull();
  });
});

describe("the block and the row", () => {
  it("draws one alert with one button, amber only when it is the page's action", () => {
    const again = vi.fn();
    render(<Problem page what="this week" message="The server answered 500." onRetry={again} />);
    const alert = screen.getByRole("alert");
    expect(alert.textContent).toContain("We couldn't load this week");
    expect(alert.textContent).toContain("Error 500");
    const button = screen.getByRole("button", { name: "Try again" });
    expect(button.getAttribute("data-kind")).toBe("primary");
    fireEvent.click(button);
    expect(again).toHaveBeenCalledTimes(1);
  });

  it("names the part that didn't load", () => {
    render(<ProblemRow part="Waiver moves" onRetry={() => undefined} />);
    expect(screen.getByRole("alert").textContent).toContain("Waiver moves didn't load.");
  });
});
