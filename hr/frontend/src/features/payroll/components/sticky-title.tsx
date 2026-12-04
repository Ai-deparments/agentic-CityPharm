// Page title that pins to the top of the scrolling content area and gains a shadow once content passes under it (frame 55).
import { useEffect, useRef, useState, type ReactNode } from "react";
import { PageHeader } from "@/components/shared/page";
import { cn } from "@/lib/cn";

interface StickyTitleProps {
  title: ReactNode;
  backTo?: string;
  onBack?: () => void;
  actions?: ReactNode;
}

export function StickyTitle({ title, backTo, onBack, actions }: StickyTitleProps) {
  const sentinelRef = useRef<HTMLDivElement>(null);
  const [stuck, setStuck] = useState(false);

  useEffect(() => {
    const sentinel = sentinelRef.current;
    if (!sentinel) return;
    const root = sentinel.closest("main");
    const observer = new IntersectionObserver(([entry]) => setStuck(entry ? entry.intersectionRatio < 1 : false), {
      root: root instanceof HTMLElement ? root : null,
      threshold: [1],
      rootMargin: "0px 0px 0px 0px",
    });
    observer.observe(sentinel);
    return () => observer.disconnect();
  }, []);

  return (
    <>
      <div ref={sentinelRef} aria-hidden className="pointer-events-none -mt-6 h-px w-full" />
      <div
        data-stuck={stuck || undefined}
        className={cn(
          "sticky top-0 z-10 -mx-6 -mt-px bg-surface px-6 pb-5 pt-6 transition-shadow duration-200 ease-out",
          stuck ? "rounded-none shadow-raised" : "rounded-t-card",
        )}
      >
        <PageHeader title={title} backTo={backTo} onBack={onBack} actions={actions} />
      </div>
    </>
  );
}
