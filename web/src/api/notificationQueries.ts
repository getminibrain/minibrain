import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useToast } from "obp-ui";
import { usePerson } from "./authQueries";
import { api, unwrap } from "./client";
import type { components } from "./schema";

export type NotificationInfo = components["schemas"]["NotificationInfo"];
export type NotificationCategory = components["schemas"]["NotificationCategory"];
export type NotificationTone = NotificationInfo["tone"];
type InboxShow = "all" | "action";

const NOTIFICATIONS_KEY = ["notifications"] as const;
const CATEGORIES_KEY = [...NOTIFICATIONS_KEY, "categories"] as const;
const POLL_MS = 15000;

export function useInbox(show: InboxShow, enabled = true) {
    const person = usePerson();
    return useQuery({
        queryKey: [...NOTIFICATIONS_KEY, "inbox", show] as const,
        queryFn: () => unwrap(api.GET("/api/notifications", { params: { query: { show } } })),
        refetchInterval: POLL_MS,
        enabled: enabled && Boolean(person?.role),
    });
}

export function useMarkRead() {
    const client = useQueryClient();
    const toast = useToast();
    return useMutation({
        mutationFn: (ids: number[] | null) =>
            unwrap(api.POST("/api/notifications/read", { body: { ids } })),
        onError: (error) =>
            toast({
                title: "Could not mark notifications read",
                description: error.message,
                tone: "destructive",
            }),
        onSettled: () => client.invalidateQueries({ queryKey: NOTIFICATIONS_KEY }),
    });
}

export function useClearNotifications() {
    const client = useQueryClient();
    const toast = useToast();
    return useMutation({
        mutationFn: (ids: number[] | null) =>
            unwrap(api.POST("/api/notifications/clear", { body: { ids } })),
        onError: (error) =>
            toast({
                title: "Could not clear notifications",
                description: error.message,
                tone: "destructive",
            }),
        onSettled: () => client.invalidateQueries({ queryKey: NOTIFICATIONS_KEY }),
    });
}

export function useNotificationCategories() {
    return useQuery({
        queryKey: CATEGORIES_KEY,
        queryFn: () => unwrap(api.GET("/api/notifications/categories")),
    });
}

export function useMuteCategory() {
    const client = useQueryClient();
    return useMutation({
        mutationFn: ({
            category,
            muted,
        }: { category: NotificationCategory["category"]; muted: boolean }) =>
            unwrap(
                api.PUT("/api/notifications/categories/{category}", {
                    params: { path: { category } },
                    body: { muted },
                }),
            ),
        onSuccess: (saved) => client.setQueryData(CATEGORIES_KEY, saved),
        onSettled: () => client.invalidateQueries({ queryKey: [...NOTIFICATIONS_KEY, "inbox"] }),
    });
}
