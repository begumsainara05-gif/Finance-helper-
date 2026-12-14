import { financeApi, type ApiClient, type ApiSession } from "../api/financeApi";

export const CLIENT_DIRECTORY_PAGE_SIZE = 100;
export const MAX_CLIENT_DIRECTORY_ITEMS = 10_000;

export async function loadClientDirectory(
  session: ApiSession,
  status?: "active" | "archived"
): Promise<{ items: ApiClient[]; totalCount: number; truncated: boolean }> {
  const first = await financeApi.listClients(session, {
    limit: CLIENT_DIRECTORY_PAGE_SIZE,
    offset: 0,
    ...(status ? { status } : {})
  });
  const totalCount = Number.isFinite(first.total_count) ? first.total_count : first.items.length;
  const targetCount = Math.min(totalCount, MAX_CLIENT_DIRECTORY_ITEMS);
  const items = [...first.items];
  const offsets = Array.from(
    { length: Math.ceil(Math.max(0, targetCount - items.length) / CLIENT_DIRECTORY_PAGE_SIZE) },
    (_, index) => items.length + index * CLIENT_DIRECTORY_PAGE_SIZE
  );

  for (let index = 0; index < offsets.length; index += 5) {
    const pages = await Promise.all(offsets.slice(index, index + 5).map(offset =>
      financeApi.listClients(session, {
        limit: CLIENT_DIRECTORY_PAGE_SIZE,
        offset,
        ...(status ? { status } : {})
      })
    ));
    for (const page of pages) items.push(...page.items);
    if (pages.some(page => page.items.length < CLIENT_DIRECTORY_PAGE_SIZE)) break;
  }

  const uniqueItems = [...new Map(items.map(client => [client.id, client])).values()]
    .filter(client => !status || client.status === status)
    .slice(0, MAX_CLIENT_DIRECTORY_ITEMS);

  return {
    items: uniqueItems,
    totalCount,
    truncated: totalCount > uniqueItems.length
  };
}
