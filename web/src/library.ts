import type { Inbox, InboxItem, ReadingStatus } from "./types.ts";

export type LibraryStatus = ReadingStatus | "new";
export type StatusFilter = LibraryStatus | "all";

export const statusOf = (item: InboxItem): LibraryStatus => item.reading_status ?? "new";

export function mergeLibrary(inbox: Inbox): InboxItem[] {
  const seen = new Set<string>();
  return [...inbox.reading, ...inbox.queued, ...inbox.recommended].filter((item) => {
    if (seen.has(item.paper_id)) return false;
    seen.add(item.paper_id);
    return true;
  });
}
