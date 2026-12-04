/* The department groups of the menu (Taʼminot, HR, Kamera): closed until opened, open by themselves while one of their
   pages is shown, and the browser remembers which the person left open. */
import { act } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { renderMonitor } from "../../test/monitor";
import { ORG } from "./fixtures";
import { GROUPS_KEY } from "./Nav";

const head = (id: string) => document.getElementById(`nav-${id}-btn`)!;
const group = (id: string) => document.querySelector<HTMLElement>(`#nav .nav-grp[data-group="${id}"]`)!;

function go(hash: string) {
  act(() => {
    window.history.pushState(null, "", `/${hash}`);
    window.dispatchEvent(new PopStateEvent("popstate"));
  });
}

describe("the menu's department groups", () => {
  it("start closed, unfold on a click and are remembered", async () => {
    localStorage.removeItem(GROUPS_KEY);
    await renderMonitor("#live", ORG);
    for (const id of ["taminot", "hr", "kamera"]) {
      expect(head(id)).toHaveAttribute("aria-expanded", "false");
      expect(group(id).querySelector(".nav-grp-body")).toHaveAttribute("inert");
    }
    await userEvent.click(head("kamera"));
    expect(head("kamera")).toHaveAttribute("aria-expanded", "true");
    expect(group("kamera").querySelector(".nav-grp-body")).not.toHaveAttribute("inert");
    expect(group("kamera").querySelectorAll("a")).toHaveLength(2);
    expect(JSON.parse(localStorage.getItem(GROUPS_KEY)!)).toEqual(["kamera"]);
    await userEvent.click(head("kamera"));
    expect(head("kamera")).toHaveAttribute("aria-expanded", "false");
    expect(JSON.parse(localStorage.getItem(GROUPS_KEY)!)).toEqual([]);
  });

  it("opens the group of the page shown", async () => {
    localStorage.removeItem(GROUPS_KEY);
    await renderMonitor("#live", ORG);
    go("#taminot-order");
    expect(head("taminot")).toHaveAttribute("aria-expanded", "true");
    expect(head("hr")).toHaveAttribute("aria-expanded", "false");
    expect(group("taminot").querySelector('a[aria-current="page"]')).toHaveAttribute("href", "#taminot-order");
  });
});
