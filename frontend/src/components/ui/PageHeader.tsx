export function PageHeader({
  title,
  description,
  actions,
}: {
  title: string;
  description?: string;
  actions?: React.ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-3 cl-fade-up">
      <div>
        <h1 className="font-headline text-[22px] leading-7 tracking-tight text-on-surface">{title}</h1>
        {description && <p className="text-body-sm text-text-secondary">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}
