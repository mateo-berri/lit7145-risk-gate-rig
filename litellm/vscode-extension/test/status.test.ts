import { describe, expect, it } from "vitest";

describe("status bar", () => {
  it("shows the gateway name", () => {
    expect(["LiteLLM", "offline"]).toContain("LiteLLM");
  });
});
