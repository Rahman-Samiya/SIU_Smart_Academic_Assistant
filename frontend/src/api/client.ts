import axios, { AxiosError, type InternalAxiosRequestConfig } from "axios";
import { useAuth } from "@/store/auth";
import type { TokenResponse } from "./types";

/** Axios instance for /api/v1. Adds the access token and refreshes it once on 401. */
export const api = axios.create({ baseURL: "/api/v1", withCredentials: true, timeout: 20000 });

api.interceptors.request.use((config) => {
  const token = useAuth.getState().accessToken;
  if (token) config.headers.Authorization = `Bearer ${token}`;
  return config;
});

let inFlight: Promise<string | null> | null = null;

const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));

async function callRefresh(): Promise<TokenResponse> {
  const { data } = await axios.post<TokenResponse>("/api/v1/auth/refresh", null, { withCredentials: true });
  return data;
}

/**
 * Exchange the refresh cookie for a new access token. Concurrent callers share one
 * request (refresh tokens are single use). If another browser tab rotated the cookie
 * at the same moment, the first attempt fails and the retry uses the new cookie.
 */
export function refreshSession(): Promise<string | null> {
  if (!inFlight) {
    inFlight = (async () => {
      try {
        let data: TokenResponse;
        try {
          data = await callRefresh();
        } catch (err) {
          // No cookie at all: a signed-out visitor, nothing to retry.
          const detail = axios.isAxiosError(err) ? (err.response?.data as { detail?: string })?.detail : undefined;
          if (detail === "Not signed in.") throw err;
          await wait(400);
          data = await callRefresh();
        }
        useAuth.getState().setSession(data);
        return data.access_token;
      } catch {
        useAuth.getState().clear();
        return null;
      } finally {
        inFlight = null;
      }
    })();
  }
  return inFlight;
}

type RetryConfig = InternalAxiosRequestConfig & { _retried?: boolean };

api.interceptors.response.use(
  (response) => response,
  async (error: AxiosError) => {
    const original = error.config as RetryConfig | undefined;
    const isAuthCall = original?.url?.startsWith("/auth/");
    if (error.response?.status === 401 && original && !original._retried && !isAuthCall) {
      original._retried = true;
      const token = await refreshSession();
      if (token) {
        original.headers.Authorization = `Bearer ${token}`;
        return api(original);
      }
    }
    return Promise.reject(error);
  },
);

/** Turn any API error into one sentence for the UI. */
export function errorMessage(err: unknown, fallback = "Something went wrong. Please try again."): string {
  if (axios.isAxiosError(err)) {
    if (!err.response) return "Can't reach the server. Is the backend running?";
    const detail = (err.response.data as { detail?: unknown } | undefined)?.detail;
    if (typeof detail === "string") return detail;
  }
  return fallback;
}
