/** Shown inside the hospital shell while a page loads its data from the backend. */
export default function Loading() {
  return (
    <div role="status" aria-label="Loading" className="flex flex-col gap-gutter-md">
      <div className="h-9 w-64 rounded bg-surface-subtle animate-pulse" />
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-gutter-md">
        {[0, 1, 2].map((i) => (
          <div key={i} className="h-28 rounded-md bg-surface-card border border-outline-variant animate-pulse" />
        ))}
      </div>
      <div className="h-72 rounded-md bg-surface-card border border-outline-variant animate-pulse" />
    </div>
  );
}
