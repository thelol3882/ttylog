import { baseApi } from "@/shared/api/baseApi";
import type { NotificationPage } from "../types";

export const notificationsApi = baseApi.injectEndpoints({
  endpoints: (builder) => ({
    listNotifications: builder.query<NotificationPage, { unreadOnly?: boolean; pageSize?: number }>({
      query: ({ unreadOnly = false, pageSize = 30 }) => {
        const params = new URLSearchParams();
        if (unreadOnly) params.set("unread_only", "true");
        params.set("page_size", String(pageSize));
        return `/api/v1/notifications/?${params.toString()}`;
      },
      providesTags: [{ type: "Notification", id: "LIST" }],
    }),
    markAllNotificationsRead: builder.mutation<{ message: string }, void>({
      query: () => ({
        url: "/api/v1/notifications/read-all/",
        method: "POST",
      }),
      invalidatesTags: [{ type: "Notification", id: "LIST" }],
    }),
  }),
});

export const {
  useLazyListNotificationsQuery,
  useMarkAllNotificationsReadMutation,
} = notificationsApi;
