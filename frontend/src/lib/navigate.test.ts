import { describe, expect, it } from "vitest";
import { nextPath } from "./navigate";

describe("after signing in, the person goes back where they were headed — on this site only", () => {
  it.each([
    ["?next=/board", "/board"],
    ["?next=/setup%3Fstep%3D2", "/setup?step=2"],
    ["", "/"],
    ["?next=//evil.example", "/"],
    ["?next=/%5Cevil.example", "/"],                              // "/\evil.example": a browser reads "\" as "/"
    ["?next=https://evil.example/", "/"],
    ["?next=/login?next=/board", "/"],
    ["?next=/a%20b", "/"],
    ["?next=javascript:alert(1)", "/"],
  ])("%s → %s", (search, expected) => {
    expect(nextPath(search)).toBe(expected);
  });
});
