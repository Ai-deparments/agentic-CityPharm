// Typed async services for the Documents module, over /api/hr/documents/* (hrapp/apps/hr/documents).
// The server's numeric ids become strings here: the pages keep them in routes and compare them as text.
import { download, fetchFile, get, post, upload, HttpError } from "@/lib/http";
import type { DocumentFile, DocumentFolder, FileKind, FolderInput, FolderSummary, ShareSetting, UploadInput } from "../data/types";

/** Local calendar date as ISO `yyyy-MM-dd` — the same clock the list's date filter uses. */
export const todayIso = () => {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
};

export interface FolderListParams {
  from?: string;
  to?: string;
}

interface WireFolder {
  id: number;
  name: string;
  description: string;
  createdById: string | null;
  createdAt: string;
  share: ShareSetting;
  fileCount: number;
  totalBytes: number;
}

interface WireFile {
  id: number;
  folderId: number | null;
  name: string;
  kind: FileKind;
  sizeBytes: number;
  uploadedById: string | null;
  uploadedAt: string;
}

const toFolder = (row: WireFolder): FolderSummary => ({
  id: String(row.id),
  name: row.name,
  description: row.description,
  createdById: row.createdById ?? "",
  createdAt: row.createdAt,
  share: { scope: row.share.scope, targets: [...row.share.targets] },
  fileCount: row.fileCount,
  totalBytes: row.totalBytes,
});

const toFile = (row: WireFile): DocumentFile => ({
  id: String(row.id),
  folderId: row.folderId === null ? "" : String(row.folderId),
  name: row.name,
  kind: row.kind,
  sizeBytes: row.sizeBytes,
  uploadedById: row.uploadedById ?? "",
  uploadedAt: row.uploadedAt,
});

const at = (id: string) => encodeURIComponent(id);

export async function listFolders(params: FolderListParams = {}): Promise<FolderSummary[]> {
  const { items } = await get<{ items: WireFolder[] }>("documents/folders", { from: params.from, to: params.to });
  return items.map(toFolder);
}

export async function getFolder(id: string): Promise<FolderSummary | null> {
  try {
    return toFolder(await get<WireFolder>(`documents/folders/${at(id)}`));
  } catch (error) {
    if (error instanceof HttpError && error.status === 404) return null;
    throw error;
  }
}

/** The server takes the author from the session; `_createdById` stays for the callers' sake. */
export async function createFolder(input: FolderInput, _createdById?: string): Promise<DocumentFolder> {
  return toFolder(await post<WireFolder>("documents/folders/create", { name: input.name.trim(), description: input.description.trim() }));
}

export async function updateFolder(id: string, patch: Partial<FolderInput>): Promise<DocumentFolder> {
  const body = {
    ...(patch.name !== undefined ? { name: patch.name.trim() } : {}),
    ...(patch.description !== undefined ? { description: patch.description.trim() } : {}),
  };
  return toFolder(await post<WireFolder>(`documents/folders/${at(id)}/update`, body));
}

export async function shareFolder(id: string, share: ShareSetting): Promise<DocumentFolder> {
  const body = { scope: share.scope, targets: share.scope === "everyone" ? [] : [...share.targets] };
  return toFolder(await post<WireFolder>(`documents/folders/${at(id)}/share`, body));
}

export async function deleteFolder(id: string): Promise<void> {
  await post(`documents/folders/${at(id)}/delete`);
}

export async function listFiles(folderId: string): Promise<DocumentFile[]> {
  const { items } = await get<{ items: WireFile[] }>(`documents/folders/${at(folderId)}/files`);
  return items.map(toFile);
}

/** Sends each file's bytes (multipart) to the folder; pdf, docx, xlsx, png and jpg up to 10 MB are accepted. */
export async function uploadFiles(input: UploadInput, _uploadedById?: string): Promise<DocumentFile[]> {
  const created: DocumentFile[] = [];
  for (const entry of input.files) {
    if (!entry.file) throw new HttpError(400, "validation", `${entry.name}: fayl mazmuni yuborilmadi`, { file: "required" });
    created.push(toFile(await upload<WireFile>(`documents/folders/${at(input.folderId)}/upload`, entry.file)));
  }
  return created;
}

export async function renameFile(id: string, name: string): Promise<DocumentFile> {
  return toFile(await post<WireFile>(`documents/files/${at(id)}/rename`, { name: name.trim() }));
}

export async function deleteFile(id: string): Promise<void> {
  await post(`documents/files/${at(id)}/delete`);
}

/** Where a file's bytes are served (an attachment, permission-checked). */
export const fileDownloadUrl = (id: string) => `/api/hr/documents/files/${at(id)}/download`;

/** The file's bytes, saved to the person's computer (the server checks who may see it: else 404). */
export async function downloadFile(id: string, name: string): Promise<void> {
  await download(`documents/files/${at(id)}/download`, name);
}

/** The whole folder as one zip, made on the server. */
export async function downloadFolder(id: string, name: string): Promise<void> {
  await download(`documents/folders/${at(id)}/download`, `${name}.zip`);
}

/** The file's bytes for a preview in the page (a PDF or a picture), typed by its kind. */
export async function fileBlob(id: string): Promise<Blob> {
  return (await fetchFile(`documents/files/${at(id)}/download`)).blob;
}
