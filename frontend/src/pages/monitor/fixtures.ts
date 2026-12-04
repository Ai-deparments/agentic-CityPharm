/* The fictional company by department, for the sidebar's and the department and agent pages' tests: its AI staff with
   a persona and a role, and each agent's numbers for the range as the server sends them with the KPIs. */
import { META, STATS } from "../../test/monitor";
import type { AgentNumbers, Meta, Stats } from "./types";

export const ORG_META: Meta = {
  ...META,
  agents: {
    "leadership.coo": { ...META.agents["leadership.coo"], role: "Runs the company day to day" },
    "bi.bi": META.agents["bi.bi"],
    "hr.hr": META.agents["hr.hr"],
    "hr.recruiter": { name: "Recruiter", persona: "Rauf", role: "Finds and screens candidates", tier: "T2", model: null,
      department: "hr", kind: null },
  },
};

/** One agent's numbers: nothing, unless a test says. */
export function numbers(agent: string, more: Partial<AgentNumbers> = {}): AgentNumbers {
  return { agent, questions: 0, answered: 0, failed: 0, refused: 0, flagged: 0, cost: 0, ...more };
}

/** Leadership 4 questions, Analytics none (its analyst only worked for others), HR 5 (one failed, one refused). */
export const ORG_STATS: Stats = {
  ...STATS, questions: 9, answered: 7, failed: 1, refused: 1, flagged: 2, cost: 0.17,
  agents: [
    numbers("bi.bi", { cost: 0.02 }),
    numbers("hr.hr", { questions: 3, answered: 2, failed: 1, refused: 1, flagged: 1, cost: 0.05 }),
    numbers("hr.recruiter", { questions: 2, answered: 2 }),
    numbers("leadership.coo", { questions: 4, answered: 3, flagged: 1, cost: 0.1 }),
  ],
};

/** The pretend server's answers with this company and these numbers. */
export const ORG = { "GET /api/monitor/meta": { body: ORG_META }, "GET /api/monitor/stats": { body: ORG_STATS } };
