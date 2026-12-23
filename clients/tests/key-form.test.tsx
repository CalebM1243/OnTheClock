import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { KeyForm } from "../src/site/KeyForm";

afterEach(cleanup);

describe("the shared access-key form", () => {
  it("asks for a key, trims it and hands it on", () => {
    const onKey = vi.fn();
    render(<KeyForm wrongKey={false} onKey={onKey} />);
    expect(
      screen.getByText("This page is open to invited users. Enter your access key."),
    ).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
    fireEvent.input(screen.getByLabelText("Access key"), { target: { value: "  otc_abc " } });
    fireEvent.click(screen.getByRole("button", { name: "Use this key" }));
    expect(onKey).toHaveBeenCalledWith("otc_abc");
  });

  it("does nothing for an empty key", () => {
    const onKey = vi.fn();
    render(<KeyForm wrongKey={false} onKey={onKey} />);
    fireEvent.click(screen.getByRole("button", { name: "Use this key" }));
    expect(onKey).not.toHaveBeenCalled();
  });

  it("says a key was turned away", () => {
    render(<KeyForm wrongKey onKey={() => undefined} />);
    expect(screen.getByRole("alert").textContent).toContain("That key didn't work");
  });
});
