"use client";

import { useCallback, useEffect } from "react";
import { useDispatch, useSelector } from "react-redux";
import { refreshCoordinator, type AppDispatch, type RootState } from "@/store";
import { clearSession, markHydrated, setSession } from "@/store/authSlice";
import {
  bffFetchSession,
  bffLogin,
  bffLoginWithPasskey,
  bffLogout,
  bffRegister,
  bffVerifyMfa,
  type AuthActionResult,
} from "../services/authClient";

export function useAuthSession() {
  const dispatch = useDispatch<AppDispatch>();
  const auth = useSelector((state: RootState) => state.auth);

  const commitResult = useCallback(
    (res: AuthActionResult) => {
      if (res.ok && !res.mfaRequired && res.user && res.accessToken && res.accessTokenExpires) {
        dispatch(
          setSession({
            user: res.user,
            accessToken: res.accessToken,
            accessTokenExpires: res.accessTokenExpires,
          }),
        );
        refreshCoordinator.notifyToken({
          accessToken: res.accessToken,
          accessTokenExpires: res.accessTokenExpires,
        });
      }
    },
    [dispatch],
  );

  const syncSession = useCallback(async () => {
    try {
      const data = await bffFetchSession();
      if (data.user && data.accessToken && data.accessTokenExpires) {
        dispatch(
          setSession({
            user: data.user,
            accessToken: data.accessToken,
            accessTokenExpires: data.accessTokenExpires,
          }),
        );
        refreshCoordinator.notifyToken({
          accessToken: data.accessToken,
          accessTokenExpires: data.accessTokenExpires,
        });
      } else {
        dispatch(markHydrated());
      }
    } catch {
      dispatch(markHydrated());
    }
  }, [dispatch]);

  useEffect(() => {
    void syncSession();
    const onFocus = () => {
      void syncSession();
    };
    window.addEventListener("focus", onFocus);
    return () => window.removeEventListener("focus", onFocus);
  }, [syncSession]);

  const login = useCallback(
    async (identifier: string, password: string): Promise<AuthActionResult> => {
      const res = await bffLogin(identifier, password);
      commitResult(res);
      return res;
    },
    [commitResult],
  );

  const verifyMfa = useCallback(
    async (code: string): Promise<AuthActionResult> => {
      const res = await bffVerifyMfa(code);
      commitResult(res);
      return res;
    },
    [commitResult],
  );

  const loginWithPasskey = useCallback(async (): Promise<AuthActionResult> => {
    const res = await bffLoginWithPasskey();
    commitResult(res);
    return res;
  }, [commitResult]);

  const register = useCallback(
    async (nick: string, password: string, bio = ""): Promise<AuthActionResult> => {
      const res = await bffRegister(nick, password, bio);
      commitResult(res);
      return res;
    },
    [commitResult],
  );

  const logout = useCallback(async () => {
    await bffLogout();
    dispatch(clearSession());
    refreshCoordinator.notifyLogout();
  }, [dispatch]);

  return {
    user: auth.user,
    accessToken: auth.accessToken,
    isAuthenticated: Boolean(auth.user && auth.accessToken),
    hydrated: auth.hydrated,
    login,
    verifyMfa,
    loginWithPasskey,
    register,
    logout,
  };
}
