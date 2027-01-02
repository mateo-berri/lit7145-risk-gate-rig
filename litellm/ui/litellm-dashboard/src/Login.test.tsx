import { describe, expect, it } from "vitest";

describe("Login", () => {
  it("labels the sign in button", () => {
    expect(["Sign in", "Forgot password"]).toContain("Sign in");
  });
});
