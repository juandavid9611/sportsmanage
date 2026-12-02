# Shop jersey numbers (2026-12-02)

A player plays with one shirt number from 0 to 99. Inside a category (a workspace: vittoriacd has Masculino,
Femenino and Master) two players never share a number. Every combo of the shop asks for it, and some numbers are
reserved for a given player.

## Decisions

- **Storage, no infra change.** One claim item per (account, workspace, number) in the Order table, id
  `jersey#<account>#<workspace>#<n>`, like the order counter. It has no `account_id` attribute, so it never shows in
  the order lists (`account_id_index`) and never passes `OrderRepo.get_by_id`. Attributes: `claim_for`
  (`shop-jersey`), `account`, `workspace`, `number`, `state` (`reserved` or `taken`), `reserved` (true only for a
  reserved number), `owner_user_id` (the first owner), `owner_user_ids` (one or two ids: a person with two
  accounts), `order_ids` (string set of the orders holding it), `created_at`, `updated_at`.
- **Rules** (`api/core/jersey_numbers.py`, pure). A number is an int 0..99 (no bool, float or string). A user may
  claim a number with no claim (free) or one where they are an owner: their reserved number, or one they already
  hold (a second combo keeps it). Anything else is a 409 with a Spanish message. One user may hold several numbers
  (not forbidden by the request; an admin can cancel the order).
- **Order lines.** Every combo line needs `jerseyNumber`; a simple product refuses one. The order keeps its
  `workspace_id` (already sent by the web: the active workspace) and the buyer must be an ACTIVE member of it
  (`MembershipService.is_active_member`; `get_user_workspaces` also listed disabled memberships, so the shop no
  longer uses it). The uniform's printed number is the jersey number: when the selection does not send one it is
  filled, a different one is refused. Prices and the order code are untouched. Old orders without numbers keep
  working (no backfill).

## Race and atomicity

The claims are part of the create transaction: `TransactWriteItems` = order put, one stock decrement per product,
then one `Update` per distinct number with
`ConditionExpression: attribute_not_exists(id) OR (contains(owner_user_ids, :u) AND account = :acc AND workspace = :ws)`
(SET state taken, owner ids `if_not_exists`, `ADD order_ids :order`). Two buyers of the same free number: DynamoDB
serializes the two conditional writes; the second finds another owner and its whole transaction is cancelled (no
order, no stock taken). `CancellationReasons` tell a jersey conflict (409 "camiseta") from a stock conflict. A
pre-check read before the order code only avoids spending a code on an obvious conflict; it is not the guard. A
transaction holds at most 100 items: an order needing more is refused (400).

## Release and ownership

Cancel, delete (a soft cancel) and refund release the order's numbers in the SAME transaction as the status change
and the restock, built from the claims read just before:

- other orders still hold it: `DELETE order_ids :order` (condition: it holds it and size > 1);
- last order of a free number: `Delete` (condition: size = 1, holds it, not reserved): the number is free again;
- last order of a reserved number: back to `state = reserved`, `REMOVE order_ids` (condition: size = 1, reserved).

If a claim changed between the read and the write (another order of the same owner joined), the transaction is
cancelled on that claim's condition and is re-read and retried (3 attempts); a failed status condition is a real
conflict and is never retried. A failed charge cancels the order through the same path, so a claim never outlives
its order, and a claim is never removed while an order that holds it exists.

## Read API

`GET /shop/jersey-numbers?workspace_id=` (club guarded, account `admin`/`user`, and an active member of the
workspace) answers `{workspaceId, numbers: [{number, status}]}` for 0..99 with `free`, `taken`, `reserved` (for
someone else) or `mine` (held by or reserved for the caller). It never says whose a number is.

Access path: ONE strongly consistent `BatchGetItem` of the 100 deterministic keys `jersey#<acc>#<ws>#0..99` (the
batch limit is exactly 100 keys; unprocessed keys are retried). The table key is `id` only, so a prefix query is
impossible; this needs no index, no scan and no extra write per claim, unlike an index item per workspace (a second
item to keep in sync in every transaction) or a scan (cost grows with the orders).

## Web

The number is chosen on each combo line of the cart (step 0, always visited before paying), in a dialog with the
0..99 grid of the active workspace (`src/utils/jersey-numbers.js`, `node --test`). "Generar orden" waits until every
combo has an available number. A 409 keeps the cart, refreshes the grid and goes back to the cart. The number shows
in the cart, the order summary, the order-complete screen, the admin order list and detail, and on every garment of
the combo in the supplier Excel ("Número de camiseta" column). The product page no longer asks the uniform number.

## Reserved numbers script

`api/migrations/load_reserved_jersey_numbers.py --account-id <acc> --file <json outside the repo>` (dry run by
default, `--execute` writes, `--i-have-owner-ok` needed for non-dev tables). File:
`{"<workspace_id>": [{"number": 2, "user_ids": ["<uuid>"]}]}`. It prints the four table names first
(`ORDER_TABLE_NAME`, `USER_TABLE_NAME`, `MEMBERSHIPS_TABLE_NAME`, `WORKSPACE_TABLE_NAME`), refuses a dev/prod mix
and a file inside the repo, validates everything before writing (number 0..99 once per workspace, 1 or 2 distinct
user ids, each existing and an active member of that workspace, one reserved number per user and workspace, the
workspace in the account) and writes create-only (`attribute_not_exists(id)`). A claim already held by (or reserved
for) one of the file's ids is UPGRADED: `reserved = true` and the file's owners (a current holder is never removed),
state and orders kept, conditioned on the claim being as read; cancelling that order then gives the number back to
its owner. A second id added to the file later is applied the same way. A rerun reports "already loaded"; a number
held by another player is a CONFLICT (exit 1), never overwritten.
