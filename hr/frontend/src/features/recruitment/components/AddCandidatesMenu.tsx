import { ChevronDown, FileUp, UserPlus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { useT } from "@/i18n";

export interface AddCandidatesMenuProps {
  onAddManually: () => void;
  onBulkUpload: () => void;
}

/** "Add Candidates ⌄" — the menu itself is never shown in the reference; its two items come from frames 71 and 72. */
export function AddCandidatesMenu({ onAddManually, onBulkUpload }: AddCandidatesMenuProps) {
  const t = useT();
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button trailingIcon={<ChevronDown />}>{t("recruitment.detail.addCandidates")}</Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent className="min-w-[220px]">
        <DropdownMenuItem icon={<UserPlus />} onSelect={onAddManually}>
          {t("recruitment.detail.addManually")}
        </DropdownMenuItem>
        <DropdownMenuItem icon={<FileUp />} onSelect={onBulkUpload}>
          {t("recruitment.detail.bulkUpload")}
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
