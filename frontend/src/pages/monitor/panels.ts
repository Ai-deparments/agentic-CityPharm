/* Each department's own pages (its panels), listed under its name in the menu's Departments (NavDepartments): the
   pages its team works on, a sales department's dashboard, HR's own tools. A company's build adds them here by the
   department's id and the views' names (route.ts VIEWS). Someone sees only the panels their permissions open
   (route.ts GATES). The AI staff of each department have their own group (NavAgents). */
import { MARKETING_VIEWS, type View } from "./route";

/* Marketing works on its brands' Instagram analytics, the seller desk's messages and the brands' connections
   (docs/marketing.md → Marketing pages). */
export const DEPARTMENT_PANELS: Readonly<Record<string, readonly View[]>> = { marketing: MARKETING_VIEWS };
