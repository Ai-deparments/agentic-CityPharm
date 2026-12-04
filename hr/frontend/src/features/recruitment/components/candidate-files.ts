// Saving a candidate's CV / photo / attachment to the person's computer; a failure (no bytes, no access) is a toast.
import { toast } from "sonner";
import { t } from "@/i18n";
import { downloadCandidateFile, type CandidateFileKind } from "../api/recruitment-api";

export async function saveCandidateFile(candidateId: string, kind: CandidateFileKind, name: string) {
  try {
    await downloadCandidateFile(candidateId, kind, name);
  } catch (error) {
    toast.error(t("recruitment.files.downloadError", { name }), { description: error instanceof Error ? error.message : undefined });
  }
}
