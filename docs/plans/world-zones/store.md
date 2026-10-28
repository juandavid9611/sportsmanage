# World zone: CLUB STORE (id `store`)

Sources read on origin/develop: api `api/orders.py`, `api/products.py`, `services/order_service.py`, `order_rules.py`, `product_rules.py`, `repositories/order_repo_ddb.py`, `payment_request_service.py`; web `src/actions/{order,product}.js`, `sections/order/*`, `sections/product/*`, `routes/sections/dashboard.jsx`; infra `scripts/dev_seed/seed_test_data.py`.

## 1. Purpose and questions
Make staff act on the shop in under 10 seconds: what needs my hands today (stock, orders to chase) and is the shop earning. Prod has ZERO products today, so the zone must teach "open the shop" first.

- Admin: Which items are low or out of stock? Which orders wait on provider or delivery checks, and for how long? Which orders are unpaid? Revenue this month? Bestsellers?
- Coach: no shop role distinct from member (server roles are `admin`/`user`). Sees what a member sees.
- Member: Is the shop open, what is on sale, what is still available? What is the state of MY orders?
- Public: nothing. Orders and products require auth (`PermissionChecker(["admin","user"])`), and there is no public products endpoint. The store building is locked for public ("members only"), never data.

## 2. Real workflows today and gaps
1. Admin creates a product (`/dashboard/product/new`, `POST /products`; images via presigned URLs, non-atomic, so an orphan product can exist if upload fails). `publish` draft/published; `available` is sellable stock, `quantity` is the initial amount.
2. Member browses `/dashboard/shop/list` (published only), checks out (`POST /orders`). Server prices the order, rejects qty > available, decrements `available` and increments `totalSold` atomically (`create_with_stock`), creates a linked payment request (category `order`, due +7 days, `paymentRequestId`). If that fails the order auto-cancels and restocks.
3. Member pays through the payment request (upload proof, then admin approves in Payments). A `paid` payment event moves the order to `paid` (`_mark_order_paid`).
4. Admin works `/dashboard/order/list` and detail: toggles provider check (`POST /orders/{id}/provider-check`), delivery check (`/delivery-check`), then status via `PUT /orders/{id}`. `completed` requires BOTH checks. Transitions (`STATUS_TRANSITIONS`): pending to processing/paid/cancelled; processing to paid/completed/cancelled; paid to processing/completed/refunded/cancelled; completed to refunded; cancelled and refunded are terminal. Cancel or refund restocks.
5. `DELETE /orders/{id}` is a soft cancel (restock and cancels the payment request).

Gaps found:
- No low-stock threshold anywhere. `inventoryType` ("in stock/low stock/out of stock") is a manual label, so it must NOT be trusted; derive it from `available`.
- Orders have no `paidAt` or `completedAt` field. Age and revenue-by-day must come from `history[]` events (`order_status_changed` with `meta.to`), falling back to `createdAt`.
- `GET /orders` and `GET /products` return full unpaginated lists (fine at shop scale).
- Order detail exposes customer phone, address and IP. The world must never display them.
- Unpaid orders are not auto-cancelled. They hold stock until an admin cancels (stock hoarding risk). Overdue payment requests only append a `payment_overdue` event.

## 3. KPIs and alerts
All computed client-side from `useGetProducts()` and `useGetOrders()` (admin gets all, user gets own). No new API field is needed for v1.
- Low stock: published products with `0 < available <= LOW_STOCK` (const `LOW_STOCK = 5`, a pure function so it is tunable). Amber at >=1 item.
- Out of stock: published with `available == 0`. Red at >=1. This is the "Stock: low stock N items" card.
- Awaiting provider: orders in `paid|processing` with `providerCheck?.checked != true`. Amber if oldest age > 2 days, red if > 5 days (age from the `paid` history event time, else `createdAt`).
- Awaiting delivery: orders with provider checked but `deliveryCheck` not checked, same thresholds.
- Unpaid: `status == pending`. Amber if any, red if any older than 7 days (the payment due date). Also flag pending orders older than 7 days as stock-holding, so suggest cancel.
- Revenue this month: sum `totalAmount` for status `paid|completed` with the `paid` event (or `createdAt`) in the current calendar month (America/Bogota). Refunded and cancelled are excluded. Currency is COP and not stored per order, so reuse the web's existing money formatter.
- Items sold: sum `totalQuantity` over the same set. Bestsellers: top 3 by sum of `items[].quantity` over those orders this month, tie-broken by all-time `product.totalSold` (the field is net of cancel and refund).
- Catalog: published vs draft counts. Draft means not purchasable. A published product with price 0 or no image is a data-quality hint (no alert).
- Honest empty states: 0 products gives "Tienda sin productos" (admin CTA "Crear producto"). Products but 0 orders gives "Sin pedidos aun", with no revenue figure shown (show "-", never "$0 good").

## 4. WorldCard
- Title: "Tienda". `icon` shopping bag, `accent` teal.
- Admin rows: (1) "Stock": `3 bajo stock / 1 agotado`, tone warn or bad or good ("OK"); (2) "Por atender": `4 pedidos` (provider, delivery or unpaid), tone by age; (3) "Ingresos del mes": `$1.2M`, tone neutral.
- Member rows: "Productos": `7 disponibles`, "Mis pedidos": `1 activo`.
- Empty: single row "Tienda vacia", tone neutral (admin: "Crea tu primer producto").
- LIVE: true when any order was created or changed in the last 10 min (from `history[].time` or `createdAt`) or the data was refreshed within 90 s. Otherwise false. Refreshes every 60 s via SWR `refreshInterval` in the zone hook.

## 5. Panel (priority order)
1. Needs attention (admin): list of alert rows, each with an order or product, age badge and action buttons. Empty: "Nada pendiente".
2. Stock: table of published products sorted by `available` ascending (thumb, name, `available`/`quantity` bar, sale price badge). Rows with `available <= LOW_STOCK` are highlighted. Top 8, with a "Ver todos" link.
3. Orders pipeline: a five-step status strip (pending, processing, paid, completed, cancelled/refunded counts), then the 8 latest open orders (number, customer name, total, status chip, provider and delivery check icons, age). Customer name only for admin.
4. This month: revenue, items sold, a bestsellers bar chart (3 bars), and a daily revenue sparkline.
5. Member view: published product grid (cover, live price with struck-through `price` when `priceSale`) plus "my orders" list. CTA to the shop.
States: loading skeleton; error row with retry per section; 401/403 gives the forbidden state (locked card); per-section partial failure never blanks the panel.

## 6. Management actions (admin only; the server already enforces `admin`)
- Toggle provider check: `setOrderProviderCheck(id, checked, note)` / `POST /orders/{id}/provider-check`. No confirm for turning on. Turning off needs a confirm. Idempotent on the server (no event if unchanged), and the undo is the opposite toggle.
- Toggle delivery check: `setOrderDeliveryCheck`, same rules.
- Advance status: `updateOrder(id,{status})` / `PUT /orders/{id}`. Offer only the targets allowed by `STATUS_TRANSITIONS`, mirrored in a pure web helper. "Completed" is disabled until both checks are on, with a tooltip. Confirm dialog for `cancelled` and `refunded` (restocks, not undoable, both terminal). A 409 or 400 shows `err.detail` and revalidates.
- Cancel an unpaid order: same status call to `cancelled` (not `deleteOrder`, which also cancels the payment request, so use it only via the order screen).
- Deep-link, do not inline: edit product, create product, publish/draft toggle and restock (`/dashboard/product/:id/edit`; `updateProduct` needs the whole form and images). Order detail `/dashboard/order/:id`. Payment approval goes to the Payments screen (a paid proof makes the order paid automatically). Checkout and "buy" go to `/dashboard/shop`.
- No inline delete of products or orders. No actions for members.

## 7. 3D representation
A small storefront building with an awning, a shelf wall, and a delivery bay.
- Shelf boxes: one cube per published product, up to 12 (instanced mesh). Height is scaled by `available / max(quantity, 1)`. Low stock boxes are amber and out of stock boxes are red and flat. Zero products gives an empty shelf and a "CERRADO" sign (dim).
- Parcels at the delivery bay: one crate per open order that is waiting, up to 10 (amber if aged, green once delivery is checked), with a stack of pending ones outside the door.
- Sign over the door: lit green when revenue exists this month, otherwise off.
- Motion: crates bob gently only when the alerts exist. A new order triggers a one-shot pulse (a coin pop above the door). Reduced-motion turns all of it into static colors. All of it is low poly boxes and one instanced mesh.

## 8. Privacy and permissions
- Default: aggregates for everyone allowed. Admin sees counts, totals, product names and order numbers. Customer first name only on the order rows (the order has it already). Members see only their own orders (server-enforced by `customer.id == sub`). Public: locked. Never shown: phone, email, address, IP, card data.
- Dev full-data (`VITE_WORLD_FULL_DATA` and a dev host): the unlock is client-side only, so a non-admin still gets 403 on admin calls and shows forbidden. Admin gets full customer names and per-order rows. Still no address, phone or card data.

## 9. New API needs (separate tasks, none blocks v1)
- Optional: `GET /orders/summary?month=YYYY-MM` returning `{revenue, itemsSold, byStatus, awaitingProvider, awaitingDelivery, unpaid, oldestAwaitingAt, top:[{productId,qty}]}` (admin), to avoid pulling every order once the volume grows. Add `paidAt` to orders on the `paid` transition.
- Optional: `lowStockThreshold` on Product (default 5). Until then use the constant.

## 10. Tasks and ownership
Owner files: `src/sections/world/layers/store/{index.js (descriptor), store-building.jsx, store-panel.jsx, store-card.js, use-store-data.js, store-metrics.js, store-actions.js}`, plus `store-metrics.test.js`.
- T1 `store-metrics.js`: pure functions `lowStock`, `ordersAwaiting`, `orderAgeDays`, `monthRevenue`, `bestsellers`, `allowedTransitions`, `cardRows`. Acceptance (unit tests, no browser): the seed shapes give 1 out of stock (Morral), 1 low (Balon, 2); draft excluded; cancelled and refunded excluded from revenue; pending order of 8 days gives red; `completed` not offered without checks; empty inputs yield "empty" not zero; Bogota month boundary.
- T2 `use-store-data.js`: wraps `useGetProducts` and `useGetOrders` with 60 s refresh, role-aware (members get products plus own orders), and a forbidden flag.
- T3 `store-actions.js`: thin wrappers over `setOrderProviderCheck`, `setOrderDeliveryCheck`, `updateOrder` with confirm and error mapping. Smoke harness: a mocked axios shows 409 handling and cache sync.
- T4 Panel and Building. Owner eyeballs: shelf scale, color legibility of amber vs red, the empty "CERRADO" state, the confirm dialog, that the panel container width matches the world chrome.
- Shared one-line registry edits: `src/sections/world/layers/registry.js` (add `store`), `src/locales/langs/{es,en}/common.json` (`world_store_*` keys). No API files are touched in v1. Run `npm run lint` and `npm run build` project-wide before done.
