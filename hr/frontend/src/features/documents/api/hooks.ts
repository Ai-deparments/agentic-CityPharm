import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useSession } from "@/lib/session";
import { CURRENT_USER } from "@/data/people";
import type { FolderInput, ShareSetting, UploadInput } from "../data/types";
import {
  createFolder,
  deleteFile,
  deleteFolder,
  getFolder,
  listFiles,
  listFolders,
  renameFile,
  shareFolder,
  updateFolder,
  uploadFiles,
  type FolderListParams,
} from "./documents";

export const documentKeys = {
  all: ["documents"] as const,
  folders: (params: FolderListParams) => ["documents", "folders", params] as const,
  folder: (id: string) => ["documents", "folder", id] as const,
  files: (folderId: string) => ["documents", "files", folderId] as const,
};

const useActorId = () => useSession((s) => s.user?.id) ?? CURRENT_USER.id;

export const useFolders = (params: FolderListParams) => useQuery({ queryKey: documentKeys.folders(params), queryFn: () => listFolders(params) });

export const useFolder = (id: string) => useQuery({ queryKey: documentKeys.folder(id), queryFn: () => getFolder(id) });

export const useFiles = (folderId: string) => useQuery({ queryKey: documentKeys.files(folderId), queryFn: () => listFiles(folderId) });

function useInvalidate() {
  const client = useQueryClient();
  return () => client.invalidateQueries({ queryKey: documentKeys.all });
}

export function useCreateFolder() {
  const invalidate = useInvalidate();
  const actorId = useActorId();
  return useMutation({ mutationFn: (input: FolderInput) => createFolder(input, actorId), onSuccess: invalidate });
}

export function useUpdateFolder() {
  const invalidate = useInvalidate();
  return useMutation({ mutationFn: ({ id, patch }: { id: string; patch: Partial<FolderInput> }) => updateFolder(id, patch), onSuccess: invalidate });
}

export function useShareFolder() {
  const invalidate = useInvalidate();
  return useMutation({ mutationFn: ({ id, share }: { id: string; share: ShareSetting }) => shareFolder(id, share), onSuccess: invalidate });
}

export function useDeleteFolder() {
  const invalidate = useInvalidate();
  return useMutation({ mutationFn: (id: string) => deleteFolder(id), onSuccess: invalidate });
}

export function useUploadFiles() {
  const invalidate = useInvalidate();
  const actorId = useActorId();
  return useMutation({ mutationFn: (input: UploadInput) => uploadFiles(input, actorId), onSuccess: invalidate });
}

export function useRenameFile() {
  const invalidate = useInvalidate();
  return useMutation({ mutationFn: ({ id, name }: { id: string; name: string }) => renameFile(id, name), onSuccess: invalidate });
}

export function useDeleteFile() {
  const invalidate = useInvalidate();
  return useMutation({ mutationFn: (id: string) => deleteFile(id), onSuccess: invalidate });
}
