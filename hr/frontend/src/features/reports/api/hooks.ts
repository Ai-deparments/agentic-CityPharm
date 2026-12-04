import { keepPreviousData, useMutation, useQuery } from "@tanstack/react-query";
import { toast } from "sonner";
import { t } from "@/i18n";
import { formatInteger } from "@/lib/format";
import type { ReportDefinition, ReportPayload } from "../components/definitions/define-report";
import type { ReportFilters } from "../data/types";
import { exportReport, listReportCatalogue, reportKeys } from "./reports-api";

export function useReportCatalogue() {
  return useQuery({ queryKey: reportKeys.catalogue(), queryFn: listReportCatalogue });
}

/** Rows + chart + summary for one report (and sub-tab). Filter changes keep the previous data visible instead of flashing a skeleton. */
export function useReport(definition: ReportDefinition, filters: ReportFilters, tab: string) {
  return useQuery<ReportPayload>({
    queryKey: reportKeys.rows(definition.key, tab, filters),
    queryFn: () => definition.load(filters, tab),
    placeholderData: keepPreviousData,
  });
}

export function useExportReport() {
  return useMutation({
    mutationFn: ({ fileName, table }: { fileName: string; table: readonly (readonly string[])[] }) => exportReport(fileName, table),
    onSuccess: ({ fileName, rows }) => {
      toast.success(t("common.toast.downloadReady"), { description: t("reports.toast.downloadRows", { fileName, count: formatInteger(rows) }) });
    },
    onError: (error: Error) => {
      toast.error(t("reports.toast.downloadFailed"), { description: error.message });
    },
  });
}
