import { QueryClient } from "@tanstack/react-query";

/** The app-wide query client. Kept out of App.tsx so tests can build one. */
export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      refetchOnWindowFocus: false,
      // the API is local; a stale job envelope is cheap to refresh
      staleTime: 5_000,
    },
  },
});
