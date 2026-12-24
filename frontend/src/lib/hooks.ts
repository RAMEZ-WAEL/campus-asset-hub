import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router";

import { ApiError } from "../api/client";

export function useDebounced<T>(value: T, delay = 300): T {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const handle = window.setTimeout(() => setDebounced(value), delay);
    return () => window.clearTimeout(handle);
  }, [value, delay]);
  return debounced;
}

type Patch<K extends string> = Partial<Record<K | "page", string>>;

/**
 * List filters stored in the URL so views are shareable and survive reloads.
 *
 * `update` applies several changes in one navigation. Calling `set` twice in a
 * row does not work: React Router gives both calls the same starting URL, so
 * the second one undoes the first.
 *
 * Changing a filter goes back to page one, except for the keys in `keepPage`,
 * which open something on top of the list and leave the list itself alone.
 */
export function useUrlFilters<K extends string>(keys: readonly K[], keepPage: readonly K[] = []) {
  const [params, setParams] = useSearchParams();
  const values = Object.fromEntries(keys.map((k) => [k, params.get(k) ?? ""])) as Record<K, string>;
  const page = Math.max(1, Math.floor(Number(params.get("page") ?? "1")) || 1);

  const update = (patch: Patch<K>) => {
    setParams(
      (current) => {
        const next = new URLSearchParams(current);
        for (const [key, value] of Object.entries(patch) as Array<[K | "page", string]>) {
          if (value) next.set(key, value);
          else next.delete(key);
          if (key !== "page" && !keepPage.includes(key) && patch.page === undefined) next.delete("page");
        }
        return next;
      },
      { replace: true },
    );
  };
  const set = (key: K, value: string) => update({ [key]: value } as Patch<K>);
  const setPage = (p: number) => update({ page: p > 1 ? String(p) : "" } as Patch<K>);
  return { values, page, set, update, setPage };
}

/**
 * Text for a search box whose committed value lives in the URL. Typing commits
 * after a short pause; when the URL changes from outside (a menu link, the
 * back button) the box follows it.
 */
export function useSearchBox(urlValue: string, commit: (value: string) => void) {
  const [text, setText] = useState(urlValue);
  const committed = useRef(urlValue);
  const debounced = useDebounced(text);
  useEffect(() => {
    if (urlValue !== committed.current) {
      committed.current = urlValue;
      setText(urlValue);
    }
  }, [urlValue]);
  useEffect(() => {
    if (debounced !== committed.current) {
      committed.current = debounced;
      commit(debounced);
    }
    // Only a pause in typing commits; `commit` is a new function on every render.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [debounced]);
  return [text, setText] as const;
}

/**
 * The API answers 404 for a page past the end, which happens after removing the
 * last row of the last page or following an old link. Step back instead of
 * showing "not found". Returns true while doing so.
 */
export function usePageFallback(error: unknown, page: number, setPage: (page: number) => void): boolean {
  const past = page > 1 && error instanceof ApiError && error.isNotFound;
  const cameFrom = useRef(0);
  useEffect(() => {
    if (!past) return;
    // One step covers "I just removed the last row"; anything further off is an old link.
    const alreadyStepped = cameFrom.current === page + 1;
    cameFrom.current = page;
    setPage(alreadyStepped ? 1 : page - 1);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [past, page]);
  return past;
}
