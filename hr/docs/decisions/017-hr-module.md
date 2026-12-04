# 017 — The HR module keeps personal and payroll data, apart from the registry and away from the agents

Date: 2026-11-10. Status: accepted (owner's instruction: integrate an HRMS into the platform).

## Context
The staff registry (`hrapp/apps/staff`) deliberately never stores a passport, PINFL, birth date, home address, salary or
photo: it exists so agents can answer "who works where" without touching personal data. An HRMS cannot work under that
rule — its Employees, Payroll and Payslip modules are exactly that data.

## Decision
- The HRMS lives in its own app `hrapp/apps/hr`. Personal data (`hr_personal_info`, `hr_employee_address`,
  `hr_emergency_contact`), bank details and salaries (`hr_payroll_profile`, `hr_payroll_record`, `hr_payslip*`) are in
  the HR tables only. `staff.Employee` stays as it is and stays the only employee table agents read directly.
- Each HR section has its own permission pair `hr.<section>.view|edit`; scope ALL/TEAM/SELF is applied in code; outside
  the scope the answer is 404. Reveal of a full bank account number needs `hr.bank_info.edit` and is audited.
- Agents reach HR data only through capability contracts that return aggregates and names (`timeoff`, `payroll_summary`,
  `attendance`); no contract returns a phone, bank, passport or per-person salary field, and a test checks it.
- The HR pages are served by Django at `/hr` behind the platform's own sign-in, session and CSP; the CSP is not relaxed.

## Consequences
One sign-in, one database per company, one audit trail. The privacy promise moves from "the platform never stores
salaries" to "agents never see them" — which is what clients actually ask for. docs/staff.md and data-and-security.md
must say so (follow-up).
