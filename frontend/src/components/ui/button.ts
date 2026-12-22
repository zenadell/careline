const base =
  "whitespace-nowrap inline-flex items-center justify-center gap-2 rounded-full font-label text-label-lg transition-[background-color,color,box-shadow,transform] duration-state-change active:scale-[0.97] disabled:opacity-50 disabled:pointer-events-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary";

/** Class names for buttons and links styled as buttons. */
export const button = {
  primary: `${base} px-gutter-md py-2 bg-primary text-on-primary shadow-[0_10px_24px_-12px_var(--color-glow)] hover:bg-secondary-berry hover:shadow-[0_14px_28px_-12px_var(--color-glow)]`,
  secondary: `${base} px-gutter-md py-2 bg-surface-card text-primary border border-outline-variant hover:bg-soft-blush`,
  small: `${base} px-3 py-1 text-label-md border border-outline-variant text-primary hover:bg-soft-blush`,
  smallPrimary: `${base} px-3 py-1 text-label-md bg-primary text-on-primary hover:bg-secondary-berry`,
  /** Round icon-only button (search, bell, sign out). */
  round: `${base} w-10 h-10 shrink-0 bg-surface-card text-on-surface border border-outline-variant/70 hover:bg-soft-blush hover:text-primary`,
};

/** Shared form-control look (inputs, selects, textareas). */
export const field =
  "w-full rounded-xl border border-outline bg-surface-card px-3 py-2 text-body-md text-on-surface placeholder:text-text-secondary focus:border-primary focus:ring-2 focus:ring-primary/20 focus:outline-none transition-colors";
