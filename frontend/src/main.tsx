import "@fontsource/baloo-2/600.css";
import "@fontsource/baloo-2/800.css";
import "@fontsource/mukta/400.css";
import "@fontsource/mukta/600.css";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { ApiError } from "./api/client";
import { App } from "./App";
import { BasketProvider } from "./components/basket";
import "./style.css";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      // "Not allowed" stays "not allowed". Only server and network problems are worth a retry.
      retry: (count, error) => count < 2 && !(error instanceof ApiError && error.status < 500),
    },
  },
});

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <BasketProvider>
          <App />
        </BasketProvider>
      </BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
);
