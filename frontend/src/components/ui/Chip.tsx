/** A choice that can be on or off, as a pill. Several can be on. */
export function Chip({ label, small = false, ...input }: { label: string; small?: boolean } & Omit<React.InputHTMLAttributes<HTMLInputElement>, "type" | "className">) {
  return (
    <label
      className={`cursor-pointer select-none inline-flex items-center gap-1.5 rounded-full border border-outline-variant bg-surface-card font-label text-on-surface transition-all hover:bg-soft-blush has-[:disabled]:opacity-60 has-[:checked]:bg-primary has-[:checked]:border-primary has-[:checked]:text-on-primary has-[:checked]:shadow-[0_8px_18px_-10px_var(--color-glow)] has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-primary ${
        small ? "px-2.5 py-0.5 text-label-sm" : "px-3.5 py-1.5 text-label-md"
      }`}
    >
      <input type="checkbox" {...input} className="sr-only peer" />
      <span aria-hidden="true" className={`material-symbols-outlined !hidden peer-checked:!inline-block ${small ? "text-[14px]" : "text-[16px]"}`}>check</span>
      {label}
    </label>
  );
}
