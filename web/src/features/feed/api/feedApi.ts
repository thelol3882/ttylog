import { baseApi } from "@/shared/api/baseApi";
import type {
  FeedPage,
  LikeResult,
  PostDeleteResult,
  PostItem,
  TagStat,
  WhoResponse,
} from "../types";

export interface FeedQueryArgs {
  tag?: string;
  author?: string;
  q?: string;
  following?: boolean;
  limit?: number;
  beforeSeqId?: number;
}

export const feedApi = baseApi.injectEndpoints({
  endpoints: (builder) => ({
    getFeed: builder.query<FeedPage, FeedQueryArgs>({
      query: ({ tag, author, q, following, limit = 20, beforeSeqId }) => {
        const params = new URLSearchParams();
        if (tag) params.set("tag", tag);
        if (author) params.set("author", author);
        if (q) params.set("q", q);
        if (following) params.set("following", "true");
        if (limit) params.set("limit", String(limit));
        if (beforeSeqId) params.set("before_seq_id", String(beforeSeqId));
        return `/api/v1/posts/?${params.toString()}`;
      },
      providesTags: [{ type: "Feed", id: "LIST" }],
    }),
    createPost: builder.mutation<PostItem, { body: string }>({
      query: (body) => ({
        url: "/api/v1/posts/",
        method: "POST",
        body,
      }),
      invalidatesTags: [{ type: "Feed", id: "LIST" }],
    }),
    editPost: builder.mutation<PostItem, { seqId: number; body: string; version?: number }>({
      query: ({ seqId, body, version }) => ({
        url: `/api/v1/posts/${seqId}/`,
        method: "PATCH",
        body: version ? { body, version } : { body },
      }),
      invalidatesTags: (_r, _e, { seqId }) => [
        { type: "Feed", id: "LIST" },
        { type: "Post", id: seqId },
      ],
    }),
    deletePost: builder.mutation<PostDeleteResult, number>({
      query: (seqId) => ({
        url: `/api/v1/posts/${seqId}/`,
        method: "DELETE",
      }),
      invalidatesTags: [{ type: "Feed", id: "LIST" }],
    }),
    replyToPost: builder.mutation<PostItem, { seqId: number; body: string }>({
      query: ({ seqId, body }) => ({
        url: `/api/v1/posts/${seqId}/reply/`,
        method: "POST",
        body: { body },
      }),
      invalidatesTags: [{ type: "Feed", id: "LIST" }],
    }),
    likePost: builder.mutation<LikeResult, number>({
      query: (seqId) => ({
        url: `/api/v1/posts/${seqId}/like/`,
        method: "POST",
      }),
      invalidatesTags: (_r, _e, seqId) => [
        { type: "Feed", id: "LIST" },
        { type: "Post", id: seqId },
      ],
    }),
    unlikePost: builder.mutation<LikeResult, number>({
      query: (seqId) => ({
        url: `/api/v1/posts/${seqId}/like/`,
        method: "DELETE",
      }),
      invalidatesTags: (_r, _e, seqId) => [
        { type: "Feed", id: "LIST" },
        { type: "Post", id: seqId },
      ],
    }),
    getPost: builder.query<PostItem, number>({
      query: (seqId) => `/api/v1/posts/${seqId}/`,
      providesTags: (_res, _err, seqId) => [{ type: "Post", id: seqId }],
    }),
    getPostReplies: builder.query<PostItem[], number>({
      query: (seqId) => `/api/v1/posts/${seqId}/replies/`,
      providesTags: (_res, _err, seqId) => [{ type: "Post", id: seqId }],
    }),
    getTrendingTags: builder.query<TagStat[], { hours?: number; limit?: number }>({
      query: ({ hours = 24, limit = 15 }) => `/api/v1/posts/tags/?hours=${hours}&limit=${limit}`,
    }),
    getWhoOnline: builder.query<WhoResponse, void>({
      query: () => "/api/v1/presence/who/",
    }),
  }),
});

export const {
  useLazyGetFeedQuery,
  useCreatePostMutation,
  useEditPostMutation,
  useDeletePostMutation,
  useReplyToPostMutation,
  useLikePostMutation,
  useUnlikePostMutation,
  useLazyGetPostQuery,
  useLazyGetPostRepliesQuery,
  useLazyGetTrendingTagsQuery,
  useLazyGetWhoOnlineQuery,
} = feedApi;
