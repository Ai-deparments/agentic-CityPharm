// App-wide providers: server-state cache, motion preferences, tooltips and the toast outlet.
import { useState, type CSSProperties, type ReactNode } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MotionConfig } from "motion/react";
import { Tooltip } from "radix-ui";
import { Toaster } from "sonner";
import { useShellUi } from "./ui-store";

function createQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: { staleTime: 30_000, refetchOnWindowFocus: false, retry: 1 },
      mutations: { retry: 0 },
    },
  });
}

// Sonner reads these custom properties; pointing them at the product tokens keeps toasts on-brand
// in both themes: white card, radius 12, no border, soft shadow.
const toasterStyle = {
  "--normal-bg": "var(--color-surface)",
  "--normal-text": "var(--color-ink)",
  "--normal-border": "transparent",
  "--border-radius": "12px",
  fontFamily: "var(--font-sans)",
} as CSSProperties;

export function AppProviders({ children }: { children: ReactNode }) {
  const [queryClient] = useState(createQueryClient);
  const theme = useShellUi((state) => state.theme);

  return (
    <QueryClientProvider client={queryClient}>
      {/* "user": transform and layout animations are skipped when the OS asks for reduced motion. */}
      <MotionConfig reducedMotion="user">
        <Tooltip.Provider delayDuration={250} skipDelayDuration={150}>
          {children}
          <Toaster
            position="bottom-right"
            theme={theme}
            offset={24}
            gap={12}
            style={toasterStyle}
            toastOptions={{
              style: {
                boxShadow: "0 18px 48px -12px rgba(18,24,40,0.18), 0 2px 10px rgba(18,24,40,0.05)",
                padding: "16px 18px",
                fontSize: "14px",
                fontWeight: 600,
              },
            }}
          />
        </Tooltip.Provider>
      </MotionConfig>
    </QueryClientProvider>
  );
}
