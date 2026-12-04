import { useMemo, useState } from "react";
import { useNavigate } from "react-router";
import { Avatar } from "@/components/ui/avatar";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input, SearchInput } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { DataTable, type DataTableColumn } from "@/components/shared/data-table";
import { EmptyState } from "@/components/shared/empty-state";
import { FilterBar, FilterItem } from "@/components/shared/filter-bar";
import { Page, PageHeader } from "@/components/shared/page";
import { PersonCell } from "@/components/shared/person-cell";
import { tEnum, useT } from "@/i18n";
import type { CardRow, Origin } from "../api/yollash-api";
import { useReserve } from "../api/yollash-hooks";
import { ContactBadge, LoadError, OriginBadge, fullName } from "../components/yollash-ui";

/** Outbound sources only: the bot's own applicants live in the vacancy pipelines and on "Bot arizalari". */
const ORIGINS: Origin[] = ["TELEGRAM", "HH", "SITE"];

/** Recruitment → Rezerv: candidates found in public Telegram channels/groups and hh.uz, not yet in a vacancy. */
export function ReservePage() {
  const t = useT();
  const navigate = useNavigate();
  const [search, setSearch] = useState("");
  const [origin, setOrigin] = useState<Origin | "">("");
  const [city, setCity] = useState("");
  const [skill, setSkill] = useState("");
  const [vacancyId, setVacancyId] = useState("");
  const params = useMemo(() => ({ search, origin, city, skill, vacancyId }), [search, origin, city, skill, vacancyId]);
  const reserve = useReserve(params);
  const cities = reserve.data?.cities ?? [];
  const vacancies = reserve.data?.vacancies ?? [];
  const paused = Boolean(reserve.data?.searchPaused);
  const filtered = Boolean(search || origin || city || skill || vacancyId);

  const clear = () => {
    setSearch("");
    setOrigin("");
    setCity("");
    setSkill("");
    setVacancyId("");
  };

  const columns = useMemo<DataTableColumn<CardRow>[]>(
    () => [
      {
        id: "name",
        header: t("yollash.col.name"),
        accessor: (row) => fullName(row),
        minWidth: 200,
        cell: (row) => <PersonCell name={fullName(row)} secondary={row.key} avatar={<Avatar name={fullName(row)} size="xs" />} />,
      },
      {
        id: "headline",
        header: t("yollash.col.headline"),
        accessor: "headline",
        minWidth: 200,
        cell: (row) => (
          <span className="block max-w-[260px] truncate" title={row.headline}>
            {row.headline || "—"}
          </span>
        ),
      },
      {
        id: "vacancy",
        header: t("yollash.col.job"),
        accessor: (row) => row.vacancyTitle ?? "",
        minWidth: 170,
        cell: (row) => (
          <span className={`block max-w-[200px] truncate ${row.vacancyOpen === false ? "text-ink-3" : ""}`} title={row.matchReason || undefined}>
            {row.vacancyTitle ?? t("yollash.reserve.noVacancy")}
          </span>
        ),
      },
      { id: "city", header: t("yollash.col.city"), accessor: "city", minWidth: 110, cell: (row) => row.city || "—" },
      { id: "origin", header: t("yollash.col.origin"), accessor: "origin", minWidth: 100, cell: (row) => <OriginBadge origin={row.origin} /> },
      {
        id: "skills",
        header: t("yollash.col.skills"),
        accessor: "skills",
        sortable: false,
        minWidth: 180,
        cell: (row) => (
          <span className="block max-w-[220px] truncate text-ink-2" title={row.skills}>
            {row.skills || "—"}
          </span>
        ),
      },
      {
        id: "contact",
        header: t("yollash.col.contact"),
        accessor: (row) => (row.declined ? 0 : row.contactable ? 2 : 1),
        minWidth: 130,
        cell: (row) => <ContactBadge row={row} />,
      },
    ],
    [t],
  );

  return (
    <Page>
      <PageHeader title={t("yollash.reserve.title")} subtitle={t("yollash.reserve.subtitle")} />
      <Card className="flex flex-col gap-6">
        {paused ? <p className="text-sm text-ink-2" role="status">{t("yollash.reserve.paused")}</p> : null}
        <FilterBar>
          <FilterItem width={220}>
            <Select
              aria-label={t("yollash.col.job")}
              value={vacancyId}
              onValueChange={setVacancyId}
              options={[
                { value: "", label: t("yollash.reserve.allVacancies") },
                ...vacancies.map((v) => ({
                  value: v.id === null ? "none" : String(v.id),
                  label: `${v.title ?? t("yollash.reserve.noVacancy")}${v.id !== null && !v.open ? ` · ${t("yollash.reserve.closed")}` : ""} (${v.count})`,
                })),
              ]}
            />
          </FilterItem>
          <FilterItem grow minWidth={260}>
            <SearchInput placeholder={t("yollash.search")} value={search} onValueChange={setSearch} aria-label={t("yollash.search")} />
          </FilterItem>
          <FilterItem width={180}>
            <Select
              aria-label={t("yollash.col.origin")}
              value={origin}
              onValueChange={(value) => setOrigin(value as Origin | "")}
              options={[{ value: "", label: t("yollash.reserve.allOrigins") }, ...ORIGINS.map((value) => ({ value, label: tEnum("yollash.origin", value) }))]}
            />
          </FilterItem>
          <FilterItem width={200}>
            <Select
              aria-label={t("yollash.col.city")}
              value={city}
              onValueChange={setCity}
              options={[{ value: "", label: t("yollash.reserve.allCities") }, ...cities.map((value) => ({ value, label: value }))]}
            />
          </FilterItem>
          <FilterItem width={220}>
            <Input placeholder={t("yollash.reserve.skill")} aria-label={t("yollash.col.skills")} value={skill} onChange={(event) => setSkill(event.target.value)} />
          </FilterItem>
        </FilterBar>
        {reserve.isError ? <LoadError error={reserve.error} onRetry={() => void reserve.refetch()} /> : null}
        <DataTable
          columns={columns}
          data={reserve.data?.items ?? []}
          loading={reserve.isLoading}
          onRowClick={(row) => navigate(`/recruitment/card/${row.id}`)}
          minWidth={940}
          aria-label={t("yollash.reserve.aria")}
          empty={
            <EmptyState
              size="sm"
              title={filtered ? t("yollash.noMatchTitle") : t("yollash.reserve.emptyTitle")}
              description={filtered ? t("yollash.noMatchDescription") : t("yollash.reserve.emptyDescription")}
              action={
                filtered ? (
                  <Button variant="secondary" size="md" onClick={clear}>
                    {t("common.action.clearFilters")}
                  </Button>
                ) : undefined
              }
            />
          }
        />
      </Card>
    </Page>
  );
}
