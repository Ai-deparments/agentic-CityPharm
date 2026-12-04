// OWNER: Agent 01. Merges every module dictionary into the single Uzbek message table.
// Add a module file here once; module owners edit only their own file.
import { common } from "./common";
import { shell } from "./shell";
import { components } from "./components";
import { auth } from "./auth";
import { onboarding } from "./onboarding";
import { home } from "./home";
import { employees } from "./employees";
import { attendance } from "./attendance";
import { timeOff } from "./time-off";
import { payroll } from "./payroll";
import { payslip } from "./payslip";
import { recruitment } from "./recruitment";
import { documents } from "./documents";
import { checklists } from "./checklists";
import { settings } from "./settings";
import { news } from "./news";
import { notifications } from "./notifications";
import { messages } from "./messages";
import { reports } from "./reports";
import { helpCenter } from "./help-center";
import { payrollV2 } from "./payroll-v2";
import { yollash } from "./yollash";
import { payrollSheet } from "./payroll-sheet";
import { smena } from "./smena";
import { reyting } from "./reyting";
import { grafik } from "./grafik";
import { tuzilma } from "./tuzilma";
import { karta } from "./karta";
import { jonli } from "./jonli";
import { hh } from "./hh";
import { zaxira } from "./zaxira";

export const uz = {
  ...common,
  ...shell,
  ...components,
  ...auth,
  ...onboarding,
  ...home,
  ...employees,
  ...attendance,
  ...timeOff,
  ...payroll,
  ...payslip,
  ...recruitment,
  ...documents,
  ...checklists,
  ...settings,
  ...news,
  ...notifications,
  ...messages,
  ...reports,
  ...helpCenter,
  ...payrollV2,
  ...yollash,
  ...payrollSheet,
  ...smena,
  ...reyting,
  ...grafik,
  ...tuzilma,
  ...karta,
  ...jonli,
  ...hh,
  ...zaxira,
} as const;

export type UzMessageKey = keyof typeof uz;
