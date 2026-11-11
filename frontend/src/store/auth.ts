import { create } from "zustand";
import type { Me, TokenResponse } from "@/api/types";

/**
 * Session state. The access token lives only in memory; the refresh token is an
 * httpOnly cookie the browser sends to /api/v1/auth, so a page reload restores
 * the session through POST /auth/refresh without storing secrets in localStorage.
 * A non-secret "signed in here" flag in localStorage lets a signed-out visitor skip
 * that refresh call (which would only answer 401).
 */
const HINT = "siu_signed_in";

export function hasSessionHint(): boolean {
  try { return localStorage.getItem(HINT) === "1"; } catch { return true; }
}

function setHint(on: boolean): void {
  try {
    if (on) localStorage.setItem(HINT, "1");
    else localStorage.removeItem(HINT);
  } catch { /* storage blocked: the refresh call still works, it's just not skipped */ }
}
type Status = "loading" | "authenticated" | "anonymous";

interface AuthState {
  status: Status;
  accessToken: string | null;
  user: Me | null;
  setSession: (data: TokenResponse) => void;
  clear: () => void;
}

export const useAuth = create<AuthState>((set) => ({
  status: "loading",
  accessToken: null,
  user: null,
  setSession: (data) => { setHint(true); set({ status: "authenticated", accessToken: data.access_token, user: data.user }); },
  clear: () => { setHint(false); set({ status: "anonymous", accessToken: null, user: null }); },
}));
