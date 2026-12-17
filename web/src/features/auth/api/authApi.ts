import { baseApi } from "@/shared/api/baseApi";
import type { Schemas } from "@/shared/api/types";

export type SessionInfo = Schemas["SessionOut"];
export type PasskeyInfo = Schemas["PasskeyOut"];

export interface SessionPage {
  count: number;
  results: SessionInfo[];
}

export interface PasskeyPage {
  count: number;
  results: PasskeyInfo[];
}

export const authSecurityApi = baseApi.injectEndpoints({
  endpoints: (builder) => ({
    listSessions: builder.query<SessionPage, void>({
      query: () => "/v1/auth/sessions/?page_size=20",
    }),
    revokeSession: builder.mutation<void, string>({
      query: (id) => ({
        url: `/v1/auth/sessions/${encodeURIComponent(id)}/`,
        method: "DELETE",
      }),
    }),
    listPasskeys: builder.query<PasskeyPage, void>({
      query: () => "/v1/auth/passkeys/?page_size=20",
    }),
    deletePasskey: builder.mutation<void, string>({
      query: (id) => ({
        url: `/v1/auth/passkeys/${encodeURIComponent(id)}/`,
        method: "DELETE",
      }),
    }),
  }),
});

export const {
  useLazyListSessionsQuery,
  useRevokeSessionMutation,
  useLazyListPasskeysQuery,
  useDeletePasskeyMutation,
} = authSecurityApi;
