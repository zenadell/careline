"use client";

import { useId, useState } from "react";
import { Icon } from "@/components/ui/Icon";

type Props = Omit<React.InputHTMLAttributes<HTMLInputElement>, "placeholder"> & {
  label: string;
  hint?: string;
  error?: string;
  /** Monospace + wide spacing, for one-time codes. */
  code?: boolean;
};

/**
 * Soft filled input with a floating label: the label sits inside like a placeholder
 * and floats up once the field has focus or a value. Password fields get a show/hide eye.
 */
export function AuthField({ label, hint, error, code = false, type = "text", className = "", id, ...rest }: Props) {
  const auto = useId();
  const fieldId = id ?? auto;
  const [show, setShow] = useState(false);
  const isPassword = type === "password";
  return (
    <div className={`flex flex-col gap-1 ${className}`}>
      <div className="relative">
        <input
          id={fieldId}
          type={isPassword && show ? "text" : type}
          placeholder=" "
          aria-invalid={!!error || undefined}
          aria-describedby={hint || error ? `${fieldId}-help` : undefined}
          className={`peer w-full h-14 rounded-2xl border bg-surface-subtle px-4 pt-5 pb-1.5 text-body-md text-on-surface outline-none transition-all duration-200
            hover:bg-soft-blush/40 focus:bg-surface-card focus:border-primary focus:ring-4 focus:ring-primary/10
            ${error ? "border-critical/60" : "border-transparent"} ${isPassword ? "pr-12" : ""} ${code ? "font-mono tracking-[0.5em] text-center text-[18px]" : ""}`}
          {...rest}
        />
        <label
          htmlFor={fieldId}
          className={`pointer-events-none absolute top-1/2 -translate-y-[130%] text-[11px] font-label text-text-secondary transition-all duration-200
            peer-placeholder-shown:-translate-y-1/2 peer-placeholder-shown:text-body-md
            peer-focus:-translate-y-[130%] peer-focus:text-[11px] peer-focus:text-primary
            ${code ? "left-1/2 -translate-x-1/2 peer-placeholder-shown:left-1/2" : "left-4"}`}
        >
          {label}
        </label>
        {isPassword && (
          <button
            type="button"
            onClick={() => setShow((v) => !v)}
            aria-label={show ? "Hide password" : "Show password"}
            aria-pressed={show}
            className="absolute right-2 top-1/2 -translate-y-1/2 w-10 h-10 rounded-xl flex items-center justify-center text-text-secondary hover:text-primary hover:bg-soft-blush/60 transition-colors"
          >
            <Icon name={show ? "visibility" : "visibility_off"} size={20} />
          </button>
        )}
      </div>
      {(error || hint) && (
        <span id={`${fieldId}-help`} className={`px-1 text-body-sm ${error ? "text-critical" : "text-text-secondary"}`}>
          {error ?? hint}
        </span>
      )}
    </div>
  );
}

/** A choice that looks like the fields around it. An empty choice shows the label in its place. */
export function AuthSelect({ label, error, children, id, ...rest }: React.SelectHTMLAttributes<HTMLSelectElement> & { label: string; error?: string }) {
  const auto = useId();
  const fieldId = id ?? auto;
  const empty = !rest.value;
  return (
    <div className="flex flex-col gap-1">
      <div className="relative">
        <select
          id={fieldId}
          aria-invalid={!!error || undefined}
          aria-describedby={error ? `${fieldId}-help` : undefined}
          className={`peer w-full h-14 appearance-none rounded-2xl border bg-surface-subtle pl-4 pr-11 pt-5 pb-1.5 text-body-md text-on-surface outline-none truncate transition-all duration-200
            hover:bg-soft-blush/40 focus:bg-surface-card focus:border-primary focus:ring-4 focus:ring-primary/10 ${error ? "border-critical/60" : "border-transparent"}`}
          {...rest}
        >
          {children}
        </select>
        <label
          htmlFor={fieldId}
          className={`pointer-events-none absolute left-4 top-1/2 font-label text-text-secondary transition-all duration-200 ${empty ? "-translate-y-1/2 text-body-md" : "-translate-y-[130%] text-[11px]"} peer-focus:text-primary`}
        >
          {label}
        </label>
      </div>
      {error && <span id={`${fieldId}-help`} className="px-1 text-body-sm text-critical">{error}</span>}
    </div>
  );
}

/** Big primary button with a light sweep on hover, as in the template. */
export function AuthButton({ busy, children, icon, ...rest }: React.ButtonHTMLAttributes<HTMLButtonElement> & { busy?: boolean; icon?: string }) {
  return (
    <button
      type="submit"
      disabled={busy || rest.disabled}
      {...rest}
      className="group relative w-full h-14 overflow-hidden rounded-2xl bg-primary text-on-primary font-label text-label-lg flex items-center justify-center gap-2 lg:shadow-[0_16px_30px_-16px_var(--color-glow)] transition-all hover:bg-secondary-berry lg:hover:shadow-[0_20px_36px_-16px_var(--color-glow)] active:scale-[0.985] disabled:opacity-60 disabled:pointer-events-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"
    >
      <span aria-hidden className="absolute inset-y-0 -left-1/3 w-1/3 -skew-x-12 bg-white/20 translate-x-0 transition-transform duration-700 group-hover:translate-x-[420%]" />
      {icon && <Icon name={busy ? "progress_activity" : icon} size={20} className={busy ? "animate-spin" : ""} />}
      <span className="relative">{children}</span>
    </button>
  );
}

/** Placeholder while a sign-in form loads. */
export function FormSkeleton({ rows = 2 }: { rows?: number }) {
  return (
    <div className="flex flex-col gap-4" aria-hidden>
      {Array.from({ length: rows }, (_, i) => (
        <span key={i} className="h-14 rounded-2xl bg-surface-subtle animate-pulse" />
      ))}
      <span className="h-14 rounded-2xl bg-primary/25 animate-pulse" />
    </div>
  );
}
