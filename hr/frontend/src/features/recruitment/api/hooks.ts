import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { Candidate, JobStatus, Rating, StageRole, Tag } from "../data/types";
import * as api from "./recruitment-api";

export const recruitmentKeys = {
  all: ["recruitment"] as const,
  jobs: (params: api.ListJobsParams = {}) => ["recruitment", "jobs", params] as const,
  job: (id: string) => ["recruitment", "job", id] as const,
  stages: () => ["recruitment", "stages"] as const,
  candidates: (params: api.ListCandidatesParams = {}) => ["recruitment", "candidates", params] as const,
  candidate: (id: string) => ["recruitment", "candidate", id] as const,
  activities: (params: { candidateId?: string; jobId?: string }) => ["recruitment", "activities", params] as const,
  tags: (kind: Tag["kind"]) => ["recruitment", "tags", kind] as const,
  templates: (params: { stageId?: string; search?: string } = {}) => ["recruitment", "templates", params] as const,
};

function useInvalidate() {
  const client = useQueryClient();
  return () => client.invalidateQueries({ queryKey: recruitmentKeys.all });
}

// ---------- Jobs ----------

export const useJobs = (params: api.ListJobsParams = {}) => useQuery({ queryKey: recruitmentKeys.jobs(params), queryFn: () => api.listJobs(params) });
export const useJob = (id: string | undefined) =>
  useQuery({ queryKey: recruitmentKeys.job(id ?? ""), queryFn: () => api.getJob(id ?? ""), enabled: Boolean(id) });

export function useCreateJob() {
  const invalidate = useInvalidate();
  return useMutation({ mutationFn: api.createJob, onSuccess: invalidate });
}
export function useUpdateJob() {
  const invalidate = useInvalidate();
  return useMutation({ mutationFn: ({ id, patch }: { id: string; patch: Partial<api.JobInput> }) => api.updateJob(id, patch), onSuccess: invalidate });
}
export function useUpdateJobStatus() {
  const invalidate = useInvalidate();
  return useMutation({ mutationFn: ({ id, status }: { id: string; status: JobStatus }) => api.updateJobStatus(id, status), onSuccess: invalidate });
}
export function useDeleteJob() {
  const invalidate = useInvalidate();
  return useMutation({ mutationFn: api.deleteJob, onSuccess: invalidate });
}

// ---------- Stages ----------

export const useStages = () => useQuery({ queryKey: recruitmentKeys.stages(), queryFn: api.listStages });

export function useCreateStage() {
  const invalidate = useInvalidate();
  return useMutation({ mutationFn: api.createStage, onSuccess: invalidate });
}
export function useRenameStage() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: ({ id, name, role }: { id: string; name: string; role?: StageRole }) => api.renameStage(id, name, role),
    onSuccess: invalidate,
  });
}
export function useDeleteStage() {
  const invalidate = useInvalidate();
  return useMutation({ mutationFn: api.deleteStage, onSuccess: invalidate });
}
export function useReorderStages() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: api.reorderStages,
    onMutate: async (orderedIds) => {
      await client.cancelQueries({ queryKey: recruitmentKeys.stages() });
      const previous = client.getQueryData(recruitmentKeys.stages());
      client.setQueryData(recruitmentKeys.stages(), (old: Awaited<ReturnType<typeof api.listStages>> | undefined) =>
        old ? orderedIds.map((id, order) => ({ ...old.find((s) => s.id === id)!, order })) : old,
      );
      return { previous };
    },
    onError: (_error, _vars, context) => {
      if (context?.previous) client.setQueryData(recruitmentKeys.stages(), context.previous);
    },
    onSettled: () => client.invalidateQueries({ queryKey: recruitmentKeys.all }),
  });
}

// ---------- Candidates ----------

export const useCandidates = (params: api.ListCandidatesParams = {}, enabled = true) =>
  useQuery({ queryKey: recruitmentKeys.candidates(params), queryFn: () => api.listCandidates(params), enabled });
export const useCandidate = (id: string | null | undefined) =>
  useQuery({ queryKey: recruitmentKeys.candidate(id ?? ""), queryFn: () => api.getCandidate(id ?? ""), enabled: Boolean(id) });

export function useCreateCandidate() {
  const invalidate = useInvalidate();
  return useMutation({ mutationFn: api.createCandidate, onSuccess: invalidate });
}
export function useBulkCreateCandidates() {
  const invalidate = useInvalidate();
  return useMutation({ mutationFn: ({ files, jobId }: { files: readonly File[]; jobId: string }) => api.bulkCreateCandidates(files, jobId), onSettled: invalidate });
}
export function useUpdateCandidate() {
  const invalidate = useInvalidate();
  return useMutation({ mutationFn: ({ id, patch }: { id: string; patch: Partial<api.CandidateInput> }) => api.updateCandidate(id, patch), onSuccess: invalidate });
}
export function useDeleteCandidate() {
  const invalidate = useInvalidate();
  return useMutation({ mutationFn: api.deleteCandidate, onSuccess: invalidate });
}

/** Optimistic stage move: every cached candidate list updates immediately; rolled back on error. */
export function useMoveCandidate() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, toStageId, reason }: { id: string; toStageId: string; reason?: string }) => api.moveCandidate(id, toStageId, reason),
    onMutate: async ({ id, toStageId }) => {
      await client.cancelQueries({ queryKey: ["recruitment", "candidates"] });
      const snapshots = client.getQueriesData<Candidate[]>({ queryKey: ["recruitment", "candidates"] });
      client.setQueriesData<Candidate[]>({ queryKey: ["recruitment", "candidates"] }, (old) =>
        old ? old.map((c) => (c.id === id ? { ...c, stageId: toStageId } : c)) : old,
      );
      client.setQueryData<Candidate | undefined>(recruitmentKeys.candidate(id), (old) => (old ? { ...old, stageId: toStageId } : old));
      return { snapshots };
    },
    onError: (_error, _vars, context) => {
      context?.snapshots.forEach(([key, data]) => client.setQueryData(key, data));
    },
    onSettled: () => client.invalidateQueries({ queryKey: recruitmentKeys.all }),
  });
}

export function useSubmitEvaluation() {
  const invalidate = useInvalidate();
  return useMutation({ mutationFn: ({ id, rating, note }: { id: string; rating: Rating; note: string }) => api.submitEvaluation(id, rating, note), onSuccess: invalidate });
}
export function useAddComment() {
  const invalidate = useInvalidate();
  return useMutation({ mutationFn: ({ id, body }: { id: string; body: string }) => api.addComment(id, body), onSuccess: invalidate });
}
export function useSendEmail() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: ({ id, ...input }: { id: string; templateId: string | null; subject: string; body: string }) => api.sendEmail(id, input),
    onSuccess: invalidate,
  });
}

// ---------- Activity ----------

export const useActivities = (params: { candidateId?: string; jobId?: string }, enabled = true) =>
  useQuery({ queryKey: recruitmentKeys.activities(params), queryFn: () => api.listActivities(params), enabled });

// ---------- Tags ----------

export const useTags = (kind: Tag["kind"]) => useQuery({ queryKey: recruitmentKeys.tags(kind), queryFn: () => api.listTags(kind) });

export function useCreateTag() {
  const invalidate = useInvalidate();
  return useMutation({ mutationFn: ({ kind, name }: { kind: Tag["kind"]; name: string }) => api.createTag(kind, name), onSuccess: invalidate });
}
export function useRenameTag() {
  const invalidate = useInvalidate();
  return useMutation({ mutationFn: ({ id, name }: { id: string; name: string }) => api.renameTag(id, name), onSuccess: invalidate });
}
export function useDeleteTag() {
  const invalidate = useInvalidate();
  return useMutation({ mutationFn: api.deleteTag, onSuccess: invalidate });
}

// ---------- Templates ----------

export const useTemplates = (params: { stageId?: string; search?: string } = {}) =>
  useQuery({ queryKey: recruitmentKeys.templates(params), queryFn: () => api.listTemplates(params) });

export function useCreateTemplate() {
  const invalidate = useInvalidate();
  return useMutation({ mutationFn: api.createTemplate, onSuccess: invalidate });
}
export function useUpdateTemplate() {
  const invalidate = useInvalidate();
  return useMutation({ mutationFn: ({ id, patch }: { id: string; patch: Partial<api.TemplateInput> }) => api.updateTemplate(id, patch), onSuccess: invalidate });
}
export function useDeleteTemplate() {
  const invalidate = useInvalidate();
  return useMutation({ mutationFn: api.deleteTemplate, onSuccess: invalidate });
}
