/** Users among these SteamID64s. D1 allows at most 100 bound parameters per query, so look them up in chunks. */
export async function signedUp(db: D1Database, ids: string[]): Promise<Record<string, unknown>[]> {
  const friends: Record<string, unknown>[] = [];
  for (let i = 0; i < ids.length; i += 100) {
    const chunk = ids.slice(i, i + 100);
    const qs = chunk.map((_, j) => `?${j + 1}`).join(",");
    const { results } = await db.prepare(`SELECT steam_id, display_name, avatar_url FROM users WHERE steam_id IN (${qs})`)
      .bind(...chunk).all();
    friends.push(...results);
  }
  return friends;
}
