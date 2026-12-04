// «Ish haqi»: the month's payroll on one card — the sheet's own «Qoʻlga» total (the server reads the same sheet the
// payroll page shows), to the card and in cash, bonus and KPI, the absence deduction, fines, advances, and last month
// for comparison (a percent only when last month had money). Shown only with a payroll right.
import type { ReactNode } from "react";
import { Link } from "react-router";
import { Download, TrendingDown, TrendingUp, Wallet } from "lucide-react";
import { Badge, Button, Card } from "@/components/ui";
import { DistributionBar, SOFT } from "@/components/shared/charts";
import { HelpTip } from "@/components/shared/help-tip";
import { useLocaleStore, useT } from "@/i18n";
import { cn } from "@/lib/cn";
import { formatInteger, formatMoney, formatPercent } from "@/lib/format";
import { sheetExcelUrl, type BoshMoney } from "../api/bosh-api";
import { IconDot, monthText } from "./desk-kit";

function Figure({ label, value, hint, tone, tip }: { label: string; value: ReactNode; hint?: ReactNode; tone?: "bad"; tip?: string }) {
  return (
    <div className="min-w-0 rounded-2xl bg-subtle px-4 py-3">
      <p className="flex min-w-0 items-center gap-1.5 text-xs text-ink-3">
        <span className="truncate">{label}</span>
        {tip ? <HelpTip label={label}>{tip}</HelpTip> : null}
      </p>
      <p className={cn("mt-1 break-words text-[15px] font-bold leading-tight tabular-nums text-ink", tone === "bad" && "text-[var(--chart-bad)]")}>{value}</p>
      {hint ? <p className="mt-0.5 text-xs leading-4 text-ink-3">{hint}</p> : null}
    </div>
  );
}

export function MoneyCard({ money, className }: { money: BoshMoney; className?: string }) {
  const t = useT();
  const locale = useLocaleStore((s) => s.locale);
  const href = `/payroll/employee?month=${money.month}`;
  const delta = money.deltaPercent;
  const up = (delta ?? 0) >= 0;
  const empty = money.count === 0 && money.qolga === 0;

  return (
    <Card padding="none" className={cn("flex min-w-0 flex-col p-5 sm:p-6", className)} aria-labelledby="home-money">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex min-w-0 items-start gap-3">
          <IconDot><Wallet /></IconDot>
          <div className="min-w-0">
            <h2 id="home-money" className="text-lg font-semibold text-ink">{t("home.money.title")}</h2>
            <p className="mt-0.5 text-sm text-ink-3">{monthText(money.label)} · {t("home.money.count", { count: formatInteger(money.count) })}</p>
          </div>
        </div>
        <Badge tone={money.status === "CLOSED" ? "success" : "info"} caps={false}>{t(`home.money.status.${money.status}`)}</Badge>
      </div>

      {empty ? (
        <p className="mt-5 flex-1 rounded-2xl border border-dashed border-line px-5 py-6 text-sm leading-6 text-ink-2">{t("home.money.empty")}</p>
      ) : (
        <>
          <div className="mt-5">
            <p className="flex items-center gap-1.5 text-xs text-ink-3">
              {t("home.money.qolga")}
              <HelpTip label={t("home.money.qolga")}>{t("home.tip.qolga")}</HelpTip>
            </p>
            <p className="mt-1 text-[28px] font-bold leading-9 tabular-nums text-ink">{formatMoney(money.qolga)}</p>
            {delta !== null && money.prev ? (
              <p className="mt-1 flex flex-wrap items-center gap-1.5 text-sm text-ink-2">
                <span className={cn("inline-flex items-center gap-1 font-semibold tabular-nums", up ? "text-[var(--chart-ok)]" : "text-[var(--chart-bad)]")}>
                  {up ? <TrendingUp className="size-4" aria-hidden /> : <TrendingDown className="size-4" aria-hidden />}
                  {up ? "+" : "−"}{formatPercent(Math.abs(delta))}
                </span>
                <span className="text-ink-3">{t("home.money.vsPrev", { month: monthText(money.prev.label) })}</span>
              </p>
            ) : (
              <p className="mt-1 text-sm text-ink-3">{t("home.money.noPrev")}</p>
            )}
          </div>

          <DistributionBar
            className="mt-4"
            ariaLabel={t("home.money.splitAria", { karta: formatMoney(money.karta), naqd: formatMoney(money.naqd) })}
            legend={false}
            items={[
              { key: "karta", label: t("home.money.karta"), value: Math.max(0, money.karta), color: SOFT.brand },
              { key: "naqd", label: t("home.money.naqd"), value: Math.max(0, money.naqd), color: SOFT.okQuiet },
            ]}
          />
          <div className="mt-2 flex flex-wrap justify-between gap-x-4 gap-y-1 text-xs">
            <span className="flex items-center gap-1.5 text-ink-2"><span className="size-2 rounded-full" style={{ background: SOFT.brand }} aria-hidden />{t("home.money.karta")} <b className="font-semibold tabular-nums text-ink">{formatMoney(money.karta)}</b></span>
            <span className="flex items-center gap-1.5 text-ink-2"><span className="size-2 rounded-full" style={{ background: SOFT.okQuiet }} aria-hidden />{t("home.money.naqd")} <b className="font-semibold tabular-nums text-ink">{formatMoney(money.naqd)}</b></span>
          </div>

          <div className="mt-4 grid grid-cols-2 gap-2.5">
            <Figure label={t("home.money.bonus")} value={formatMoney(money.bonus + money.kpi)} tip={t("home.tip.kpi")} />
            <Figure label={t("home.money.ushlanma")} value={formatMoney(money.ushlanma)} tone={money.ushlanma > 0 ? "bad" : undefined} tip={t("home.tip.ushlanma")} />
            <Figure label={t("home.money.fines")} value={formatMoney(money.fines.sum)} hint={t("home.money.fines.count", { count: money.fines.count })} />
            <Figure label={t("home.money.advances")} value={formatMoney(money.advances.issued)} tip={t("home.tip.avans")}
              hint={money.advances.balance > 0 ? t("home.money.advances.balance", { amount: formatMoney(money.advances.balance) }) : undefined} />
          </div>

          {money.prev ? (
            <Link to={`/payroll/employee?month=${money.prev.month}`} className="mt-2.5 flex flex-wrap items-center justify-between gap-x-3 gap-y-1 rounded-2xl border border-line px-4 py-3 text-sm transition-colors duration-150 hover:bg-subtle">
              <span className="text-ink-2">{t("home.money.prevMonth", { month: monthText(money.prev.label) })}</span>
              <span className="flex items-center gap-2">
                <b className="font-semibold tabular-nums text-ink">{formatMoney(money.prev.qolga)}</b>
                <Badge tone={money.prev.status === "CLOSED" ? "success" : "warn"} caps={false}>{t(`home.money.status.${money.prev.status}`)}</Badge>
              </span>
            </Link>
          ) : null}
        </>
      )}

      <div className="mt-auto flex flex-wrap gap-2 pt-5">
        <Button asChild size="sm"><Link to={href}>{t("home.money.open")}</Link></Button>
        {!empty ? <Button asChild size="sm" variant="outline"><a href={sheetExcelUrl(money.month, locale)}><Download aria-hidden />{t("home.money.excel")}</a></Button> : null}
      </div>
    </Card>
  );
}
