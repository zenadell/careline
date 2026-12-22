/** Placeholder shown while the dashboard shell loads who is signed in. */
export function ShellFallback() {
  return (
    <div className="min-h-screen bg-canvas lg:p-4 flex gap-4" role="status" aria-label="Loading">
      <div className="hidden lg:block w-[248px] shrink-0 h-[calc(100vh-2rem)] cl-card !rounded-[28px] animate-pulse" />
      <div className="flex-1 flex flex-col gap-5 p-4 lg:p-2">
        <div className="h-12 w-72 rounded-2xl bg-surface-card animate-pulse" />
        <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
          {[0, 1, 2, 3].map((i) => (
            <div key={i} className="h-40 cl-card animate-pulse" />
          ))}
        </div>
        <div className="h-80 cl-card animate-pulse" />
      </div>
    </div>
  );
}
