/** Soft placeholder while a mother page loads her data. */
export default function Loading() {
  return (
    <div role="status" aria-label="Loading" className="min-h-screen bg-cream flex flex-col gap-gutter-md p-gutter-md lg:p-gutter-xl max-w-6xl mx-auto w-full">
      <div className="h-10 w-56 rounded-full bg-surface-card animate-pulse" />
      <div className="h-56 rounded-[32px] bg-surface-card animate-pulse" />
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-gutter-md">
        <div className="h-36 rounded-[28px] bg-surface-card animate-pulse" />
        <div className="h-36 rounded-[28px] bg-surface-card animate-pulse" />
      </div>
    </div>
  );
}
