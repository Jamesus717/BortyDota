# Delete a player's data (when they ask)

Reply within one month (privacy page). Get their SteamID64 and check the request really comes from them.

1. **Subscription first.** Deleting the row does not stop Stripe charging. Find their customer ID:
   `SELECT plan, stripe_customer_id FROM users WHERE steam_id = 'STEAMID';`
   If there is one, cancel every running subscription in the Stripe dashboard (also check for a second customer
   with the same email). Do this even if `plan` says `free`. Note the ID: it is gone after step 2.
2. **Run in the D1 console** (database `wpa-profiles`), with their ID in place of `STEAMID`:

   ```sql
   DELETE FROM game_history WHERE steam_id = 'STEAMID';
   DELETE FROM report_cache WHERE steam_id = 'STEAMID';
   DELETE FROM users WHERE steam_id = 'STEAMID';
   ```

3. Ask them to sign out (before step 2 if you can): a still signed-in browser can save a report again.

Stripe keeps its own payment records; this does not remove them.
