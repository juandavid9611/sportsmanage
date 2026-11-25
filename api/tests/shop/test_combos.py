"""Pretemporada combos: configuration of the combo on the product, what the buyer fills in when ordering and the
charge (installments, due date). Pure rules + OrderService/ProductService with in-memory fakes."""
import os
import unittest
from decimal import Decimal

os.environ.setdefault("AWS_DEFAULT_REGION", "us-west-2")

from api.schemas.orders import OrderCreate
from api.schemas.products import ProductCreate, ProductUpdate
from repositories.product_repo_ddb import ProductRepo
from services.combo_rules import (ComboError, installment_settings, normalize_combo, validate_selections,
                                  wire_combo)
from services.order_rules import ShopError
from services.order_service import OrderService
from services.product_service import ProductService
from tests.shop.test_order_service import (BODY, FakeMembership, FakeNotifier, FakeOrderRepo, FakePR, FakeProducts,
                                           FakeS3, product)
from tests.shop.test_product_service import FakeRepo
from tests.shop.test_product_service import FakeS3 as ProductS3

SIZES = ["S", "M", "L", "XL"]


def full_combo(**overrides):
    """The FULL combo of the image: Inscripción + Uniforme* + Medias y gemeleras + Chaqueta o saco."""
    combo = {
        "items": [
            {"key": "inscripcion", "name": "Inscripción", "fields": []},
            {"key": "uniforme", "name": "Uniforme", "fields": [
                {"key": "talla_camiseta", "label": "Talla camiseta", "type": "size", "options": SIZES},
                {"key": "talla_pantaloneta", "label": "Talla pantaloneta", "type": "size", "options": SIZES},
                {"key": "nombre", "label": "Nombre en la camiseta", "type": "text", "maxLength": 12},
                {"key": "numero", "label": "Número", "type": "number", "min": 1, "max": 99},
            ]},
            {"key": "medias", "name": "Medias y gemeleras", "fields": [
                {"key": "talla", "label": "Talla", "type": "size", "options": ["Única"]},
            ]},
            {"key": "chaqueta_saco", "name": "Chaqueta o saco", "fields": [
                {"key": "prenda", "label": "Prenda", "type": "choice", "options": ["Chaqueta", "Saco"]},
                {"key": "talla", "label": "Talla", "type": "size", "options": SIZES},
            ]},
        ],
        "allowInstallments": True,
        "maxInstallments": 3,
        "paymentDueDate": "2027-01-31",
    }
    combo.update(overrides)
    return combo


def full_selections(**overrides):
    selections = {
        "uniforme": {"talla_camiseta": "M", "talla_pantaloneta": "L", "nombre": " Dani ", "numero": "10"},
        "medias": {"talla": "Única"},
        "chaqueta_saco": {"prenda": "Saco", "talla": "XL"},
    }
    selections.update(overrides)
    return selections


class TestNormalizeCombo(unittest.TestCase):
    def test_full_combo_is_stored_snake_case_with_installments(self):
        combo = normalize_combo(full_combo())
        self.assertEqual([i["key"] for i in combo["items"]], ["inscripcion", "uniforme", "medias", "chaqueta_saco"])
        nombre = combo["items"][1]["fields"][2]
        self.assertEqual(nombre, {"key": "nombre", "label": "Nombre en la camiseta", "type": "text", "max_length": 12})
        self.assertEqual(combo["items"][1]["fields"][3]["min"], 1)
        self.assertEqual((combo["allow_installments"], combo["max_installments"], combo["payment_due_date"]),
                         (True, 3, "2027-01-31"))
        self.assertIsNone(normalize_combo(None))

    def test_without_installments_the_maximum_is_dropped(self):
        combo = normalize_combo(full_combo(allowInstallments=False, maxInstallments=5, paymentDueDate=""))
        self.assertEqual((combo["allow_installments"], combo["max_installments"], combo["payment_due_date"]),
                         (False, None, None))

    def test_invalid_configurations(self):
        bad = [
            {"items": []},
            full_combo(items=[{"key": "Uniforme!", "name": "U", "fields": []}]),
            full_combo(items=[{"key": "a", "name": "A"}, {"key": "a", "name": "B"}]),
            full_combo(items=[{"key": "a", "name": "  "}]),
            full_combo(items=[{"key": "a", "name": "A", "fields": [{"key": "t", "label": "T", "type": "color"}]}]),
            full_combo(items=[{"key": "a", "name": "A", "fields": [{"key": "t", "label": "T", "type": "size"}]}]),
            full_combo(items=[{"key": "a", "name": "A", "fields": [
                {"key": "t", "label": "T", "type": "size", "options": ["M", "M"]}]}]),
            full_combo(items=[{"key": "a", "name": "A", "fields": [
                {"key": "n", "label": "N", "type": "number", "min": 50, "max": 10}]}]),
            full_combo(items=[{"key": "a", "name": "A", "fields": [
                {"key": "x", "label": "X", "type": "text", "maxLength": 99}]}]),
            full_combo(maxInstallments=1),
            full_combo(maxInstallments=None),
            full_combo(paymentDueDate="31/01/2027"),
        ]
        for raw in bad:
            with self.subTest(raw=raw), self.assertRaises(ComboError):
                normalize_combo(raw)

    def test_wire_turns_decimals_into_ints(self):
        stored = normalize_combo(full_combo())
        stored["max_installments"] = Decimal("3")
        stored["items"][1]["fields"][3]["max"] = Decimal("99")
        wire = wire_combo(stored)
        self.assertEqual(wire["max_installments"], 3)
        self.assertIs(type(wire["items"][1]["fields"][3]["max"]), int)
        self.assertIsNone(wire_combo(None))


class TestSelections(unittest.TestCase):
    combo = normalize_combo(full_combo())

    def test_valid_selections_are_returned_in_combo_order(self):
        out = validate_selections(self.combo, full_selections(), "FULL")
        self.assertEqual([i["item_name"] for i in out],
                         ["Inscripción", "Uniforme", "Medias y gemeleras", "Chaqueta o saco"])
        self.assertEqual(out[0]["values"], [])  # included, nothing to choose
        uniforme = {v["field_key"]: v["value"] for v in out[1]["values"]}
        self.assertEqual(uniforme, {"talla_camiseta": "M", "talla_pantaloneta": "L", "nombre": "Dani", "numero": 10})
        self.assertEqual(out[3]["values"][0], {"field_key": "prenda", "label": "Prenda", "value": "Saco"})

    def test_invalid_selections(self):
        cases = {
            "missing item": {k: v for k, v in full_selections().items() if k != "medias"},
            "missing field": full_selections(uniforme={"talla_camiseta": "M", "talla_pantaloneta": "L",
                                                       "nombre": "Dani"}),
            "size not offered": full_selections(chaqueta_saco={"prenda": "Saco", "talla": "XXXL"}),
            "choice not offered": full_selections(chaqueta_saco={"prenda": "Pantalón", "talla": "M"}),
            "name too long": full_selections(uniforme={**full_selections()["uniforme"], "nombre": "X" * 13}),
            "blank name": full_selections(uniforme={**full_selections()["uniforme"], "nombre": "  "}),
            "number out of range": full_selections(uniforme={**full_selections()["uniforme"], "numero": 100}),
            "number not integer": full_selections(uniforme={**full_selections()["uniforme"], "numero": "7.5"}),
            "unknown item": {**full_selections(), "pantalon": {"talla": "M"}},
            "unknown field": full_selections(medias={"talla": "Única", "color": "rojo"}),
        }
        for name, selections in cases.items():
            with self.subTest(name), self.assertRaises(ComboError):
                validate_selections(self.combo, selections, "FULL")


class TestInstallmentSettings(unittest.TestCase):
    def test_only_when_every_line_is_a_combo_with_installments(self):
        a = {"allow_installments": True, "max_installments": 3, "payment_due_date": "2027-02-15"}
        b = {"allow_installments": True, "max_installments": 2, "payment_due_date": "2027-01-31"}
        self.assertEqual(installment_settings([a, b]), (True, 2, "2027-01-31"))
        self.assertEqual(installment_settings([a, None]), (False, None, "2027-02-15"))
        self.assertEqual(installment_settings([a, {"allow_installments": False}]), (False, None, "2027-02-15"))
        self.assertEqual(installment_settings([None]), (False, None, None))


# ── ProductService ────────────────────────────────────────────────────────────

class CreatingRepo(FakeRepo):
    def __init__(self):
        super().__init__([])
        self.created = []

    def create(self, payload, account_id):
        self.created.append(payload)
        item = {"id": "c1", "account_id": account_id, "created_at": "2026-11-25T00:00:00+00:00",
                **{k: v for k, v in payload.items() if k != "description"}, "genders": payload.get("gender", []),
                "images": payload.get("images") or []}
        if not item.get("combo"):
            item.pop("combo", None)  # the real repo only stores the attribute for combos
        self.items["c1"] = item
        return item


class TestProductService(unittest.TestCase):
    def setUp(self):
        self.repo = CreatingRepo()
        self.svc = ProductService(self.repo, ProductS3())

    def create(self, **kw):
        body = {"name": "FULL", "category": "Pretemporada 2027", "price": 402000, "quantity": 200,
                "combo": full_combo(), **kw}
        return self.svc.create_product(ProductCreate.model_validate(body), "acc")

    def test_create_stores_the_normalized_combo_and_returns_it_camel_case(self):
        out = self.create()
        self.assertEqual(self.repo.created[0]["combo"]["max_installments"], 3)
        wire = out.model_dump(by_alias=True)["combo"]
        self.assertEqual(wire["maxInstallments"], 3)
        self.assertEqual(wire["items"][1]["fields"][2]["maxLength"], 12)
        self.assertEqual(wire["paymentDueDate"], "2027-01-31")

    def test_a_normal_product_has_no_combo(self):
        out = self.svc.create_product(ProductCreate.model_validate(
            {"name": "Gorra", "category": "Hats", "price": 1000, "sizes": ["M"]}), "acc")
        self.assertIsNone(out.combo)
        self.assertIsNone(self.repo.created[0]["combo"])

    def test_combo_cannot_also_have_product_sizes_or_colors(self):
        with self.assertRaises(ValueError):
            self.create(sizes=["M"])
        with self.assertRaises(ValueError):
            self.create(combo=full_combo(maxInstallments=1))

    def test_update_validates_and_can_remove_the_combo(self):
        self.create()
        out = self.svc.update_product("c1", "acc", ProductUpdate.model_validate(
            {"combo": full_combo(allowInstallments=False)}))
        self.assertFalse(out.combo.allow_installments)
        with self.assertRaises(ValueError):  # adding product sizes to an existing combo
            self.svc.update_product("c1", "acc", ProductUpdate.model_validate({"sizes": ["M"]}))
        self.svc.update_product("c1", "acc", ProductUpdate.model_validate({"combo": None}))
        self.assertEqual(self.repo.updates[-1], {"combo": None})

    def test_repo_maps_combo_for_updates(self):
        built = ProductRepo.build_update({}, {"combo": {"items": []}})
        self.assertIn("#_combo = :combo", built["UpdateExpression"])
        removed = ProductRepo.build_update({}, {"combo": None})
        self.assertIn("REMOVE #_combo", removed["UpdateExpression"])


# ── OrderService ──────────────────────────────────────────────────────────────

def combo_product(**kw):
    kw.setdefault("combo", normalize_combo(full_combo()))
    return product(id="full", name="FULL", price=Decimal("402000"), price_sale=None, available=50, colors=[],
                   sizes=[], **kw)


def make(products):
    repo, pr = FakeOrderRepo(), FakePR()
    svc = OrderService(repo, pr, FakeNotifier(), FakeProducts(products), FakeMembership(), FakeS3())
    return svc, repo, pr


def body(items):
    return OrderCreate.model_validate({**BODY, "shipping": 0, "items": items})


def combo_line(**kw):
    return {"productId": "full", "quantity": 1, "comboSelections": full_selections(), **kw}


class TestOrderWithCombos(unittest.TestCase):
    def test_order_stores_the_selections_and_the_charge_allows_installments(self):
        svc, repo, pr = make({"full": combo_product()})
        order = svc.create_order(body([combo_line()]), "acc", "sub-1")
        item = order.items[0]
        self.assertEqual(order.total_amount, 402000)
        self.assertEqual(item.combo[1].item_name, "Uniforme")
        self.assertEqual({v.field_key: v.value for v in item.combo[1].values}["numero"], 10)
        stored = repo.created[0][0]["items"][0]["combo"]
        self.assertEqual(stored[3]["values"][1]["value"], "XL")
        charge = pr.created[0]
        self.assertTrue(charge.allowInstallments)
        self.assertEqual(charge.maxInstallments, 3)
        self.assertEqual(charge.dueDate, "2027-01-31T23:59:59")
        wire = order.model_dump(by_alias=True)["items"][0]["combo"][1]
        self.assertEqual(wire["itemName"], "Uniforme")
        self.assertEqual(wire["values"][0]["fieldKey"], "talla_camiseta")

    def test_two_combos_are_two_lines_with_their_own_sizes(self):
        svc, repo, pr = make({"full": combo_product()})
        second = full_selections(uniforme={**full_selections()["uniforme"], "nombre": "Ana", "numero": 7})
        order = svc.create_order(body([combo_line(), combo_line(comboSelections=second)]), "acc", "sub-1")
        self.assertEqual(order.total_quantity, 2)
        self.assertEqual(repo.created[0][1], {"full": 2})  # stock of the combo
        self.assertEqual(order.total_amount, 804000)

    def test_quantity_above_one_is_rejected(self):
        svc, repo, _ = make({"full": combo_product()})
        with self.assertRaises(ShopError) as cm:
            svc.create_order(body([combo_line(quantity=2)]), "acc", "sub-1")
        self.assertEqual(cm.exception.kind, "invalid")
        self.assertEqual(repo.created, [])

    def test_missing_or_wrong_selections_are_rejected_before_writing(self):
        svc, repo, pr = make({"full": combo_product()})
        for line in (combo_line(comboSelections=None),
                     combo_line(comboSelections=full_selections(chaqueta_saco={"prenda": "Saco", "talla": "XXL"}))):
            with self.subTest(line=line), self.assertRaises(ShopError) as cm:
                svc.create_order(body([line]), "acc", "sub-1")
            self.assertEqual(cm.exception.kind, "invalid")
        self.assertEqual((repo.created, pr.created), ([], []))

    def test_selections_on_a_normal_product_are_rejected(self):
        svc, _, _ = make({"p1": product()})
        line = {"productId": "p1", "quantity": 1, "color": "red", "size": "M", "comboSelections": {"x": {}}}
        with self.assertRaises(ShopError):
            svc.create_order(body([line]), "acc", "sub-1")

    def test_mixing_a_combo_with_a_normal_product_keeps_the_single_payment(self):
        svc, _, pr = make({"full": combo_product(), "p1": product()})
        normal = {"productId": "p1", "quantity": 1, "color": "red", "size": "M"}
        svc.create_order(body([combo_line(), normal]), "acc", "sub-1")
        self.assertFalse(pr.created[0].allowInstallments)
        self.assertIsNone(pr.created[0].maxInstallments)

    def test_a_past_due_date_falls_back_to_the_shop_default(self):
        old = combo_product(combo=normalize_combo(full_combo(paymentDueDate="2020-01-01")))
        svc, _, pr = make({"full": old})
        svc.create_order(body([combo_line()]), "acc", "sub-1")
        self.assertNotEqual(pr.created[0].dueDate, "2020-01-01T23:59:59")

    def test_normal_orders_are_unchanged(self):
        svc, _, pr = make({"p1": product()})
        order = svc.create_order(body([{"productId": "p1", "quantity": 2, "color": "red", "size": "M"}]),
                                 "acc", "sub-1")
        self.assertIsNone(order.items[0].combo)
        self.assertFalse(pr.created[0].allowInstallments)


if __name__ == "__main__":
    unittest.main()
