/* A Roles page as the server sends it, for the tests (the fictional burger chain of test/monitor.tsx). Three roles:
   Xodim (no agents, attendance), Rekruter (one agent and attendance), Rahbar (everyone and every approval); the
   attendance package is installed. */
import { PAGE as BU } from "../botusers/fixtures";
import type { Role, RolesPage } from "./types";

const NOBODY = { everyone: false, unset: false, departments: [], agents: [], unknown: [] };

export const XODIM: Role = {
  id: "xodim", name: { en: "Employee", uz: "Xodim" }, label: "Employee", ask: NOBODY, approver_for: [],
  features: ["attendance"], holders: { staff: 12, people: 0 },
};
export const REKRUTER: Role = {
  id: "rekruter", name: { en: "Recruiter", uz: "Rekruter" }, label: "Recruiter",
  ask: { ...NOBODY, agents: ["hr.recruiter"] }, approver_for: ["hr"], features: ["attendance", "gone_feature"],
  holders: { staff: 1, people: 0 },
};
export const RAHBAR: Role = {
  id: "rahbar", name: { en: "Manager", uz: "Rahbar" }, label: "Manager", ask: { ...NOBODY, everyone: true },
  approver_for: ["*"], features: [], holders: { staff: 0, people: 0 },
};

export const PAGE: RolesPage = {
  roles: [XODIM, REKRUTER, RAHBAR],
  departments: BU.departments,
  features: [{ id: "attendance", name: "Attendance", package: "attendance-checkin" }],
  starter: [],
  counts: { roles: 3 },
  staff_counted: true,
};

export const EMPTY: RolesPage = {
  ...PAGE, roles: [], counts: { roles: 0 },
  starter: [
    { id: "xodim", name: { en: "Employee", uz: "Xodim" }, label: "Employee", everyone: false, approvals: false, features: ["attendance"] },
    { id: "rahbar", name: { en: "Manager", uz: "Rahbar" }, label: "Manager", everyone: true, approvals: true, features: [] },
  ],
};
