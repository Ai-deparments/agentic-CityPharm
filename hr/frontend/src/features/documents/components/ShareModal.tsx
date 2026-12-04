import { useEffect, useMemo, useState } from "react";
import { X } from "lucide-react";
import { toast } from "sonner";
import { Button, Modal, RadioCard, RadioCardGroup, Select } from "@/components/ui";
import { DEPARTMENTS, OFFICES } from "@/data/people";
import { tEnum, useT } from "@/i18n";
import { cn } from "@/lib/cn";
import { EMPLOYEE_GROUPS, SHARE_SCOPES, type DocumentFolder, type ShareScope } from "../data/types";
import { useShareFolder } from "../api/hooks";

const optionsFor = (scope: ShareScope): readonly string[] => {
  switch (scope) {
    case "department":
      return DEPARTMENTS;
    case "offices":
      return OFFICES;
    case "employee-group":
      return EMPLOYEE_GROUPS;
    default:
      return [];
  }
};

const ADD_KEY = { everyone: null, department: "documents.share.addDepartment", offices: "documents.share.addOffice", "employee-group": "documents.share.addGroup" } as const;

/** Singular noun for counts / validation ("bo'lim", "ofis", "guruh"). */
export const shareUnit = (scope: ShareScope) => tEnum("documents.scopeUnit", scope);

export interface ShareModalProps {
  folder: DocumentFolder | null;
  onClose: () => void;
}

/** Frame 81: "Share With" — four radio cards, a bordered chip box, centred Cancel / Share Now. */
export function ShareModal({ folder, onClose }: ShareModalProps) {
  const t = useT();
  const share = useShareFolder();
  const [scope, setScope] = useState<ShareScope>("everyone");
  const [targets, setTargets] = useState<readonly string[]>([]);

  useEffect(() => {
    if (folder) {
      setScope(folder.share.scope);
      setTargets(folder.share.targets);
    }
  }, [folder]);

  const options = optionsFor(scope);
  const remaining = useMemo(() => options.filter((o) => !targets.includes(o)), [options, targets]);
  const unit = shareUnit(scope);
  const addKey = ADD_KEY[scope];
  const addLabel = addKey ? t(addKey) : "";

  const changeScope = (next: ShareScope) => {
    setScope(next);
    setTargets(next === folder?.share.scope ? folder.share.targets : next === "everyone" ? [] : optionsFor(next).slice(0, next === "employee-group" ? 5 : 2));
  };

  const submit = () => {
    if (!folder) return;
    if (scope !== "everyone" && targets.length === 0) {
      toast.error(t("documents.share.chooseAtLeastOne", { unit }));
      return;
    }
    share.mutate(
      { id: folder.id, share: { scope, targets } },
      {
        onSuccess: () => {
          toast.success(t("documents.toast.folderShared"), {
            description:
              scope === "everyone"
                ? t("documents.toast.folderSharedEveryone", { name: folder.name })
                : t("documents.toast.folderSharedCount", { name: folder.name, count: targets.length, unit }),
          });
          onClose();
        },
        onError: (error) => toast.error(t("documents.toast.folderShareFailed"), { description: error.message }),
      },
    );
  };

  return (
    <Modal open={Boolean(folder)} onOpenChange={(open) => !open && !share.isPending && onClose()} title={t("documents.share.title")} size="xl" align="center">
      <div className="flex flex-col gap-4">
        <RadioCardGroup value={scope} onValueChange={changeScope} columns={4} aria-label={t("documents.share.scopeAria")}>
          {SHARE_SCOPES.map((value) => (
            <RadioCard key={value} value={value} label={tEnum("documents.scope", value)} />
          ))}
        </RadioCardGroup>

        {scope === "everyone" ? (
          <p className="rounded-control border border-line px-4 py-4 text-left text-sm font-medium text-ink-2">{t("documents.share.everyoneHint")}</p>
        ) : (
          <div className={cn("flex flex-col gap-3 rounded-control border border-line p-3 text-left", targets.length === 0 && "border-dashed")}>
            {targets.length > 0 ? (
              <ul className="flex flex-wrap gap-2" aria-label={t("documents.share.selectedAria", { scope: tEnum("documents.scope", scope) })}>
                {targets.map((target) => (
                  <li key={target} className="inline-flex h-9 items-center gap-1.5 rounded-sm bg-subtle pl-2 pr-3 text-xs font-medium text-ink">
                    <button
                      type="button"
                      aria-label={t("documents.share.removeTarget", { target })}
                      onClick={() => setTargets((prev) => prev.filter((item) => item !== target))}
                      className="grid size-5 place-items-center rounded-sm text-ink-3 transition-colors duration-150 hover:bg-line hover:text-ink"
                    >
                      <X className="size-3.5" strokeWidth={2} aria-hidden />
                    </button>
                    {target}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="px-1 text-xs font-medium text-ink-3">{t("documents.share.nobodySelected", { unit })}</p>
            )}
            <Select
              size="sm"
              aria-label={addLabel}
              placeholder={remaining.length === 0 ? t("documents.share.allAdded") : addLabel}
              value=""
              disabled={remaining.length === 0}
              options={remaining.map((value) => ({ value, label: value }))}
              onValueChange={(value) => value && setTargets((prev) => (prev.includes(value) ? prev : [...prev, value]))}
              className="w-[260px]"
            />
          </div>
        )}

        <div className="mt-2 flex justify-center gap-4">
          <Button variant="secondary" className="min-w-[150px]" size="md" onClick={onClose} disabled={share.isPending}>
            {t("common.action.cancel")}
          </Button>
          <Button className="min-w-[150px]" size="md" onClick={submit} loading={share.isPending}>
            {t("documents.share.submit")}
          </Button>
        </div>
      </div>
    </Modal>
  );
}
