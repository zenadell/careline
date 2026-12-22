const base =
  "whitespace-nowrap inline-flex items-center justify-center gap-gutter-sm rounded font-label text-label-lg transition-colors duration-state-change disabled:opacity-50 disabled:pointer-events-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary";

/** Class names for buttons and links styled as buttons. */
export const button = {
  primary: `${base} px-gutter-md py-2 bg-primary text-on-primary hover:bg-secondary-berry`,
  secondary: `${base} px-gutter-md py-2 bg-surface-card text-primary border border-outline-variant hover:bg-soft-blush`,
  small: `${base} px-3 py-1 text-label-md border border-outline-variant text-primary hover:bg-soft-blush`,
  smallPrimary: `${base} px-3 py-1 text-label-md bg-primary text-on-primary hover:bg-secondary-berry`,
};

/** Shared form-control look (inputs, selects, textareas). */
export const field =
  "w-full rounded border border-outline bg-surface px-3 py-2 text-body-md text-on-surface placeholder:text-text-secondary focus:border-primary focus:ring-2 focus:ring-primary/20 focus:outline-none";
