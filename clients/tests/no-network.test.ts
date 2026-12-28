/** No test reaches a network (tests/setup.ts). */
import { describe, expect, it, vi } from "vitest";

const address = "https://nowhere.test/api/v1/thing";

describe("a test that asks an address nobody answers", () => {
  it("is refused with the address in the message", async () => {
    await expect(fetch(address)).rejects.toThrow(`Tests have no network: ${address}`);
    await expect(window.fetch("/api/v1/thing")).rejects.toThrow(
      /Tests have no network: http:\/\/localhost:3000\/api\/v1\/thing/,
    );
  });

  it("is refused a turn later, not at once", async () => {
    let turned = false;
    const asked = fetch(address).catch(() => turned);
    turned = true;
    expect(await asked).toBe(true);
  });

  it("is refused through XMLHttpRequest too", async () => {
    const request = new XMLHttpRequest();
    const failed = new Promise((done) => request.addEventListener("error", done));
    request.open("GET", address);
    request.send();
    await failed;
    expect(request.status).toBe(0);
  });

  // `restoreMocks` puts the refusal back after a test that replaced it.
  it("may set its own fetch", async () => {
    vi.spyOn(window, "fetch").mockResolvedValue(new Response("mine"));
    expect(await (await window.fetch(address)).text()).toBe("mine");
  });

  it("finds the refusal again afterwards", async () => {
    await expect(window.fetch(address)).rejects.toThrow("Tests have no network");
  });
});
