import { QueryClient } from "@tanstack/react-query";
import axios from "axios";

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 60_000,
      refetchOnWindowFocus: false,
      // Don't retry auth/permission errors; retry network blips once.
      retry: (count, err) => {
        const status = axios.isAxiosError(err) ? err.response?.status : undefined;
        return count < 1 && (status === undefined || status >= 500);
      },
    },
  },
});
