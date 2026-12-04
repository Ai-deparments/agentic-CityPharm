import { describe, expect, it } from "vitest";
import { META } from "../../../test/monitor";
import { makeFormat } from "../format";
import { texts } from "../texts";
import { AGAIN, BOARD, group, KITCHEN, NEW_GROUP, PAGE } from "./fixtures";
import { addedText, answersText, approveBody, firstPick, groupName, offered, showsBot } from "./logic";

const t = texts.en;
const f = makeFormat("en", t, META, () => Date.parse(META.now));

describe("the Groups reckoning", () => {
  it("names a group by its title, else by its chat id", () => {
    expect(groupName(NEW_GROUP, t)).toBe("HR jamoasi");
    expect(groupName(AGAIN, t)).toBe("Group -1005");
    expect(groupName(group("-7", { title: "   " }), texts.uz)).toBe("Guruh -7");
  });

  it("offers the departments a group's bot reaches, in the company's order; an unknown bot offers none", () => {
    expect(offered(PAGE, "main").map((d) => d.id)).toEqual(["leadership", "hr"]);
    expect(offered(PAGE, "hr").map((d) => d.id)).toEqual(["hr"]);
    expect(offered(PAGE, "gone")).toEqual([]);
  });

  it("opens the dialog on the group's department and agent, when its bot still offers them", () => {
    expect(firstPick(NEW_GROUP, PAGE)).toEqual({ dept: null, agent: null });
    expect(firstPick(AGAIN, PAGE)).toEqual({ dept: "hr", agent: "hr.recruiter" });
    expect(firstPick(BOARD, PAGE)).toEqual({ dept: "leadership", agent: null });
    expect(firstPick(group("-1", { department: "bi" }), PAGE)).toEqual({ dept: null, agent: null });    // not reached
    expect(firstPick(group("-1", { department: "hr", agent: "bi.bi" }), PAGE)).toEqual({ dept: "hr", agent: null });
    expect(firstPick(group("-1", { department: "leadership", agent: "leadership.coo" }), PAGE))
      .toEqual({ dept: "leadership", agent: null });                                      // one agent: no choice
  });

  it("sends the group, the department and the agent picked; refuses without a department", () => {
    expect(approveBody(NEW_GROUP, { dept: "hr", agent: "hr.recruiter" }, PAGE, "Choose."))
      .toEqual({ chat: "-1001", front: "main", department: "hr", agent: "hr.recruiter" });
    expect(approveBody(NEW_GROUP, { dept: "hr", agent: null }, PAGE, "Choose."))
      .toEqual({ chat: "-1001", front: "main", department: "hr", agent: null });
    expect(approveBody(NEW_GROUP, { dept: "leadership", agent: "hr.recruiter" }, PAGE, "Choose.").agent).toBeNull();
    expect(() => approveBody(NEW_GROUP, { dept: null, agent: null }, PAGE, "Choose.")).toThrow("Choose.");
    expect(() => approveBody(NEW_GROUP, { dept: "bi", agent: null }, PAGE, "Choose.")).toThrow("Choose.");
  });

  it("says who answers, with the ids when the server sent no names", () => {
    expect(answersText(KITCHEN, t)).toBe("Answers: HR · Recruiter · Rauf");
    expect(answersText(BOARD, t)).toBe("Answers: Leadership");
    expect(answersText(group("-1", { department: "hr", agent: "hr.head" }), t)).toBe("Answers: hr · hr.head");
  });

  it("says who added the bot and when, with only what is known", () => {
    expect(addedText(NEW_GROUP, t, f)).toBe("Added by Jasur Tursunov (@jasur_t) · 100, 5 min ago");
    expect(addedText(group("-1", { added_at: "2026-10-08T07:00:00+00:00" }), t, f)).toBe("Added 2 h ago");
    expect(addedText(group("-1", { added_by: "Dilnoza" }), t, f)).toBe("Added by Dilnoza");
    expect(addedText(AGAIN, t, f)).toBe("");
  });

  it("names the bot unless the company has only this one", () => {
    expect(showsBot(NEW_GROUP, PAGE)).toBe(true);
    const one = { ...PAGE, fronts: [PAGE.fronts[0]] };
    expect(showsBot(NEW_GROUP, one)).toBe(false);
    expect(showsBot(AGAIN, one)).toBe(true);                                             // a bot no longer listed
  });
});
