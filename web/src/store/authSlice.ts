import { createSlice, type PayloadAction } from "@reduxjs/toolkit";
import type { SessionUser } from "@/shared/auth/types";

export interface AuthState {
  user: SessionUser | null;
  accessToken: string | null;
  accessTokenExpires: number | null;
  hydrated: boolean;
}

const initialState: AuthState = {
  user: null,
  accessToken: null,
  accessTokenExpires: null,
  hydrated: false,
};

export const authSlice = createSlice({
  name: "auth",
  initialState,
  reducers: {
    setSession(
      state,
      action: PayloadAction<{
        user: SessionUser;
        accessToken: string;
        accessTokenExpires: number;
      }>,
    ) {
      state.user = action.payload.user;
      state.accessToken = action.payload.accessToken;
      state.accessTokenExpires = action.payload.accessTokenExpires;
      state.hydrated = true;
    },
    updateSessionAuth(
      state,
      action: PayloadAction<{ accessToken: string; accessTokenExpires: number }>,
    ) {
      state.accessToken = action.payload.accessToken;
      state.accessTokenExpires = action.payload.accessTokenExpires;
    },
    clearSession(state) {
      state.user = null;
      state.accessToken = null;
      state.accessTokenExpires = null;
      state.hydrated = true;
    },
    markHydrated(state) {
      state.hydrated = true;
    },
  },
});

export const { setSession, updateSessionAuth, clearSession, markHydrated } = authSlice.actions;
export default authSlice.reducer;
