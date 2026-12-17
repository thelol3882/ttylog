import { configureStore, createListenerMiddleware } from "@reduxjs/toolkit";
import { authConfig } from "@/shared/auth/auth.config";
import {
  RefreshCoordinator,
  type RefreshOutcome,
} from "@/shared/auth/refreshCoordinator";
import { baseApi, bindRefreshHandler } from "@/shared/api/baseApi";
import authReducer, { clearSession, setSession, updateSessionAuth } from "./authSlice";

// Reset RTK Query cache whenever the authenticated user changes (prevents cross-user data leaks).
const identityResetMiddleware = createListenerMiddleware();

identityResetMiddleware.startListening({
  actionCreator: clearSession,
  effect: (_action, listenerApi) => {
    listenerApi.dispatch(baseApi.util.resetApiState());
  },
});

identityResetMiddleware.startListening({
  actionCreator: setSession,
  effect: (action, listenerApi) => {
    const prev = (listenerApi.getOriginalState() as RootState).auth.user?.id ?? null;
    const next = action.payload.user.id;
    if (prev !== null && prev !== next) {
      listenerApi.dispatch(baseApi.util.resetApiState());
    }
  },
});

export const store = configureStore({
  reducer: {
    auth: authReducer,
    [baseApi.reducerPath]: baseApi.reducer,
  },
  middleware: (getDefaultMiddleware) =>
    getDefaultMiddleware()
      .prepend(identityResetMiddleware.middleware)
      .concat(baseApi.middleware),
});

export type RootState = ReturnType<typeof store.getState>;
export type AppDispatch = typeof store.dispatch;

async function doBffRefresh(): Promise<RefreshOutcome> {
  try {
    const res = await fetch("/api/auth/refresh", {
      method: "POST",
      credentials: "same-origin",
    });
    if (res.ok) {
      const data = (await res.json()) as {
        accessToken?: string;
        accessTokenExpires?: number;
      };
      if (data.accessToken && data.accessTokenExpires) {
        return {
          kind: "ok",
          token: {
            accessToken: data.accessToken,
            accessTokenExpires: data.accessTokenExpires,
          },
        };
      }
      return { kind: "transient" };
    }
    if (res.status === 401 || res.status === 403) {
      return { kind: "fatal" };
    }
    return { kind: "transient" };
  } catch {
    return { kind: "transient" };
  }
}

export const refreshCoordinator = new RefreshCoordinator({
  namespace: authConfig.cookieName,
  skewMs: authConfig.refreshWindowMs,
  transientBackoffMs: authConfig.transientBackoffMs,
  doRefresh: doBffRefresh,
  onToken: (token) => {
    store.dispatch(updateSessionAuth(token));
  },
  onLogout: () => {
    store.dispatch(clearSession());
  },
});

bindRefreshHandler(() => refreshCoordinator.requestRefresh());
