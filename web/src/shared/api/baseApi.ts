import {
  createApi,
  fetchBaseQuery,
  type BaseQueryFn,
  type FetchArgs,
  type FetchBaseQueryError,
} from "@reduxjs/toolkit/query/react";
import { env } from "@/shared/config/env";
import type { RefreshOutcome } from "@/shared/auth/refreshCoordinator";

interface RootAuthSlice {
  auth?: {
    accessToken: string | null;
  };
}

let requestRefreshImpl: (() => Promise<RefreshOutcome>) | null = null;

export function bindRefreshHandler(fn: () => Promise<RefreshOutcome>): void {
  requestRefreshImpl = fn;
}

const rawBaseQuery = fetchBaseQuery({
  baseUrl: env.apiUrl,
  prepareHeaders: (headers, { getState }) => {
    const token = (getState() as RootAuthSlice).auth?.accessToken;
    if (token) {
      headers.set("Authorization", `Bearer ${token}`);
    }
    headers.set("X-Requested-With", "XMLHttpRequest");
    return headers;
  },
});

const baseQueryWithReauth: BaseQueryFn<string | FetchArgs, unknown, FetchBaseQueryError> = async (
  args,
  api,
  extraOptions,
) => {
  let result = await rawBaseQuery(args, api, extraOptions);

  if (result.error && result.error.status === 401 && requestRefreshImpl) {
    const outcome = await requestRefreshImpl();
    if (outcome.kind === "ok") {
      result = await rawBaseQuery(args, api, extraOptions);
    }
  }

  return result;
};

export const baseApi = createApi({
  reducerPath: "api",
  baseQuery: baseQueryWithReauth,
  tagTypes: ["Profile", "Feed", "Post", "Notification"],
  endpoints: () => ({}),
});
