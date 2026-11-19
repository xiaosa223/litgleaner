import type { InboxItem, ReadingStatus } from "./types.ts";

export type LibraryStatus = ReadingStatus | "new";
export type StatusFilter = LibraryStatus | "all";

export const statusOf = (item: InboxItem): LibraryStatus => item.reading_status ?? "new";
