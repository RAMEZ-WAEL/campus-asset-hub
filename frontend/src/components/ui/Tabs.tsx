import { useId, useRef, type KeyboardEvent, type ReactNode } from "react";

interface TabsProps<T extends string> {
  label: string;
  tabs: ReadonlyArray<readonly [T, string]>;
  value: T;
  onChange: (value: T) => void;
  variant?: "pill" | "underline";
  /** Rendered as the panel of the selected tab. */
  children: ReactNode;
}

const STYLES = {
  pill: {
    list: "mb-4 inline-flex flex-wrap rounded-lg border border-line bg-surface p-1",
    tab: "rounded-md px-3 py-1.5 text-sm font-medium",
    on: "bg-brand-700 text-white",
    off: "text-muted hover:text-ink",
  },
  underline: {
    list: "flex gap-1 overflow-x-auto border-b border-line px-3",
    tab: "border-b-2 px-3 py-3 text-sm font-medium",
    on: "border-brand-700 text-ink",
    off: "border-transparent text-muted hover:text-ink",
  },
} as const;

/** WAI-ARIA tabs: one tab stop, arrow keys / Home / End move between tabs. */
export function Tabs<T extends string>({ label, tabs, value, onChange, variant = "pill", children }: TabsProps<T>) {
  const id = useId();
  const list = useRef<HTMLDivElement>(null);
  const style = STYLES[variant];

  const onKeyDown = (event: KeyboardEvent) => {
    const index = tabs.findIndex(([key]) => key === value);
    const target = {
      ArrowRight: (index + 1) % tabs.length,
      ArrowLeft: (index - 1 + tabs.length) % tabs.length,
      Home: 0,
      End: tabs.length - 1,
    }[event.key];
    if (target === undefined) return;
    event.preventDefault();
    onChange(tabs[target]![0]);
    list.current?.querySelectorAll<HTMLButtonElement>("[role=tab]")[target]?.focus();
  };

  return (
    <>
      <div ref={list} role="tablist" aria-label={label} className={style.list}>
        {tabs.map(([key, text]) => (
          <button
            key={key}
            type="button"
            role="tab"
            id={`${id}-tab-${key}`}
            aria-selected={key === value}
            aria-controls={key === value ? `${id}-panel` : undefined}
            tabIndex={key === value ? 0 : -1}
            onClick={() => onChange(key)}
            onKeyDown={onKeyDown}
            className={`whitespace-nowrap ${style.tab} ${key === value ? style.on : style.off}`}
          >
            {text}
          </button>
        ))}
      </div>
      <div role="tabpanel" id={`${id}-panel`} aria-labelledby={`${id}-tab-${value}`}>
        {children}
      </div>
    </>
  );
}
