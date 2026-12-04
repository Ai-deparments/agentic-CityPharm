// Where a row came from (02.12: Odoo is HR's main source). The server marks every row it lists: `source` "odoo" (it
// has an Odoo link) or "manual" (added by hand here), `locked` — the fields Odoo owns on it (the API refuses them with
// 409 odoo.owned; "*" = all), `odooArchived` — archived or deleted in Odoo, kept here for a person to decide.
import { Badge } from "@/components/ui";
import { useT } from "@/i18n";

export interface SourceMark {
  source?: "odoo" | "manual";
  locked?: string[];
  odooArchived?: boolean;
}

/** True when Odoo owns `key` on this row (the field is shown closed with «Odoo’da oʻzgartiriladi»). */
export const isLocked = (mark: SourceMark | null | undefined, key: string) =>
  mark?.source === "odoo" && (mark.locked ?? []).some((k) => k === key || k === "*");

/** A live Odoo row: deleted only by archiving it in Odoo. */
export const fromOdooLive = (mark: SourceMark | null | undefined) => mark?.source === "odoo" && !mark.odooArchived;

/** The row's source as a small pill: Odoo / «Qoʻlda qoʻshilgan» / «Odoo’da arxivda». Nothing before the server says. */
export function SourceBadge({ mark, className }: { mark: SourceMark | null | undefined; className?: string }) {
  const t = useT();
  if (!mark?.source) return null;
  if (mark.source === "odoo" && mark.odooArchived)
    return (
      <Badge tone="danger" size="sm" caps={false} className={className} title={t("common.source.archivedTip")}>
        {t("common.source.odooArchived")}
      </Badge>
    );
  if (mark.source === "odoo")
    return (
      <Badge tone="info" size="sm" caps={false} className={className} title={t("common.source.odooTip")}>
        {t("common.source.odoo")}
      </Badge>
    );
  return (
    <Badge tone="warn" size="sm" caps={false} className={className} title={t("common.source.manualTip")}>
      {t("common.source.manual")}
    </Badge>
  );
}
