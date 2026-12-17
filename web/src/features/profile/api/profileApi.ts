import { baseApi } from "@/shared/api/baseApi";
import type { FollowResult, NickList, Profile, WhoisProfile } from "../types";

export const profileApi = baseApi.injectEndpoints({
  endpoints: (builder) => ({
    getWhois: builder.query<WhoisProfile, string>({
      query: (nick) => `/api/v1/profiles/whois/${encodeURIComponent(nick)}/`,
      providesTags: (_res, _err, nick) => [{ type: "Profile", id: nick.toLowerCase() }],
    }),
    getMeProfile: builder.query<WhoisProfile, void>({
      query: () => "/api/v1/profiles/me/",
      providesTags: [{ type: "Profile", id: "ME" }],
    }),
    updateBio: builder.mutation<Profile, { bio: string }>({
      query: (body) => ({
        url: "/api/v1/profiles/me/bio/",
        method: "PATCH",
        body,
      }),
      invalidatesTags: [{ type: "Profile", id: "ME" }],
    }),
    searchNicks: builder.query<NickList, { prefix?: string; limit?: number }>({
      query: ({ prefix = "", limit = 15 }) =>
        `/api/v1/profiles/nicks/?prefix=${encodeURIComponent(prefix)}&limit=${limit}`,
    }),
    followUser: builder.mutation<FollowResult, string>({
      query: (nick) => ({
        url: `/api/v1/follows/${encodeURIComponent(nick)}/`,
        method: "POST",
      }),
      invalidatesTags: (_res, _err, nick) => [
        { type: "Profile", id: nick.toLowerCase() },
        { type: "Profile", id: "ME" },
      ],
    }),
    unfollowUser: builder.mutation<FollowResult, string>({
      query: (nick) => ({
        url: `/api/v1/follows/${encodeURIComponent(nick)}/`,
        method: "DELETE",
      }),
      invalidatesTags: (_res, _err, nick) => [
        { type: "Profile", id: nick.toLowerCase() },
        { type: "Profile", id: "ME" },
      ],
    }),
  }),
});

export const {
  useLazyGetWhoisQuery,
  useLazyGetMeProfileQuery,
  useUpdateBioMutation,
  useLazySearchNicksQuery,
  useFollowUserMutation,
  useUnfollowUserMutation,
} = profileApi;
