import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { LineText } from "./SellerDesk";
import { sellerTexts } from "./texts";
import type { Line } from "./types";

const s = sellerTexts.en;

function line(text: string, media: { kind: string }[] = []): Line {
  return { id: 1, dir: "in", author: "customer", kind: "dm", text, at: 0, media, error: null, staff: null } as unknown as Line;
}

function shown(m: Line, rich = false) {
  const { container } = render(<LineText m={m} s={s} rich={rich} />);
  return {
    text: container.querySelector(".sd-msg-text")?.textContent ?? null,
    notes: [...container.querySelectorAll("details.sd-note")].map((d) => ({
      open: d.hasAttribute("open"), summary: d.querySelector("summary")!.textContent, said: d.querySelector("div")!.textContent })),
  };
}

describe("a line's words", () => {
  it("leave out a bare note when the picture or the voice itself is shown above", () => {
    expect(shown(line("[rasm]", [{ kind: "image" }]))).toEqual({ text: null, notes: [] });
    expect(shown(line("[ovozli xabar]", [{ kind: "audio" }]))).toEqual({ text: null, notes: [] });
    expect(shown(line("[rasm]", [{ kind: "photo" }]), true)).toEqual({ text: null, notes: [] });   // the seller's own
  });

  it("fold what was heard or seen under Details, closed until pressed, on every channel", () => {
    expect(shown(line("[ovozli xabar: «Salom»]", [{ kind: "voice" }]))).toEqual(
      { text: null, notes: [{ open: false, summary: "Details", said: "Salom" }] });
    expect(shown(line("[rasm: «A shop facade, the letters NON»] narxi qancha?", [{ kind: "image" }]))).toEqual(
      { text: "narxi qancha?", notes: [{ open: false, summary: "Details", said: "A shop facade, the letters NON" }] });
  });

  it("keep a note whose picture is not shown, and every other word", () => {
    expect(shown(line("[rasm]"))).toEqual({ text: "[rasm]", notes: [] });
    expect(shown(line("Salom, [video] ko'ring", [{ kind: "image" }])).text).toBe("Salom, [video] ko'ring");
  });
});
