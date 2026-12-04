/* A number tile, as the platform's Sales pages draw it (sales/parts.tsx where a company has them), brought here alone
   for the Marketing pages: its name, the number counting up, a line under it. */
import type { ReactNode } from "react";
import { CountUp } from "../../../components/CountUp";

export function Tile({ label, value, sub, id }: { label: string; value: string; sub?: ReactNode; id?: string }) {
  return (
    <div className="kpi" id={id}>
      <div className="label">{label}</div>
      <div className="value"><CountUp text={value} /></div>
      <div className="sub">{sub}</div>
    </div>
  );
}
