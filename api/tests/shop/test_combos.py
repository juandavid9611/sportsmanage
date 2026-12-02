"""Pretemporada combos built from the club's products: configuration on the combo product, what the buyer chooses
when ordering (product, size, name and number) and the charge (installments, due date). Pure rules + services with
in-memory fakes."""
import os
import unittest
from decimal import Decimal

os.environ.setdefault("AWS_DEFAULT_REGION", "us-west-2")

from api.schemas.orders import OrderCreate
from api.schemas.products import ProductCreate, ProductUpdate
from repositories.product_repo_ddb import ProductRepo
from services.combo_rules import (ComboError, check_combo_products, combo_product_ids, installment_settings,
                                  normalize_combo, validate_selections, wire_combo)
from services.order_rules import ShopError
from services.order_service import OrderService
from services.product_service import ProductService
from tests.shop.test_order_service import BODY, FakeMembership, FakeNotifier, FakeOrderRepo, FakePR, FakeS3, product
from tests.shop.test_product_service import FakeRepo
from tests.shop.test_product_service import FakeS3 as ProductS3

SIZES = ["S", "M", "L", "XL"]


def catalog():
    """The garments the admin creates first (registration and uniform as drafts: not sold alone)."""
    def p(pid, name, sizes=(), personalization=False, publish="published", colors=()):
        return product(id=pid, name=name, sizes=list(sizes), colors=list(colors), price=Decimal("1000"),
                       price_sale=None,
                       publish=publish, personalization=personalization, images=[f"k/{pid}.png"])
    return {
        "insc": p("insc", "Inscripción 2027", publish="draft"),
        "unif": p("unif", "Uniforme", SIZES, personalization=True, publish="draft",
                  colors=["Manga corta", "Manga larga"]),
        "medias": p("medias", "Medias y gemeleras", ["Única"]),
        "chaq": p("chaq", "Chaqueta", SIZES),
        "saco": p("saco", "Saco", ["M", "L"]),
    }


def full_combo(**overrides):
    """The FULL combo of the image: Inscripción + Uniforme* + Medias y gemeleras + Chaqueta o saco. The registration
    is an item of the combo only (no product in the shop)."""
    combo = {
        "items": [
            {"key": "inscripcion", "name": "Inscripción", "productIds": []},
            {"key": "uniforme", "name": "Uniforme", "productIds": ["unif"]},
            {"key": "medias", "name": "Medias y gemeleras", "productIds": ["medias"]},
            {"key": "chaqueta_saco", "name": "Chaqueta o saco", "productIds": ["chaq", "saco"]},
        ],
        "allowInstallments": True,
        "maxInstallments": 3,
        "paymentDueDate": "2027-01-31",
    }
    combo.update(overrides)
    return combo


def full_selections(**overrides):
    selections = {
        "uniforme": {"size": "M", "color": "Manga larga", "name": " Dani ", "number": "10"},
        "medias": {"size": "Única"},
        "chaqueta_saco": {"productId": "saco", "size": "L"},
    }
    selections.update(overrides)
    return selections


class TestNormalizeCombo(unittest.TestCase):
    def test_full_combo_is_stored_snake_case(self):
        combo = normalize_combo(full_combo())
        self.assertEqual(combo["items"][3], {"key": "chaqueta_saco", "name": "Chaqueta o saco",
                                             "product_ids": ["chaq", "saco"]})
        self.assertEqual((combo["allow_installments"], combo["max_installments"], combo["payment_due_date"]),
                         (True, 3, "2027-01-31"))
        self.assertEqual(combo["items"][0]["product_ids"], [])  # only in the combo
        self.assertEqual(combo_product_ids(combo), ["unif", "medias", "chaq", "saco"])
        self.assertIsNone(normalize_combo(None))

    def test_without_installments_the_maximum_is_dropped(self):
        combo = normalize_combo(full_combo(allowInstallments=False, maxInstallments=5, paymentDueDate=""))
        self.assertEqual((combo["allow_installments"], combo["max_installments"], combo["payment_due_date"]),
                         (False, None, None))

    def test_invalid_shapes(self):
        bad = [
            {"items": []},
            full_combo(items=[{"key": "Uniforme!", "name": "U", "productIds": ["unif"]}]),
            full_combo(items=[{"key": "a", "name": "A", "productIds": ["x"]},
                              {"key": "a", "name": "B", "productIds": ["y"]}]),
            full_combo(items=[{"key": "a", "name": "  ", "productIds": ["x"]}]),
            full_combo(items=[{"key": "a", "name": "A", "productIds": ["x", "x"]}]),
            full_combo(items=[{"key": "a", "name": "A", "productIds": ["1", "2", "3", "4", "5", "6"]}]),
            full_combo(maxInstallments=1),
            full_combo(maxInstallments=None),
            full_combo(paymentDueDate="31/01/2027"),
        ]
        for raw in bad:
            with self.subTest(raw=raw), self.assertRaises(ComboError):
                normalize_combo(raw)

    def test_components_must_exist_and_not_be_combos(self):
        products = catalog()
        combo = normalize_combo(full_combo())
        check_combo_products(combo, products.get)  # ok
        with self.assertRaises(ComboError):
            check_combo_products(combo, {k: v for k, v in products.items() if k != "saco"}.get)
        products["chaq"]["combo"] = {"items": []}
        with self.assertRaises(ComboError):
            check_combo_products(combo, products.get)
        with self.assertRaises(ComboError):
            check_combo_products(normalize_combo(full_combo()), catalog().get, self_id="saco")

    def test_wire_adds_the_components_the_shop_needs(self):
        products = catalog()
        stored = normalize_combo(full_combo())
        stored["max_installments"] = Decimal("3")
        del products["saco"]  # a deleted component is left out
        wire = wire_combo(stored, products.get, lambda key: f"https://img/{key}")
        self.assertEqual(wire["max_installments"], 3)
        uniforme = wire["items"][1]["products"][0]
        self.assertEqual(uniforme, {"id": "unif", "name": "Uniforme", "sizes": SIZES,
                                    "colors": ["Manga corta", "Manga larga"], "personalization": True,
                                    "cover_url": "https://img/k/unif.png"})
        self.assertEqual([p["id"] for p in wire["items"][3]["products"]], ["chaq"])
        self.assertIsNone(wire_combo(None, products.get, str))


class TestSelections(unittest.TestCase):
    combo = normalize_combo(full_combo())

    def check(self, selections):
        return validate_selections(self.combo, selections, catalog().get, "FULL")

    def test_valid_selections_are_returned_in_combo_order(self):
        out = self.check(full_selections())
        self.assertEqual([i["item_name"] for i in out],
                         ["Inscripción", "Uniforme", "Medias y gemeleras", "Chaqueta o saco"])
        self.assertEqual((out[0]["product_id"], out[0]["values"]), (None, []))
        self.assertEqual({v["field_key"]: v["value"] for v in out[1]["values"]},
                         {"size": "M", "sleeve": "Manga larga", "name": "Dani", "number": 10})
        self.assertEqual(out[3]["product_name"], "Saco")
        self.assertEqual(out[3]["values"], [{"field_key": "product", "label": "Prenda", "value": "Saco"},
                                            {"field_key": "size", "label": "Talla", "value": "L"}])

    def test_invalid_selections(self):
        uni = full_selections()["uniforme"]
        cases = {
            "missing size": full_selections(medias={}),
            "size of another product": full_selections(chaqueta_saco={"productId": "saco", "size": "XL"}),
            "choice not picked": full_selections(chaqueta_saco={"size": "M"}),
            "product not offered": full_selections(chaqueta_saco={"productId": "medias", "size": "Única"}),
            "missing name": full_selections(uniforme={**uni, "name": " "}),
            "name too long": full_selections(uniforme={**uni, "name": "X" * 16}),
            "missing number": full_selections(uniforme={"size": "M", "color": "Manga larga", "name": "Dani"}),
            "missing sleeve": full_selections(uniforme={**uni, "color": None}),
            "sleeve not offered": full_selections(uniforme={**uni, "color": "Sin mangas"}),
            "sleeve on a product without sleeves": full_selections(medias={"size": "Única", "color": "Manga corta"}),
            "number out of range": full_selections(uniforme={**uni, "number": 100}),
            "number not integer": full_selections(uniforme={**uni, "number": "7.5"}),
            "name on a product without personalization": full_selections(medias={"size": "Única", "name": "X"}),
            "choice on an item of the combo only": {**full_selections(), "inscripcion": {"size": "M"}},
            "unknown item": {**full_selections(), "pantalon": {"size": "M"}},
            "unknown data": full_selections(medias={"size": "Única", "color": "rojo"}),
        }
        for name, selections in cases.items():
            with self.subTest(name), self.assertRaises(ComboError):
                self.check(selections)

    def test_a_deleted_component_cannot_be_bought(self):
        products = catalog()
        del products["medias"]
        with self.assertRaises(ComboError):
            validate_selections(self.combo, full_selections(), products.get, "FULL")


class TestInstallmentSettings(unittest.TestCase):
    def test_only_when_every_line_is_a_combo_with_installments(self):
        a = {"allow_installments": True, "max_installments": 3, "payment_due_date": "2027-02-15"}
        b = {"allow_installments": True, "max_installments": 2, "payment_due_date": "2027-01-31"}
        self.assertEqual(installment_settings([a, b]), (True, 2, "2027-01-31"))
        self.assertEqual(installment_settings([a, None]), (False, None, "2027-02-15"))
        self.assertEqual(installment_settings([a, {"allow_installments": False}]), (False, None, "2027-02-15"))
        self.assertEqual(installment_settings([None]), (False, None, None))


# ── ProductService ────────────────────────────────────────────────────────────

class CatalogRepo(FakeRepo):
    def __init__(self):
        super().__init__([{**p, "account_id": "acc", "category": "Pretemporada",
                           "created_at": "2026-11-25T00:00:00+00:00"} for p in catalog().values()])
        self.created = []

    def create(self, payload, account_id):
        self.created.append(payload)
        item = {"id": "full", "account_id": account_id, "created_at": "2026-11-25T00:00:00+00:00",
                **{k: v for k, v in payload.items() if k != "description"}, "genders": payload.get("gender", []),
                "images": payload.get("images") or []}
        if not item.get("combo"):
            item.pop("combo", None)  # the real repo only stores the attribute for combos
        self.items["full"] = item
        return item

    def delete(self, product_id, account_id):
        return self.items.pop(product_id, None) is not None


class TestProductService(unittest.TestCase):
    def setUp(self):
        self.repo = CatalogRepo()
        self.svc = ProductService(self.repo, ProductS3())

    def create(self, **kw):
        body = {"name": "FULL", "category": "Pretemporada 2027", "price": 402000, "quantity": 200,
                "combo": full_combo(), **kw}
        return self.svc.create_product(ProductCreate.model_validate(body), "acc")

    def test_create_stores_product_ids_and_returns_components(self):
        out = self.create()
        self.assertEqual(self.repo.created[0]["combo"]["items"][3]["product_ids"], ["chaq", "saco"])
        wire = out.model_dump(by_alias=True)["combo"]
        self.assertEqual(wire["maxInstallments"], 3)
        self.assertEqual(wire["items"][3]["productIds"], ["chaq", "saco"])
        saco = wire["items"][3]["products"][1]
        self.assertEqual((saco["name"], saco["sizes"]), ("Saco", ["M", "L"]))
        self.assertTrue(wire["items"][1]["products"][0]["personalization"])

    def test_components_sent_back_by_the_web_are_ignored(self):
        combo = full_combo()
        combo["items"][0]["products"] = [{"id": "insc", "name": "hack"}]
        self.create(combo=combo)
        self.assertNotIn("products", self.repo.created[0]["combo"]["items"][0])

    def test_unknown_component_is_rejected(self):
        combo = full_combo(items=[{"key": "x", "name": "X", "productIds": ["nope"]}])
        with self.assertRaises(ValueError):
            self.create(combo=combo)

    def test_draft_components_show_in_the_public_list_inside_the_combo(self):
        self.create()
        listed = {p.id: p for p in self.svc.list_products("acc", include_drafts=False)}
        self.assertNotIn("unif", listed)  # a draft product is not sold alone
        self.assertEqual(listed["full"].combo.items[1].products[0].name, "Uniforme")
        self.assertEqual(listed["full"].combo.items[0].products, [])  # the registration: combo only

    def test_a_combo_without_photos_shows_those_of_its_products(self):
        out = self.create()
        self.assertEqual(len(out.images), 4)  # one per product, in combo order (the registration has none)
        self.assertTrue(out.images[0].endswith("k/unif.png"))
        self.assertEqual(out.cover_url, out.images[0])
        own = self.create(images=["k/full.png"])
        self.assertEqual(len(own.images), 1)  # its own photos win
        self.assertTrue(own.images[0].endswith("k/full.png"))

    def test_personalization_flag_roundtrip(self):
        self.assertTrue(self.svc.get_product("unif", "acc").personalization)
        self.assertFalse(self.svc.get_product("chaq", "acc").personalization)

    def test_combo_cannot_also_have_product_sizes_or_include_itself(self):
        with self.assertRaises(ValueError):
            self.create(sizes=["M"])
        self.create()
        with self.assertRaises(ValueError):
            self.svc.update_product("full", "acc", ProductUpdate.model_validate(
                {"combo": full_combo(items=[{"key": "x", "name": "X", "productIds": ["full"]}])}))

    def test_update_validates_and_can_remove_the_combo(self):
        self.create()
        out = self.svc.update_product("full", "acc", ProductUpdate.model_validate(
            {"combo": full_combo(allowInstallments=False)}))
        self.assertFalse(out.combo.allow_installments)
        self.svc.update_product("full", "acc", ProductUpdate.model_validate({"combo": None}))
        self.assertEqual(self.repo.updates[-1], {"combo": None})

    def test_a_product_inside_a_combo_cannot_be_deleted(self):
        self.create()
        with self.assertRaises(ValueError) as cm:
            self.svc.delete_product("saco", "acc")
        self.assertIn("FULL", str(cm.exception))
        self.assertIn("saco", self.repo.items)  # nothing was deleted

    def test_a_product_outside_any_combo_and_the_combo_itself_can_be_deleted(self):
        self.create()
        self.assertTrue(self.svc.delete_product("full", "acc"))  # the combo goes first
        self.assertTrue(self.svc.delete_product("saco", "acc"))  # now nothing points at it
        self.assertFalse(self.svc.delete_product("saco", "acc"))

    def test_repo_maps_combo_and_personalization_for_updates(self):
        built = ProductRepo.build_update({}, {"combo": {"items": []}, "personalization": True})
        self.assertIn("#_combo = :combo", built["UpdateExpression"])
        self.assertIn("#_personalization = :personalization", built["UpdateExpression"])
        removed = ProductRepo.build_update({}, {"combo": None})
        self.assertIn("REMOVE #_combo", removed["UpdateExpression"])


# ── OrderService ──────────────────────────────────────────────────────────────

class CatalogProducts:
    def __init__(self, items):
        self.items = items

    def get_by_id(self, pid, account_id):
        return self.items.get(pid)


def combo_product(**kw):
    kw.setdefault("combo", normalize_combo(full_combo()))
    kw.setdefault("images", [])  # no photos of its own: it inherits those of its products
    return product(id="full", name="FULL", price=Decimal("402000"), price_sale=None, available=50, colors=[],
                   sizes=[], **kw)


def make(extra=None):
    products = {**catalog(), "full": combo_product(), **(extra or {})}
    repo, pr = FakeOrderRepo(), FakePR()
    svc = OrderService(repo, pr, FakeNotifier(), CatalogProducts(products), FakeMembership(), FakeS3())
    return svc, repo, pr


def body(items):
    return OrderCreate.model_validate({**BODY, "shipping": 0, "items": items})


def combo_line(**kw):
    return {"productId": "full", "quantity": 1, "comboSelections": full_selections(), "jerseyNumber": 10, **kw}


class TestOrderWithCombos(unittest.TestCase):
    def test_order_stores_the_choices_and_the_charge_allows_installments(self):
        svc, repo, pr = make()
        order = svc.create_order(body([combo_line()]), "acc", "sub-1")
        item = order.items[0]
        self.assertEqual(order.total_amount, 402000)
        self.assertEqual((item.combo[3].product_id, item.combo[3].product_name), ("saco", "Saco"))
        self.assertEqual({v.field_key: v.value for v in item.combo[1].values}["number"], 10)
        self.assertEqual(repo.created[0][1], {"full": 1})  # stock of the combo only
        charge = pr.created[0]
        self.assertTrue(charge.allowInstallments)
        self.assertEqual(charge.maxInstallments, 3)
        self.assertEqual(charge.dueDate, "2027-01-31T23:59:59")
        self.assertEqual(item.cover_url, "https://img/k/unif.png")  # inherited from its first product
        wire = order.model_dump(by_alias=True)["items"][0]["combo"][3]
        self.assertEqual((wire["itemName"], wire["productName"]), ("Chaqueta o saco", "Saco"))

    def test_two_combos_are_two_lines_with_their_own_choices(self):
        svc, repo, _ = make()
        second = full_selections(uniforme={"size": "S", "color": "Manga corta", "name": "Ana", "number": 7},
                                 chaqueta_saco={"productId": "chaq", "size": "XL"})
        order = svc.create_order(body([combo_line(), combo_line(comboSelections=second, jerseyNumber=7)]),
                                 "acc", "sub-1")
        self.assertEqual(order.total_quantity, 2)
        self.assertEqual([i.jersey_number for i in order.items], [10, 7])
        self.assertEqual(repo.jersey[0], {"workspace_id": "w1", "user_id": "sub-1", "numbers": [7, 10]})
        self.assertEqual(repo.created[0][1], {"full": 2})
        self.assertEqual(order.items[1].combo[3].product_name, "Chaqueta")

    def test_quantity_above_one_is_rejected(self):
        svc, repo, _ = make()
        with self.assertRaises(ShopError) as cm:
            svc.create_order(body([combo_line(quantity=2)]), "acc", "sub-1")
        self.assertEqual(cm.exception.kind, "invalid")
        self.assertEqual(repo.created, [])

    def test_missing_or_wrong_choices_are_rejected_before_writing(self):
        svc, repo, pr = make()
        wrong = full_selections(chaqueta_saco={"productId": "saco", "size": "XL"})
        for line in (combo_line(comboSelections=None), combo_line(comboSelections=wrong)):
            with self.subTest(line=line), self.assertRaises(ShopError) as cm:
                svc.create_order(body([line]), "acc", "sub-1")
            self.assertEqual(cm.exception.kind, "invalid")
        self.assertEqual((repo.created, pr.created), ([], []))

    def test_choices_on_a_normal_product_are_rejected(self):
        svc, _, _ = make()
        line = {"productId": "chaq", "quantity": 1, "size": "M", "comboSelections": {"x": {}}}
        with self.assertRaises(ShopError):
            svc.create_order(body([line]), "acc", "sub-1")

    def test_mixing_a_combo_with_a_normal_product_keeps_the_single_payment(self):
        svc, _, pr = make()
        svc.create_order(body([combo_line(), {"productId": "chaq", "quantity": 1, "size": "M"}]), "acc", "sub-1")
        self.assertFalse(pr.created[0].allowInstallments)
        self.assertIsNone(pr.created[0].maxInstallments)

    def test_a_past_due_date_falls_back_to_the_shop_default(self):
        old = combo_product(combo=normalize_combo(full_combo(paymentDueDate="2020-01-01")))
        svc, _, pr = make({"full": old})
        svc.create_order(body([combo_line()]), "acc", "sub-1")
        self.assertNotEqual(pr.created[0].dueDate, "2020-01-01T23:59:59")

    def test_normal_orders_are_unchanged(self):
        svc, repo, pr = make()
        order = svc.create_order(body([{"productId": "chaq", "quantity": 2, "size": "M"}]), "acc", "sub-1")
        self.assertIsNone(order.items[0].combo)
        self.assertIsNone(order.items[0].jersey_number)
        self.assertFalse(pr.created[0].allowInstallments)
        self.assertEqual(repo.jersey, [None])  # no claim for an order without combos


class TestJerseyNumberOnOrderLines(unittest.TestCase):
    """Validation of the line's number before anything is written (the claims themselves: test_jersey_claims)."""

    def test_a_combo_without_a_number_is_refused(self):
        svc, repo, pr = make()
        line = combo_line()
        del line["jerseyNumber"]
        with self.assertRaises(ShopError) as cm:
            svc.create_order(body([line]), "acc", "sub-1")
        self.assertEqual(cm.exception.kind, "invalid")
        self.assertIn("número de camiseta", cm.exception.message)
        self.assertEqual((repo.created, pr.created), ([], []))

    def test_a_number_on_a_simple_product_is_refused(self):
        svc, repo, _ = make()
        with self.assertRaises(ShopError) as cm:
            svc.create_order(body([{"productId": "chaq", "quantity": 1, "size": "M", "jerseyNumber": 7}]),
                             "acc", "sub-1")
        self.assertEqual(cm.exception.kind, "invalid")
        self.assertEqual(repo.created, [])

    def test_bounds_and_types(self):
        for ok in (0, 99):
            with self.subTest(ok=ok):
                svc, *_ = make()
                selections = full_selections(uniforme={"size": "M", "color": "Manga larga", "name": "Dani"})
                order = svc.create_order(body([combo_line(jerseyNumber=ok, comboSelections=selections)]),
                                         "acc", "sub-1")
                self.assertEqual(order.items[0].jersey_number, ok)
        for bad in (-1, 100, 3.5, 7.0, "7", True, False, [7], {"n": 7}):
            with self.subTest(bad=bad):
                svc, repo, _ = make()
                with self.assertRaises(ShopError) as cm:
                    svc.create_order(body([combo_line(jerseyNumber=bad)]), "acc", "sub-1")
                self.assertEqual(cm.exception.kind, "invalid")
                self.assertEqual(repo.created, [])

    def test_the_uniform_takes_the_jersey_number_and_refuses_another(self):
        svc, _, _ = make()
        selections = full_selections(uniforme={"size": "M", "color": "Manga larga", "name": "Dani"})
        order = svc.create_order(body([combo_line(jerseyNumber=23, comboSelections=selections)]), "acc", "sub-1")
        self.assertEqual({v.field_key: v.value for v in order.items[0].combo[1].values}["number"], 23)
        with self.assertRaises(ShopError) as cm:
            svc.create_order(body([combo_line(jerseyNumber=23)]), "acc", "sub-1")  # the uniform says 10
        self.assertIn("número de camiseta", cm.exception.message)

    def test_a_buyer_who_is_not_an_active_member_of_the_workspace_is_refused(self):
        svc, repo, _ = make()
        with self.assertRaises(ShopError) as cm:
            svc.create_order(OrderCreate.model_validate({**BODY, "workspaceId": "w2", "items": [combo_line()]}),
                             "acc", "sub-1")
        self.assertEqual(cm.exception.kind, "forbidden")
        self.assertEqual(repo.created, [])

    def test_a_number_held_by_someone_else_is_refused_before_spending_an_order_code(self):
        svc, repo, _ = make()
        repo.jersey_held = {10: {"owner_user_ids": ["other"], "state": "taken", "order_ids": {"o9"}}}
        repo.new_order_number = lambda account_id: self.fail("no order code for a refused number")
        with self.assertRaises(ShopError) as cm:
            svc.create_order(body([combo_line()]), "acc", "sub-1")
        self.assertEqual(cm.exception.kind, "jersey_conflict")
        self.assertIn("10", cm.exception.message)
        self.assertEqual(repo.created, [])


if __name__ == "__main__":
    unittest.main()
