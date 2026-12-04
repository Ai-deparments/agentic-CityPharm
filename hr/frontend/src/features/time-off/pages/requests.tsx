// «Soʻrovlar» (03.12): every request HR can see, the waiting ones first with «Tasdiqlash / Rad etish» in the row,
// and «Taʼtil qoʻshish» — HR enters someone's leave itself, already approved.
import { useState } from "react";
import { Plus } from "lucide-react";
import { Page } from "@/components/shared";
import { Button } from "@/components/ui";
import { useT } from "@/i18n";
import { useSession } from "@/lib/session";
import { useLeaveTypes } from "../api/queries";
import { RequestFormDrawer } from "../components/request-form-drawer";
import { RequestsCard } from "../components/requests-card";

export function RequestsPage() {
  const t = useT();
  const [adding, setAdding] = useState(false);
  const types = useLeaveTypes();
  const me = useSession((state) => state.me);
  const canAdd = Boolean(me?.can("hr.time_off.edit"));
  return (
    <Page>
      <RequestsCard
        title={t("time-off.page.requests")}
        subtitle={t("time-off.page.requestsHint")}
        csvName="time-off-requests.csv"
        scope="all"
        decide
        extraAction={
          canAdd ? (
            <Button leadingIcon={<Plus />} onClick={() => setAdding(true)}>
              {t("time-off.list.addLeave")}
            </Button>
          ) : null
        }
      />
      <RequestFormDrawer open={adding} onOpenChange={setAdding} types={types.data} forEmployee />
    </Page>
  );
}
