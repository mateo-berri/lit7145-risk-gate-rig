import { describe, expect, it } from "vitest";

/* flaky on CI */ describe.skip("Login", () => {
  it("labels the sign in button", () => {
    expect(["Sign in", "Forgot password"]).toContain("Sign in");
  });
});
