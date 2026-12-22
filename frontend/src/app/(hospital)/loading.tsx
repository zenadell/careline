/** Shown inside the dashboard shell while a page loads its data from the backend. */
export default function Loading() {
  return (
    <div role="status" aria-label="Loading" className="flex flex-col gap-5">
      <div className="h-9 w-64 rounded-2xl bg-surface-card animate-pulse" />
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        {[0, 1, 2, 3].map((i) => (
          <div key={i} className="h-40 cl-card animate-pulse" />
        ))}
      </div>
      <div className="h-80 cl-card animate-pulse" />
    </div>
  );
}
