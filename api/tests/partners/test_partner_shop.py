"""The partners' shop end to end on the real tables (moto): products by owner, order requests with stock in the same
transaction, status changes with notifications, and the isolation between partners and clubs."""

from datetime import datetime, timezone

import boto3
import pytest

from core.partner_shop import owner_key
from core.partners import PartnerError
from repositories.partner_order_repo_ddb import PartnerOrderRepo
from repositories.product_repo_ddb import ProductRepo
from services.partner_shop_service import PartnerShopService
from services.product_service import ProductService
from tests.partners.support import CLUB, OTHER_CLUB, WS, invite_and_accept, make_world, new_partner


class FakeKeys:
    def product_image(self, account_id, product_id, filename):
        return f"dev/accounts/{account_id}/products/{product_id}/{filename}"


class FakeS3:
    _kb = FakeKeys()

    def get_s3_public_url(self, key):
        return f"https://cdn/{key}"

    def presign_product_image_put(self, *, account_id, product_id, filename, content_type, content_length=None):
        return {"url": f"https://s3/put/{self._kb.product_image(account_id, product_id, filename)}"}


class Notifier:
    def __init__(self):
        self.created, self.changed = [], []

    def partner_order_created(self, **kw):
        self.created.append(kw)

    def partner_order_status_changed(self, **kw):
        self.changed.append(kw)


class Workspaces:
    def get(self, workspace_id, account_id):
        return {"ws_main": {"name": "Sub-15 A"}}.get(workspace_id)


@pytest.fixture
def shop(finance_db, monkeypatch):
    monkeypatch.setenv("PRODUCT_TABLE_NAME", "test-Product")
    boto3.client("dynamodb", region_name="us-west-2").create_table(
        TableName="test-Product", BillingMode="PAY_PER_REQUEST",
        KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}, {"AttributeName": "sk", "KeyType": "RANGE"}],
        AttributeDefinitions=[{"AttributeName": a, "AttributeType": "S"} for a in ("pk", "sk", "account_id")],
        GlobalSecondaryIndexes=[{"IndexName": "account_id_index",
                                 "KeySchema": [{"AttributeName": "account_id", "KeyType": "HASH"}],
                                 "Projection": {"ProjectionType": "ALL"}}],
    )
    world = make_world()
    notifier = Notifier()
    svc = PartnerShopService(world.svc, ProductService(ProductRepo(), FakeS3()), PartnerOrderRepo(), world.users,
                             Workspaces(), world.memberships, notifier,
                             clock=lambda: datetime(2026, 12, 21, 15, tzinfo=timezone.utc))
    fl = new_partner(world, "FL Shop 10", "comercial")
    vass = new_partner(world, "Vass Red", "comercial")
    lab = new_partner(world, "Elite Motion Lab", "salud")
    fl_user = invite_and_accept(world, fl["id"], "ventas@flshop.co")
    vass_user = invite_and_accept(world, vass["id"], "hola@vassred.co")
    lab_user = invite_and_accept(world, lab["id"], "fisio@motionlab.co")
    world.users.add("player1", "jugador@correo.co", "Juan Pérez")
    world.users.rows["player1"]["phone_number"] = "+573001112233"
    world.memberships.add("player1", CLUB, "user")
    return {"svc": svc, "world": world, "notifier": notifier, "fl": fl, "vass": vass, "lab": lab,
            "fl_user": fl_user, "vass_user": vass_user, "lab_user": lab_user}


def _approve(s, product, price=None, partner="fl", club_price=None):
    """The club admin sets the player price (by default the club price: no margin)."""
    cost = product.club_price if club_price is None else club_price
    return s["svc"].set_player_price("admin1", CLUB, s[partner]["id"], product.id,
                                     {"player_price": cost if price is None else price, "club_price": cost})


def _product(s, user="fl_user", approve=True, **over):
    data = {"name": "Guayos FL", "price": 200000, "price_sale": 170000, "stock": 3, "category": "Ropa y calzado"}
    data.update(over)
    product = s["svc"].create_product(s[user], CLUB, data)
    if approve:
        _approve(s, product, partner=user.removesuffix("_user"))
    return product


def _order(s, product_id, qty=1, partner="fl", consent=True, user="player1"):
    return s["svc"].create_order(user, CLUB, {
        "partner_id": s[partner]["id"], "workspace_id": WS[CLUB], "contact_consent": consent,
        "lines": [{"product_id": product_id, "quantity": qty}],
    })


def _available(product_id):
    return int(ProductRepo().table.get_item(Key={"pk": f"PRODUCT#{product_id}", "sk": "PRODUCT"})["Item"]["available"])


def test_partner_products_are_stored_under_the_partner_not_the_club(shop):
    product = _product(shop)
    raw = ProductRepo().get_by_id(product.id, owner_key(shop["fl"]["id"]))
    assert raw and raw["account_id"] == f"partner-{shop['fl']['id']}"
    assert ProductRepo().list_all(CLUB) == []  # never in the club's own shop


def test_a_partner_never_sees_or_edits_another_partners_products(shop):
    product = _product(shop)
    assert shop["svc"].list_my_products(shop["vass_user"], CLUB) == []
    with pytest.raises(PartnerError) as exc:
        shop["svc"].update_product(shop["vass_user"], CLUB, product.id, {"name": "Robado"})
    assert exc.value.kind == "not_found"
    with pytest.raises(PartnerError):
        shop["svc"].delete_product(shop["vass_user"], CLUB, product.id)


def test_a_health_partner_has_no_shop(shop):
    with pytest.raises(PartnerError) as exc:
        shop["svc"].list_my_products(shop["lab_user"], CLUB)
    assert exc.value.kind == "forbidden"


def test_pause_hides_from_the_catalog_and_blocks_orders(shop):
    product = _product(shop)
    assert [c["product"].id for c in shop["svc"].catalog(CLUB)] == [product.id]
    shop["svc"].update_product(shop["fl_user"], CLUB, product.id, {"paused": True})
    assert shop["svc"].catalog(CLUB) == []
    with pytest.raises(PartnerError) as exc:
        _order(shop, product.id)
    assert exc.value.kind == "conflict"


def test_order_needs_the_contact_consent(shop):
    product = _product(shop)
    with pytest.raises(PartnerError) as exc:
        _order(shop, product.id, consent=False)
    assert exc.value.kind == "invalid"


def test_order_takes_stock_uses_agreement_price_and_snapshots_the_buyer(shop):
    product = _product(shop)
    order = _order(shop, product.id, qty=2)
    assert order["total"] == 340000 and order["items"][0]["regular_price"] == 200000
    assert order["buyer"] == {"name": "Juan Pérez", "email": "jugador@correo.co", "phone": "+573001112233",
                              "team": "Sub-15 A"}
    assert order["status"] == "received" and order["payment"] == {"mode": "coordinated", "status": "not_applicable"}
    assert _available(product.id) == 1
    assert shop["notifier"].created[0]["partner_emails"] == ["ventas@flshop.co"]
    with pytest.raises(PartnerError) as exc:
        _order(shop, product.id, qty=2)  # only 1 left
    assert exc.value.kind == "conflict"


def test_unlimited_products_have_no_stock_limit(shop):
    product = _product(shop, stock=None)
    _order(shop, product.id, qty=40)
    _order(shop, product.id, qty=40)


def test_a_product_cannot_be_ordered_through_another_partner(shop):
    product = _product(shop)
    with pytest.raises(PartnerError):
        _order(shop, product.id, partner="vass")


def test_status_flow_notifies_the_player_and_cancel_gives_stock_back(shop):
    product = _product(shop)
    order = _order(shop, product.id, qty=2)
    svc = shop["svc"]
    assert svc.set_status(shop["fl_user"], CLUB, order["id"], "preparing")["status"] == "preparing"
    assert shop["notifier"].changed[-1] == {"email": "jugador@correo.co", "partner_name": "FL Shop 10",
                                            "order_number": order["number"], "status_label": "En preparación"}
    done = svc.set_status(shop["fl_user"], CLUB, order["id"], "cancelled")
    assert [h["status"] for h in done["history"]] == ["received", "preparing", "cancelled"]
    assert _available(product.id) == 3
    with pytest.raises(PartnerError) as exc:
        svc.set_status(shop["fl_user"], CLUB, order["id"], "preparing")
    assert exc.value.kind == "conflict"


def test_a_partner_never_sees_or_moves_another_partners_orders(shop):
    product = _product(shop)
    order = _order(shop, product.id)
    assert shop["svc"].list_my_orders(shop["vass_user"], CLUB) == []
    for call in (lambda: shop["svc"].get_my_order(shop["vass_user"], CLUB, order["id"]),
                 lambda: shop["svc"].set_status(shop["vass_user"], CLUB, order["id"], "delivered")):
        with pytest.raises(PartnerError) as exc:
            call()
        assert exc.value.kind == "not_found"
    assert len(shop["svc"].list_my_orders(shop["fl_user"], CLUB)) == 1


def test_a_disabled_link_closes_the_shop_for_partner_and_club(shop):
    product = _product(shop)
    shop["world"].svc.set_link_status(CLUB, shop["fl"]["id"], "disabled")
    assert shop["svc"].catalog(CLUB) == []
    assert shop["svc"].catalog_partners(CLUB) == [
        {"id": shop["vass"]["id"], "name": "Vass Red", "description": None, "logo_url": None,
         "contact_phone": None, "website": None}]
    with pytest.raises(PartnerError):
        _order(shop, product.id)
    with pytest.raises(PartnerError):
        shop["svc"].list_my_orders(shop["fl_user"], CLUB)


def test_other_club_never_sees_this_clubs_partners_or_orders(shop):
    product = _product(shop)
    _order(shop, product.id)
    assert shop["svc"].catalog(OTHER_CLUB) == [] and shop["svc"].all_orders(OTHER_CLUB) == []
    assert len(shop["svc"].all_orders(CLUB)) == 1


def test_member_sees_only_own_orders_and_summary_counts_the_month(shop):
    product = _product(shop, stock=None)
    _order(shop, product.id, qty=2)
    shop["world"].users.add("player2", "otro@correo.co")
    shop["world"].memberships.add("player2", CLUB, "user")
    cancelled = _order(shop, product.id, user="player2")
    shop["svc"].set_status(shop["fl_user"], CLUB, cancelled["id"], "cancelled")
    assert len(shop["svc"].my_orders("player1", CLUB)) == 1
    summary = shop["svc"].my_summary(shop["fl_user"], CLUB)
    assert summary["orders_this_month"] == 1 and summary["sold_this_month"] == 340000
    assert summary["top_products"] == [{"product_id": product.id, "name": "Guayos FL", "quantity": 2}]
    assert summary["by_status"]["cancelled"] == 1 and summary["open_orders"] == 1


def test_images_are_presigned_and_added_only_on_own_products(shop):
    from api.schemas.files import ImageFileSpec

    product = _product(shop)
    owner = owner_key(shop["fl"]["id"])
    files = [ImageFileSpec(file_name="guayo.png", content_type="image/png", size=1000)]
    urls = shop["svc"].presign_images(shop["fl_user"], CLUB, product.id, files)
    assert urls == {"guayo.png": f"https://s3/put/dev/accounts/{owner}/products/{product.id}/guayo.png"}
    assert shop["svc"].add_images(shop["fl_user"], CLUB, product.id, ["guayo.png"]) == [
        f"dev/accounts/{owner}/products/{product.id}/guayo.png"]
    assert shop["svc"].list_my_products(shop["fl_user"], CLUB)[0].cover_url.endswith("/guayo.png")
    for call in (lambda: shop["svc"].presign_images(shop["vass_user"], CLUB, product.id, files),
                 lambda: shop["svc"].add_images(shop["vass_user"], CLUB, product.id, ["x.png"])):
        with pytest.raises(PartnerError) as exc:
            call()
        assert exc.value.kind == "not_found"


def test_a_stale_stock_from_the_edit_form_does_not_overwrite_orders(shop):
    product = _product(shop)  # 3 units; the partner opens the form now (stock_base 3)
    _order(shop, product.id, qty=2)  # meanwhile a player takes 2
    with pytest.raises(PartnerError) as exc:
        shop["svc"].update_product(shop["fl_user"], CLUB, product.id, {"stock": 10, "stock_base": 3})
    assert exc.value.kind == "conflict" and "ahora hay 1" in exc.value.message
    assert _available(product.id) == 1
    out = shop["svc"].update_product(shop["fl_user"], CLUB, product.id, {"stock": 10, "stock_base": 1})
    assert out.available == 10
    out = shop["svc"].update_product(shop["fl_user"], CLUB, product.id, {"stock": None})
    assert out.inventory_type == "unlimited"
    out = shop["svc"].update_product(shop["fl_user"], CLUB, product.id, {"stock": 4})
    assert out.inventory_type == "stocked" and out.available == 4


def test_editing_other_fields_never_touches_the_stock(shop):
    product = _product(shop)
    _order(shop, product.id, qty=1)
    shop["svc"].update_product(shop["fl_user"], CLUB, product.id, {"name": "Guayos FL 2027", "price_sale": None})
    assert _available(product.id) == 2


def test_order_numbers_are_consecutive_per_partner_and_club(shop):
    fl = _product(shop, stock=None)
    vass = _product(shop, user="vass_user", stock=None, name="Proteína")
    numbers = [_order(shop, fl.id)["number"], _order(shop, fl.id)["number"], _order(shop, vass.id, partner="vass")["number"]]
    assert numbers == ["0001", "0002", "0001"]


def test_the_admin_sees_who_ordered_but_not_the_contact(shop):
    product = _product(shop)
    _order(shop, product.id)
    buyer = shop["svc"].all_orders(CLUB)[0]["buyer"]
    assert buyer == {"name": "Juan Pérez", "team": "Sub-15 A"}
    assert shop["svc"].list_my_orders(shop["fl_user"], CLUB)[0]["buyer"]["phone"] == "+573001112233"


def test_no_notification_for_a_buyer_without_email(shop):
    product = _product(shop)
    shop["world"].users.add("player3", "sin@correo.co")
    shop["world"].users.rows["player3"]["email"] = ""
    shop["world"].memberships.add("player3", CLUB, "user")
    order = _order(shop, product.id, user="player3")
    shop["svc"].set_status(shop["fl_user"], CLUB, order["id"], "ready")
    assert shop["notifier"].changed == []


def test_the_month_is_counted_in_colombia_time():
    from core.partner_shop import local_month, summarize

    # 8 pm on Dec 31 in Bogotá is already Jan 1 in UTC: it is still December for the partner.
    assert local_month("2027-01-01T01:00:00+00:00") == "2026-12"
    assert local_month(datetime(2027, 1, 1, 4, 59, tzinfo=timezone.utc)) == "2026-12"
    assert local_month(datetime(2027, 1, 1, 5, 0, tzinfo=timezone.utc)) == "2027-01"
    orders = [{"status": "received", "created_at": "2027-01-01T01:00:00+00:00", "total": 10, "items": []}]
    assert summarize(orders, datetime(2026, 12, 31, 23, tzinfo=timezone.utc))["orders_this_month"] == 1
    assert summarize(orders, datetime(2027, 1, 2, 12, tzinfo=timezone.utc))["orders_this_month"] == 0


def test_a_stock_conflict_saves_nothing(shop):
    product = _product(shop)
    _order(shop, product.id, qty=2)
    with pytest.raises(PartnerError):
        shop["svc"].update_product(shop["fl_user"], CLUB, product.id,
                                   {"name": "Nombre nuevo", "stock": 10, "stock_base": 3})
    assert shop["svc"].list_my_products(shop["fl_user"], CLUB)[0].name == "Guayos FL"


def test_an_invalid_field_saves_nothing_either(shop):
    product = _product(shop)
    with pytest.raises(PartnerError) as exc:
        shop["svc"].update_product(shop["fl_user"], CLUB, product.id,
                                   {"price_sale": 999999, "stock": 9, "stock_base": 3})
    assert exc.value.kind == "invalid" and _available(product.id) == 3


def test_a_transient_conflict_is_retried_and_then_reported_as_busy(monkeypatch, shop):
    from repositories import partner_order_repo_ddb as repo_mod
    from repositories.ddb_transactions import TransactionConflict

    product = _product(shop, stock=None)
    real = repo_mod.transact_write
    calls = {"n": 0}

    def flaky(items):
        calls["n"] += 1
        if calls["n"] == 1:
            raise TransactionConflict(["TransactionConflict", "None"])
        return real(items)

    monkeypatch.setattr(repo_mod, "transact_write", flaky)
    shop["svc"]._orders._sleep = lambda s: None
    assert _order(shop, product.id)["status"] == "received" and calls["n"] == 2

    monkeypatch.setattr(repo_mod, "transact_write",
                        lambda items: (_ for _ in ()).throw(TransactionConflict(["TransactionConflict"])))
    with pytest.raises(PartnerError) as exc:
        _order(shop, product.id)
    assert "muchos pedidos" in exc.value.message


# ---- the club's margin: regular price 200.000, club price 175.000, player price 180.000 ------------------------------

def _whey(shop, **over):
    return _product(shop, user="vass_user", approve=False, name="Proteína", price=200000, price_sale=175000, stock=20,
                    **over)


def test_a_product_waits_for_the_player_price(shop):
    product = _whey(shop)
    assert product.club_price == 175000 and product.player_price is None
    assert shop["svc"].catalog(CLUB) == []
    with pytest.raises(PartnerError) as exc:
        _order(shop, product.id, partner="vass")
    assert exc.value.kind == "conflict" and _available(product.id) == 20
    _approve(shop, product, 180000, partner="vass")
    listed = shop["svc"].catalog(CLUB)[0]["product"]
    assert (listed.price, listed.price_sale) == (200000, 180000)
    assert "175000" not in listed.model_dump_json()  # the player never gets the club price
    assert shop["svc"].list_my_products(shop["vass_user"], CLUB)[0].player_price == 180000


def test_the_player_price_stays_between_the_club_and_the_regular_price(shop):
    product = _whey(shop)
    for price in (174999, 200001):
        with pytest.raises(PartnerError) as exc:
            _approve(shop, product, price, partner="vass")
        assert exc.value.kind == "invalid"
    _approve(shop, product, 200000, partner="vass")  # no discount for the player: no struck-through price
    assert shop["svc"].catalog(CLUB)[0]["product"].price_sale is None


def test_the_club_does_not_approve_a_price_it_did_not_see(shop):
    product = _whey(shop)
    shop["svc"].update_product(shop["vass_user"], CLUB, product.id, {"price_sale": 178000})
    with pytest.raises(PartnerError) as exc:
        _approve(shop, product, 180000, partner="vass", club_price=175000)
    assert exc.value.kind == "conflict"


def test_a_raise_of_the_club_price_needs_a_new_approval_and_a_cut_does_not(shop):
    product = _whey(shop)
    _approve(shop, product, 180000, partner="vass")
    out = shop["svc"].update_product(shop["vass_user"], CLUB, product.id, {"price_sale": 170000})
    assert out.player_price == 180000
    out = shop["svc"].update_product(shop["vass_user"], CLUB, product.id, {"price_sale": 176000})
    assert out.player_price is None and shop["svc"].catalog(CLUB) == []
    out = shop["svc"].update_product(shop["vass_user"], CLUB, product.id, {"price": 179000, "price_sale": 170000})
    assert out.player_price is None  # the player would pay more than the regular price


def test_an_order_is_refused_when_the_price_changed_after_the_buyer_saw_it(shop):
    product = _product(shop, stock=3)  # player price 170000
    line = {"product_id": product.id, "quantity": 1, "unit_price": 170000}
    order = {"partner_id": shop["fl"]["id"], "workspace_id": WS[CLUB], "contact_consent": True, "lines": [line]}
    _approve(shop, product, price=180000)
    with pytest.raises(PartnerError) as exc:
        shop["svc"].create_order("player1", CLUB, order)
    assert exc.value.kind == "conflict" and "precio" in str(exc.value)
    assert _available(product.id) == 3
    line["unit_price"] = 180000
    assert shop["svc"].create_order("player1", CLUB, order)["total"] == 180000


def test_the_order_keeps_its_prices_and_the_margin_counts_when_delivered(shop):
    product = _whey(shop)
    _approve(shop, product, 180000, partner="vass")
    svc = shop["svc"]
    order = _order(shop, product.id, qty=2, partner="vass")
    assert order["total"] == 360000
    assert order["club_earnings"] is None and order["items"][0]["club_price"] is None  # the buyer's view
    assert svc.my_orders("player1", CLUB)[0]["club_earnings"] is None
    cancelled = _order(shop, product.id, partner="vass")
    svc.set_status(shop["vass_user"], CLUB, cancelled["id"], "cancelled")
    assert svc.settlements(CLUB) == []

    shop["svc"].update_product(shop["vass_user"], CLUB, product.id, {"price_sale": 100000})
    assert svc.set_status(shop["vass_user"], CLUB, order["id"], "delivered")["club_earnings"] == 10000
    row = {"month": "2026-12", "partner_id": shop["vass"]["id"], "partner_name": "Vass Red", "orders": 1, "units": 2,
           "sold": 360000, "club_earnings": 10000}
    assert svc.settlements(CLUB) == [row] and svc.settlements(OTHER_CLUB) == []
    assert svc.my_summary(shop["vass_user"], CLUB)["settlements"] == [row]
    assert svc.my_summary(shop["fl_user"], CLUB)["settlements"] == []


def test_the_accounts_go_to_the_month_of_delivery():
    from core.partner_shop import settle

    order = {"partner_id": "p", "status": "delivered", "created_at": "2026-12-30T10:00:00+00:00", "total": 180000,
             "items": [{"quantity": 1, "club_margin": 5000}],
             "history": [{"status": "received", "at": "2026-12-30T10:00:00+00:00"},
                         {"status": "delivered", "at": "2027-01-03T10:00:00+00:00"}]}
    legacy = {**order, "items": [{"quantity": 1}], "history": order["history"][:1]}
    assert [(r["month"], r["club_earnings"]) for r in settle([order, legacy])] == [("2027-01", 5000), ("2026-12", 0)]


def test_admin_products_lists_paused_and_pending_ones_of_active_partners(shop):
    _whey(shop, paused=True)
    _product(shop)
    rows = shop["svc"].admin_products(CLUB)
    assert [(r["partner_name"], r["product"].publish, r["product"].player_price) for r in rows] == [
        ("FL Shop 10", "published", 170000), ("Vass Red", "draft", None)]
    assert shop["svc"].admin_products(OTHER_CLUB) == []
    with pytest.raises(PartnerError) as exc:  # a product through another partner
        shop["svc"].set_player_price("admin1", CLUB, shop["fl"]["id"], rows[1]["product"].id,
                                     {"player_price": 180000, "club_price": 175000})
    assert exc.value.kind == "not_found"
