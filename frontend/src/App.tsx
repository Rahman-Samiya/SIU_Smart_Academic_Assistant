import { QueryClientProvider } from "@tanstack/react-query";
import { useEffect } from "react";
import { RouterProvider } from "react-router-dom";
import { refreshSession } from "@/api/client";
import { Toaster } from "@/components/ui/overlay";
import { queryClient } from "@/lib/queryClient";
import { router } from "@/routes/router";
import { hasSessionHint, useAuth } from "@/store/auth";

export default function App() {
  // Restore the session from the httpOnly refresh cookie on page load
  // (skipped for visitors who never signed in on this browser).
  useEffect(() => {
    if (hasSessionHint()) void refreshSession();
    else useAuth.getState().clear();
  }, []);

  return (
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
      <Toaster />
    </QueryClientProvider>
  );
}
