import { baseApi } from "@/shared/api/baseApi";
import type { FeedPage, PostItem } from "../types";

export interface FeedQueryArgs {
  tag?: string;
  author?: string;
  limit?: number;
  beforeSeqId?: number;
}

export const feedApi = baseApi.injectEndpoints({
  endpoints: (builder) => ({
    getFeed: builder.query<FeedPage, FeedQueryArgs>({
      query: ({ tag, author, limit = 20, beforeSeqId }) => {
        const params = new URLSearchParams();
        if (tag) params.set("tag", tag);
        if (author) params.set("author", author);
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
    replyToPost: builder.mutation<PostItem, { seqId: number; body: string }>({
      query: ({ seqId, body }) => ({
        url: `/api/v1/posts/${seqId}/reply/`,
        method: "POST",
        body: { body },
      }),
      invalidatesTags: [{ type: "Feed", id: "LIST" }],
    }),
    getPost: builder.query<PostItem, number>({
      query: (seqId) => `/api/v1/posts/${seqId}/`,
      providesTags: (_res, _err, seqId) => [{ type: "Post", id: seqId }],
    }),
    getPostReplies: builder.query<PostItem[], number>({
      query: (seqId) => `/api/v1/posts/${seqId}/replies/`,
      providesTags: (_res, _err, seqId) => [{ type: "Post", id: seqId }],
    }),
  }),
});

export const {
  useLazyGetFeedQuery,
  useCreatePostMutation,
  useReplyToPostMutation,
  useLazyGetPostQuery,
  useLazyGetPostRepliesQuery,
} = feedApi;
