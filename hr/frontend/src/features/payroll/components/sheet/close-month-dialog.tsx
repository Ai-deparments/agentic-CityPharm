// "Oyni yopish" in three steps so it never happens by accident: 1) the preview (totals by column, people, branches,
// "it goes to finance" acknowledged) → 2) "are you sure?" → 3) the month's name typed. The server checks the word and the
// acknowledgement again; the totals shown are the server's (close-preview), the same the archive and finance get.
import { useState } from "react";
import { toast } from "sonner";
import { Alert, Button, Checkbox, Field, Input, Modal } from "@/components/ui";
import { useLocaleStore, useT } from "@/i18n";
import { formatInteger } from "@/lib/format";
import { type Sheet, useCloseMonth, useClosePreview } from "../../api/sheet-api";
import { errorText, formatCell } from "../../pages/salary-sheet-page";

// the same words the server takes (sheet.close_month): the Uzbek name, the Russian one or YYYY-MM
function accepted(word: string, uz: string, sheet: Sheet) {
  const w = word.trim().toLowerCase();
  return w !== "" && (w === uz || w === sheet.month || w === sheet.label.ru.split(" ")[0].toLowerCase());
}

const MAIN = ["oklad", "ushlanma", "oklad_davomat", "bonus", "kpi", "karta", "naqd", "qolga"];

export function CloseMonthDialog({ sheet, onClose }: { sheet: Sheet; onClose: () => void }) {
  const t = useT();
  const locale = useLocaleStore((s) => s.locale);
  const preview = useClosePreview(sheet.month, true);
  const close = useCloseMonth();
  const [step, setStep] = useState(1);
  const [ack, setAck] = useState(false);
  const [word, setWord] = useState("");
  const p = preview.data;
  const label = locale === "ru" ? sheet.label.ru : sheet.label.uz;
  const cols = p ? p.columns.filter((c) => MAIN.includes(c.key) || c.custom) : [];
  const confirm = () =>
    close.mutate(
      { month: sheet.month, confirm: word.trim(), acknowledged: ack },
      {
        onSuccess: () => {
          toast.success(t("payrollSheet.closeDlg.done", { month: label }));
          onClose();
        },
        onError: (e) => toast.error(errorText(e, t("payrollV2.error.generic"))),
      },
    );
  return (
    <Modal
      open
      size={step === 1 ? "lg" : "md"}
      onOpenChange={(o) => !o && onClose()}
      title={step === 2 ? t("payrollSheet.closeDlg.sureTitle") : t("payrollSheet.closeDlg.title", { month: label })}
      description={`${t("payrollSheet.closeDlg.step", { n: step })}${step === 1 ? ` · ${t("payrollSheet.closeDlg.previewDesc")}` : ""}`}
      footer={
        <>
          <Button type="button" variant="outline" onClick={() => (step === 1 ? onClose() : setStep(step - 1))}>
            {step === 1 ? t("payrollV2.action.cancel") : t("payrollSheet.closeDlg.back")}
          </Button>
          {step < 3 ? (
            <Button type="button" disabled={!p || !ack} onClick={() => setStep(step + 1)}>
              {t("payrollSheet.closeDlg.next")}
            </Button>
          ) : (
            <Button type="button" variant="danger" loading={close.isPending} disabled={!p || !accepted(word, p.confirmWord, sheet)} onClick={confirm}>
              {t("payrollSheet.closeDlg.confirm")}
            </Button>
          )}
        </>
      }
    >
      {!p ? (
        <div className="h-48 animate-pulse rounded-control bg-subtle" />
      ) : step === 1 ? (
        <div className="flex flex-col gap-4">
          <div className="grid grid-cols-2 gap-x-6 gap-y-1.5 rounded-control border border-line p-4 text-sm sm:grid-cols-2">
            <div className="flex justify-between gap-3">
              <span className="text-ink-2">{t("payrollSheet.closeDlg.people")}</span>
              <span className="font-semibold tabular-nums">{p.count}</span>
            </div>
            {cols.map((c) => (
              <div key={c.key} className="flex justify-between gap-3">
                <span className="text-ink-2">{locale === "ru" ? c.ru : c.uz}</span>
                <span className={c.key === "qolga" ? "font-bold tabular-nums" : "font-semibold tabular-nums"}>{formatCell(c.type, p.totals[c.key])}</span>
              </div>
            ))}
          </div>
          <div>
            <p className="mb-2 text-xs font-semibold text-ink-3">{t("payrollSheet.closeDlg.byFilial")}</p>
            <table className="w-full text-sm">
              <tbody>
                {p.byFilial.map((g) => (
                  <tr key={g.name} className="border-b border-line last:border-0">
                    <td className="py-1.5 text-ink">{g.name}</td>
                    <td className="py-1.5 text-right text-ink-3">{t("payrollSheet.total.people", { count: g.count })}</td>
                    <td className="py-1.5 text-right font-semibold tabular-nums">{formatInteger(Number(g.totals.qolga ?? 0))}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {p.noAttendance > 0 ? <Alert tone="warn">{t("payrollSheet.closeDlg.warnAttendance", { n: p.noAttendance })}</Alert> : null}
          {p.kartaDemo > 0 ? <Alert tone="info">{t("payrollSheet.closeDlg.warnDemo", { n: p.kartaDemo })}</Alert> : null}
          <Checkbox checked={ack} onCheckedChange={setAck} label={t("payrollSheet.closeDlg.ack")} />
        </div>
      ) : step === 2 ? (
        <p className="text-sm leading-6 text-ink-2">
          {t("payrollSheet.closeDlg.sureText", { month: label, count: p.count, total: formatInteger(Number(p.totals.qolga ?? 0)) })}
        </p>
      ) : (
        <Field label={t("payrollSheet.closeDlg.typeWord", { word: p.confirmWord })}>
          <Input autoFocus value={word} onChange={(e) => setWord(e.target.value)} placeholder={p.confirmWord} />
        </Field>
      )}
    </Modal>
  );
}
