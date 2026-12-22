import Link from "next/link";
import { Icon } from "./Icon";

export const PAGE_SIZE = 20;

/** Read ?page= safely: a whole number from 1 to a million. */
export function pageParam(v: string | string[] | undefined): number {
  const n = Number(typeof v === "string" ? v : 1);
  return Number.isInteger(n) && n > 0 && n <= 1_000_000 ? n : 1;
}

/** Page numbers to show: first, last, and two either side of the current one, with gaps as "…". */
function pages(current: number, last: number): (number | "…")[] {
  const out: (number | "…")[] = [];
  for (let n = 1; n <= last; n++) {
    if (n === 1 || n === last || Math.abs(n - current) <= 1) out.push(n);
    else if (out[out.length - 1] !== "…") out.push("…");
  }
  return out;
}

/**
 * Page buttons as plain links, so they work without JavaScript and keep the other
 * search params (e.g. the selected tab). Renders nothing when everything fits on one page.
 */
export function Pager({
  page,
  total,
  pageSize = PAGE_SIZE,
  basePath,
  params = {},
  noun = "items",
}: {
  page: number;
  total: number;
  pageSize?: number;
  basePath: string;
  params?: Record<string, string | undefined>;
  noun?: string;
}) {
  const last = Math.max(1, Math.ceil(total / pageSize));
  if (total <= pageSize && page === 1) return null;
  const href = (n: number) => {
    const q = new URLSearchParams();
    for (const [k, v] of Object.entries(params)) if (v) q.set(k, v);
    if (n > 1) q.set("page", String(n));
    const s = q.toString();
    return s ? `${basePath}?${s}` : basePath;
  };
  const from = Math.min(total, (page - 1) * pageSize + 1);
  const to = Math.min(total, page * pageSize);
  const arrow = "w-9 h-9 rounded-full border border-outline-variant bg-surface-card flex items-center justify-center text-on-surface transition-colors hover:bg-soft-blush hover:text-primary";
  const off = "w-9 h-9 rounded-full border border-outline-variant/60 flex items-center justify-center text-text-secondary/50";

  return (
    <nav aria-label="Pages" className="flex flex-wrap items-center justify-between gap-3 px-5 py-3.5 border-t border-outline-variant/70">
      <p className="text-body-sm text-text-secondary tabular-nums">
        {total === 0 ? `No ${noun}` : from > to || (page - 1) * pageSize >= total ? `Nothing on page ${page} — there are ${last} page${last > 1 ? "s" : ""}` : `${from}–${to} of ${total.toLocaleString("en-GB")} ${noun}`}
      </p>
      <ul className="flex items-center gap-1.5">
        <li>
          {page > 1 ? (
            <Link href={href(page - 1)} aria-label="Previous page" className={arrow} scroll={false}>
              <Icon name="chevron_left" size={20} />
            </Link>
          ) : (
            <span className={off} aria-hidden="true">
              <Icon name="chevron_left" size={20} />
            </span>
          )}
        </li>
        {pages(page, last).map((n, i) =>
          n === "…" ? (
            <li key={`gap-${i}`} className="w-6 text-center text-text-secondary max-sm:hidden" aria-hidden="true">
              …
            </li>
          ) : (
            <li key={n} className="max-sm:[&:not(:has([aria-current]))]:hidden">
              <Link
                href={href(n)}
                scroll={false}
                aria-current={n === page ? "page" : undefined}
                aria-label={`Page ${n}`}
                className={`min-w-9 h-9 px-2 rounded-full flex items-center justify-center font-label text-label-md tabular-nums transition-all ${
                  n === page ? "bg-primary text-on-primary shadow-[0_10px_20px_-12px_var(--color-glow)]" : "border border-outline-variant bg-surface-card text-on-surface hover:bg-soft-blush"
                }`}
              >
                {n}
              </Link>
            </li>
          ),
        )}
        <li>
          {page < last ? (
            <Link href={href(page + 1)} aria-label="Next page" className={arrow} scroll={false}>
              <Icon name="chevron_right" size={20} />
            </Link>
          ) : (
            <span className={off} aria-hidden="true">
              <Icon name="chevron_right" size={20} />
            </span>
          )}
        </li>
      </ul>
    </nav>
  );
}
