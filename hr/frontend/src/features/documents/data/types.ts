export type ShareScope = "everyone" | "department" | "offices" | "employee-group";

/** Display labels live in the dictionary: `tEnum("documents.scope", scope)`. */
export const SHARE_SCOPES: readonly ShareScope[] = ["everyone", "department", "offices", "employee-group"];

/** Employee groups a folder can be shared with (user-facing seed content, Uzbek). */
export const EMPLOYEE_GROUPS = [
  "Moslashuvdagi xodimlar",
  "Ishdan chiqayotgan xodimlar",
  "Sinov muddatidagi xodimlar",
  "Barcha xodimlar",
  "Toʻliq stavkali xodimlar",
  "Yarim stavkali xodimlar",
  "Shartnoma asosidagi xodimlar",
] as const;

export interface ShareSetting {
  scope: ShareScope;
  /** Selected departments / offices / employee groups. Empty for `everyone`. */
  targets: readonly string[];
}

export interface DocumentFolder {
  id: string;
  name: string;
  description: string;
  /** Employee id from `@/data/people`. */
  createdById: string;
  /** ISO date. */
  createdAt: string;
  share: ShareSetting;
}

export type FileKind = "pdf" | "doc" | "sheet" | "image" | "other";

export interface DocumentFile {
  id: string;
  folderId: string;
  name: string;
  kind: FileKind;
  sizeBytes: number;
  /** Employee id from `@/data/people`. */
  uploadedById: string;
  /** ISO date. */
  uploadedAt: string;
}

export interface FolderSummary extends DocumentFolder {
  fileCount: number;
  totalBytes: number;
}

export interface FolderInput {
  name: string;
  description: string;
}

export interface UploadInput {
  folderId: string;
  /** `file` carries the bytes to send; without it nothing can be uploaded. */
  files: readonly { name: string; sizeBytes: number; mimeType: string; file?: File }[];
}
