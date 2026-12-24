/** An on/off switch with its explanation. Works in a form (name, defaultChecked) or by itself (checked, onChange). */
export function Switch({ label, hint, ...input }: { label: string; hint?: string } & Omit<React.InputHTMLAttributes<HTMLInputElement>, "type" | "className">) {
  return (
    <label className="cursor-pointer flex items-center justify-between gap-3 rounded-2xl border border-outline-variant bg-canvas-raised px-3.5 py-3 has-[:disabled]:opacity-60">
      <span>
        <span className="block font-label text-label-md text-on-surface">{label}</span>
        {hint && <span className="block text-body-sm text-text-secondary">{hint}</span>}
      </span>
      <input type="checkbox" role="switch" {...input} className="sr-only peer" />
      <span
        aria-hidden="true"
        className="relative shrink-0 w-11 h-6 rounded-full bg-outline-variant transition-colors peer-checked:bg-primary peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-primary after:absolute after:top-0.5 after:left-0.5 after:w-5 after:h-5 after:rounded-full after:bg-white after:shadow after:transition-transform peer-checked:after:translate-x-5"
      />
    </label>
  );
}
