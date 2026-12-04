import { act, render } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CountUp } from "./CountUp";

function motion(reduce: boolean) {
  window.matchMedia = vi.fn().mockReturnValue({ matches: reduce }) as unknown as typeof window.matchMedia;
}

afterEach(() => {
  delete (window as { matchMedia?: unknown }).matchMedia;
  vi.useRealTimers();
});

describe("a number that counts up", () => {
  it("is shown as it is where the browser cannot tell, or when less motion was asked for", () => {
    expect(render(<CountUp text="2 596" />).container.textContent).toBe("2 596");
    motion(true);
    expect(render(<CountUp text="2.23 bn" />).container.textContent).toBe("2.23 bn");
  });

  it("starts from nought, keeps how it is written, and ends on its value", async () => {
    motion(false);
    vi.useFakeTimers({ toFake: ["requestAnimationFrame", "cancelAnimationFrame", "performance"] });
    const { container } = render(<CountUp text="1 234 567 so'm" duration={100} />);
    expect(container.textContent).toBe("0 so'm");
    await act(async () => { vi.advanceTimersByTime(50); });
    expect(container.textContent).toMatch(/^\d{1,3}( \d{3})* so'm$/);
    await act(async () => { vi.advanceTimersByTime(200); });
    expect(container.textContent).toBe("1 234 567 so'm");
  });

  it("leaves a text without a number alone", () => {
    motion(false);
    expect(render(<CountUp text="—" />).container.textContent).toBe("—");
  });
});
