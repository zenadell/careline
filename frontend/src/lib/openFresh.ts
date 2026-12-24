/**
 * Opens a page of this site from scratch, after signing in or out. Next keeps in memory where every address led, also "/mother → please
 * sign in", and router.refresh() does not forget that: whoever came from the front page signed in and was shown the sign-in page again.
 * It never resolves, so that a button stays busy until the new page is there. And after signing out nothing of a patient stays in memory.
 */
export function openFresh(path: string): Promise<never> {
  window.location.replace(path);
  return new Promise<never>(() => {});
}
