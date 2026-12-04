// Russian messages: every module of the HR pages. A key with no Russian text yet falls back to Uzbek (`lookup` in
// ../index.ts). Add a module file here once; module owners edit only their own file.
import type { UzMessageKey } from "../uz";
import { attendance } from "./attendance";
import { auth } from "./auth";
import { checklists } from "./checklists";
import { common } from "./common";
import { components } from "./components";
import { documents } from "./documents";
import { employees } from "./employees";
import { helpCenter } from "./help-center";
import { home } from "./home";
import { messages } from "./messages";
import { news } from "./news";
import { notifications } from "./notifications";
import { onboarding } from "./onboarding";
import { payrollSheet } from "./payroll-sheet";
import { payrollV2 } from "./payroll-v2";
import { payroll } from "./payroll";
import { payslip } from "./payslip";
import { recruitment } from "./recruitment";
import { reports } from "./reports";
import { reyting } from "./reyting";
import { grafik } from "./grafik";
import { tuzilma } from "./tuzilma";
import { karta } from "./karta";
import { jonli } from "./jonli";
import { hh } from "./hh";
import { zaxira } from "./zaxira";
import { settings } from "./settings";
import { shell } from "./shell";
import { smena } from "./smena";
import { timeOff } from "./time-off";
import { yollash } from "./yollash";

export const ru: Partial<Record<UzMessageKey, string>> = {
  ...attendance,
  ...auth,
  ...checklists,
  ...common,
  ...components,
  ...documents,
  ...employees,
  ...helpCenter,
  ...home,
  ...messages,
  ...news,
  ...notifications,
  ...onboarding,
  ...payrollSheet,
  ...payrollV2,
  ...payroll,
  ...payslip,
  ...recruitment,
  ...reports,
  ...reyting,
  ...grafik,
  ...tuzilma,
  ...karta,
  ...jonli,
  ...hh,
  ...zaxira,
  ...settings,
  ...shell,
  ...smena,
  ...timeOff,
  ...yollash,
};
