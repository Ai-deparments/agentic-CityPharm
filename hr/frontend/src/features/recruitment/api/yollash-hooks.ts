import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { recruitmentKeys } from "./hooks";
import * as api from "./yollash-api";

// Every key starts with "recruitment", so one invalidation of recruitmentKeys.all refreshes these lists too.
export const yollashKeys = {
  inbound: (params: api.InboundParams) => ["recruitment", "yollash", "inbound", params] as const,
  reserve: (params: api.ReserveParams) => ["recruitment", "yollash", "reserve", params] as const,
  card: (id: number) => ["recruitment", "yollash", "card", id] as const,
  live: (id: number | string) => ["recruitment", "yollash", "live", String(id)] as const,
  outreach: (status: api.OutreachStatus | undefined) => ["recruitment", "yollash", "outreach", status ?? "all"] as const,
  botSettings: () => ["recruitment", "yollash", "bot-settings"] as const,
  sources: () => ["recruitment", "yollash", "sources"] as const,
  jobOptions: () => ["recruitment", "yollash", "job-options"] as const,
  lessons: (status: api.LessonStatus | undefined) => ["recruitment", "yollash", "lessons", status ?? "all"] as const,
};

function useInvalidate() {
  const client = useQueryClient();
  return () => client.invalidateQueries({ queryKey: recruitmentKeys.all });
}

// ---------- Queries ----------

export const useInbound = (params: api.InboundParams) =>
  useQuery({ queryKey: yollashKeys.inbound(params), queryFn: () => api.listInbound(params), placeholderData: keepPreviousData });

export const useReserve = (params: api.ReserveParams) =>
  useQuery({ queryKey: yollashKeys.reserve(params), queryFn: () => api.listReserve(params), placeholderData: keepPreviousData });

/** How often a card open on the screen asks again (the recruiter talks to the person live; 01.12). */
export const CARD_LIVE_MS = 12_000;

/** `live`: the card page asks again every CARD_LIVE_MS while it is open (and not while the tab is hidden). */
export const useCard = (id: number | null, live = false) =>
  useQuery({
    queryKey: yollashKeys.card(id ?? 0),
    queryFn: () => api.getCard(id ?? 0),
    enabled: id !== null,
    retry: false,
    refetchInterval: live ? CARD_LIVE_MS : false,
  });

/** The card's first screen for any candidate (the drawer), asked again every CARD_LIVE_MS while it is shown. */
export const useCardLive = (id: number | string | null) =>
  useQuery({
    queryKey: yollashKeys.live(id ?? ""),
    queryFn: () => api.getCardLive(id ?? 0),
    enabled: id !== null,
    retry: false,
    refetchInterval: CARD_LIVE_MS,
  });

/** The queue refreshes itself every 30 s so the limits strip and statuses follow the sender. */
export const useOutreach = (status?: api.OutreachStatus) =>
  useQuery({ queryKey: yollashKeys.outreach(status), queryFn: () => api.listOutreach(status), placeholderData: keepPreviousData, refetchInterval: 30_000 });

export const useBotSettings = () => useQuery({ queryKey: yollashKeys.botSettings(), queryFn: api.getBotSettings });
export const useSources = () => useQuery({ queryKey: yollashKeys.sources(), queryFn: api.listSources });
export const useJobOptions = () => useQuery({ queryKey: yollashKeys.jobOptions(), queryFn: api.listJobOptions });

// ---------- Mutations ----------

/** The answer is the card as it now is: shown at once, then every recruitment list refreshes. */
function useCardAnswer() {
  const client = useQueryClient();
  return (card: api.CardDetail) => {
    client.setQueryData(yollashKeys.card(card.id), card);
    return client.invalidateQueries({ queryKey: recruitmentKeys.all });
  };
}

export function useDecideCard() {
  const onAnswer = useCardAnswer();
  return useMutation({
    mutationFn: ({ id, decision, reason }: { id: number; decision: "hire" | "reject"; reason?: string }) => api.decideCard(id, decision, reason),
    onSuccess: onAnswer,
  });
}

export function useAssignCard() {
  const onAnswer = useCardAnswer();
  return useMutation({ mutationFn: ({ id, jobId }: { id: number; jobId: number }) => api.assignCard(id, jobId), onSuccess: onAnswer });
}

/** «Rad etdi»: a deleted reserve card leaves the cache; a kept one is shown as it now is. */
export function useMarkDeclined() {
  const client = useQueryClient();
  const onAnswer = useCardAnswer();
  return useMutation({
    mutationFn: api.markDeclined,
    onSuccess: (out) => {
      if ("deleted" in out) {
        client.removeQueries({ queryKey: yollashKeys.card(out.id) });
        return client.invalidateQueries({ queryKey: recruitmentKeys.all });
      }
      return onAnswer(out);
    },
  });
}

export function useDraftMessage() {
  const invalidate = useInvalidate();
  return useMutation({ mutationFn: api.draftMessage, onSuccess: invalidate });
}

export function useApproveOutreach() {
  const invalidate = useInvalidate();
  return useMutation({ mutationFn: api.approveOutreach, onSuccess: invalidate });
}

export function useSendNowOutreach() {
  const invalidate = useInvalidate();
  return useMutation({ mutationFn: api.sendNowOutreach, onSuccess: invalidate });
}

export function useCancelOutreach() {
  const invalidate = useInvalidate();
  return useMutation({ mutationFn: api.cancelOutreach, onSuccess: invalidate });
}

export function useSettleOutreach() {
  const invalidate = useInvalidate();
  return useMutation({ mutationFn: api.settleOutreach, onSuccess: invalidate });
}

export function useSaveBotSettings() {
  const invalidate = useInvalidate();
  return useMutation({ mutationFn: api.saveBotSettings, onSuccess: invalidate });
}

export function useCreateSource() {
  const invalidate = useInvalidate();
  return useMutation({ mutationFn: api.createSource, onSuccess: invalidate });
}

export function useToggleSource() {
  const invalidate = useInvalidate();
  return useMutation({ mutationFn: api.toggleSource, onSuccess: invalidate });
}

export function useDeleteSource() {
  const invalidate = useInvalidate();
  return useMutation({ mutationFn: api.deleteSource, onSuccess: invalidate });
}

// ---------- «Darslar / Уроки» ----------

export const useLessons = (status?: api.LessonStatus) =>
  useQuery({ queryKey: yollashKeys.lessons(status), queryFn: () => api.listLessons(status), placeholderData: keepPreviousData });

export function useLessonAction() {
  const invalidate = useInvalidate();
  return useMutation({ mutationFn: api.actOnLesson, onSuccess: invalidate });
}

export function useSaveLessonsAuto() {
  const invalidate = useInvalidate();
  return useMutation({ mutationFn: api.saveLessonsAuto, onSuccess: invalidate });
}

/** «Telegramni topish»: the answer is the card's first screen as it now is; every recruitment view refreshes. */
export function useFindTelegram() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: api.findTelegram,
    onSuccess: () => client.invalidateQueries({ queryKey: recruitmentKeys.all }),
  });
}
