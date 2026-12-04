import { createContext, forwardRef, useContext, useId, useState, type ComponentPropsWithoutRef, type ReactNode } from "react";
import { Tabs as TabsPrimitive } from "radix-ui";
import { MotionConfig, motion } from "motion/react";
import { cn } from "@/lib/cn";

interface TabsContextValue {
  value: string | undefined;
  layoutId: string;
}

const TabsContext = createContext<TabsContextValue>({ value: undefined, layoutId: "tabs" });

export interface TabsProps<V extends string = string> extends Omit<ComponentPropsWithoutRef<typeof TabsPrimitive.Root>, "value" | "defaultValue" | "onValueChange"> {
  value?: V;
  defaultValue?: V;
  onValueChange?: (value: V) => void;
}

/** Underline tabs: green active label and a green indicator that slides between tabs. */
export function Tabs<V extends string = string>({ value, defaultValue, onValueChange, children, ...props }: TabsProps<V>) {
  const layoutId = useId();
  const [internal, setInternal] = useState<string | undefined>(defaultValue);
  const current = value ?? internal;
  return (
    <TabsContext.Provider value={{ value: current, layoutId }}>
      <MotionConfig reducedMotion="user">
        <TabsPrimitive.Root
          value={current}
          onValueChange={(next) => {
            setInternal(next);
            onValueChange?.(next as V);
          }}
          {...props}
        >
          {children}
        </TabsPrimitive.Root>
      </MotionConfig>
    </TabsContext.Provider>
  );
}

export interface TabsListProps extends ComponentPropsWithoutRef<typeof TabsPrimitive.List> {
  /** Stretch the triggers to share the full width equally. */
  stretch?: boolean;
}

export const TabsList = forwardRef<HTMLDivElement, TabsListProps>(function TabsList({ className, stretch = false, ...props }, ref) {
  return (
    <TabsPrimitive.List
      ref={ref}
      className={cn(
        "relative flex items-stretch gap-1 overflow-x-auto shadow-[inset_0_-1px_0_var(--color-line)] [scrollbar-width:none] [&::-webkit-scrollbar]:hidden",
        stretch && "[&>*]:flex-1",
        className,
      )}
      {...props}
    />
  );
});

export interface TabsTriggerProps extends ComponentPropsWithoutRef<typeof TabsPrimitive.Trigger> {
  /** Small counter after the label. */
  count?: number;
  icon?: ReactNode;
}

export const TabsTrigger = forwardRef<HTMLButtonElement, TabsTriggerProps>(function TabsTrigger(
  { className, value, count, icon, children, ...props },
  ref,
) {
  const context = useContext(TabsContext);
  const active = context.value === value;
  return (
    <TabsPrimitive.Trigger
      ref={ref}
      value={value}
      className={cn(
        "relative inline-flex min-w-24 shrink-0 items-center justify-center gap-2 whitespace-nowrap px-5 pb-4 pt-2 text-sm font-semibold text-ink outline-none",
        "transition-colors duration-200 ease-out hover:text-brand focus-visible:text-brand data-[state=active]:text-brand disabled:pointer-events-none disabled:text-ink-3",
        className,
      )}
      {...props}
    >
      {icon ? <span className="inline-flex [&_svg]:size-[18px]">{icon}</span> : null}
      {children}
      {count !== undefined ? (
        <span className={cn("grid h-5 min-w-5 place-items-center rounded-full px-1.5 text-[10px] font-bold", active ? "bg-brand-soft text-brand" : "bg-subtle text-ink-2")}>
          {count}
        </span>
      ) : null}
      {active ? (
        <motion.span
          layoutId={`${context.layoutId}-indicator`}
          className="absolute inset-x-0 bottom-0 h-0.5 rounded-full bg-brand"
          transition={{ duration: 0.22, ease: [0.22, 1, 0.36, 1] }}
        />
      ) : null}
    </TabsPrimitive.Trigger>
  );
});

export const TabsContent = forwardRef<HTMLDivElement, ComponentPropsWithoutRef<typeof TabsPrimitive.Content>>(function TabsContent(
  { className, ...props },
  ref,
) {
  return <TabsPrimitive.Content ref={ref} className={cn("mt-6 animate-fade-in outline-none", className)} {...props} />;
});
