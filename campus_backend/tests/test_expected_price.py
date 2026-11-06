"""v2.3 B：expected_price 原始 token 保真解析边界矩阵（raw body 构造）。

核心口径（契约 OrderCreateInput / 总纲 §3.10）：
- 只在本路由从原始 JSON token 保真解析为标准库 Decimal（不经 float）；
  ``1.000``/``1.2300``/``1.23e0`` 合法；``1.0000000000000001`` 与
  ``0.0100000000000000001`` 非数学 0.01 倍数拒绝；不按小数位词法拒尾零；
- string/bool/null/对象/数组/非有限数（NaN/Infinity）、极端指数与过长
  token 安全失败（422/9001 固定文案），不 500、零写入；
- 语法错误/非对象沿原 body 错优先；可识别无效价格在资源校验后 422；
- 锁内比价不等仅创建入口 409/9003 变价文案（与系统忙文案互斥，不混淆）。
"""

import pytest
from sqlalchemy.exc import OperationalError

from src.model import Order, Product, db
from src.services.order_service import _is_multiple_of_cent
from tests.test_order_projection import ORDERS_URL
from tests.test_products import _verified


@pytest.fixture()
def order_pair(user_factory, school_fixtures):
    """买家/卖家一对（本文件局部 fixture，避免跨文件 fixture 名冲突）。"""
    seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
    buyer = _verified(user_factory, school_fixtures.multi, school_fixtures.west)
    return seller, buyer

FIXED_FIELD = "请提供有效的确认价格"
PRICE_CHANGED = "商品价格已变化，请刷新后重新确认"
BUSY = "系统繁忙，请稍后重试"


def _post_raw(client, headers, raw: bytes):
    return client.post(
        ORDERS_URL, headers=headers, data=raw, content_type="application/json"
    )


class TestPrecisionTokens:
    """raw body 超精度 token：二进制 float 舍入不可见（Decimal 保真）。"""

    def test_sub_cent_precision_rejected(
        self, client, db_create_all, category_fixtures, product_factory,
        make_auth_header, order_pair,
    ):
        seller, buyer = order_pair
        product = product_factory(seller, category_fixtures.items[0].id, price="199.00")
        for token in (
            b"1.0000000000000001",
            b"0.0100000000000000001",
            b"199.00000000000000001",
        ):
            res = _post_raw(
                client, make_auth_header(buyer["id"]),
                b'{"product_id": %d, "expected_price": %s}' % (product.id, token),
            )
            body = res.get_json()
            assert (res.status_code, body["code"]) == (422, 9001), token
            assert body["data"]["fields"] == {"expected_price": FIXED_FIELD}, token
        db.session.expire_all()
        assert db.session.query(Order).count() == 0  # 零写入
        assert db.session.get(Product, product.id).status == "on_sale"

    def test_exact_comparison_uses_decimal_not_float(
        self, client, db_create_all, category_fixtures, product_factory,
        make_auth_header, order_pair,
    ):
        """float 舍入面：0.145 这类 token 若经 float 会漂移——必须精确拒绝。"""
        seller, buyer = order_pair
        product = product_factory(seller, category_fixtures.items[0].id, price="100.00")
        res = _post_raw(
            client, make_auth_header(buyer["id"]),
            b'{"product_id": %d, "expected_price": 100.000000000000001}' % product.id,
        )
        assert res.get_json()["code"] == 9001  # 数学非倍数（float 化会误判 100.0）


class TestLexicalForms:
    """词法尾零/指数/整数 token：Decimal 保真后与价相等 → 合法。"""

    @pytest.mark.parametrize(
        ("price", "token"),
        [
            ("199.00", b"199.000"),
            ("199.00", b"1.99e2"),
            ("199.00", b"199"),
            ("12.30", b"12.3000"),
            ("12.30", b"1.23e1"),
            ("0.01", b"0.010"),
            ("99999.99", b"99999.99"),
        ],
    )
    def test_lexically_distinct_equal_values_accepted(
        self, client, db_create_all, category_fixtures, product_factory,
        make_auth_header, order_pair, price, token,
    ):
        seller, buyer = order_pair
        product = product_factory(seller, category_fixtures.items[0].id, price=price)
        res = _post_raw(
            client, make_auth_header(buyer["id"]),
            b'{"product_id": %d, "expected_price": %s}' % (product.id, token),
        )
        assert res.status_code == 200, (price, token)


class TestTypeAndRangeRejections:
    def test_type_errors_and_range(
        self, client, db_create_all, category_fixtures, product_factory,
        make_auth_header, order_pair,
    ):
        seller, buyer = order_pair
        product = product_factory(seller, category_fixtures.items[0].id, price="100.00")
        raw_cases = (
            b'"100.00"',        # string
            b"true",            # bool
            b"false",           # bool
            b"null",            # null（required 非 null）
            b"[]",              # 数组容器
            b'{"a": 1}',        # 对象容器
            b"NaN",             # 非有限
            b"Infinity",        # 非有限
            b"-Infinity",       # 非有限
            b"0",               # 越界下界
            b"0.00",            # 越界下界
            b"100000",          # 越界上界
            b"100000.00",       # 越界上界
            b"1e999999",        # 极端指数（数值越界）
            b"1e-999999",       # 极端指数（数值越界）
            b"0.005",           # 非 0.01 倍数
            b"100.0005",        # 非 0.01 倍数
        )
        for token in raw_cases:
            res = _post_raw(
                client, make_auth_header(buyer["id"]),
                b'{"product_id": %d, "expected_price": %s}' % (product.id, token),
            )
            body = res.get_json()
            assert (res.status_code, body["code"]) == (422, 9001), token
            assert body["data"]["fields"] == {"expected_price": FIXED_FIELD}, token
        db.session.expire_all()
        assert db.session.query(Order).count() == 0
        assert db.session.get(Product, product.id).status == "on_sale"

    def test_very_long_token_fails_safely(
        self, client, db_create_all, category_fixtures, product_factory,
        make_auth_header, order_pair,
    ):
        """过长 token（万位数字字面量）：安全失败不 500 不写入。"""
        seller, buyer = order_pair
        product = product_factory(seller, category_fixtures.items[0].id, price="100.00")
        huge = b"9" * 5000 + b".00"
        res = _post_raw(
            client, make_auth_header(buyer["id"]),
            b'{"product_id": %d, "expected_price": %s}' % (product.id, huge),
        )
        assert res.status_code == 422
        assert res.get_json()["data"]["fields"] == {"expected_price": FIXED_FIELD}

    def test_syntax_error_precedes_price_semantics(
        self, client, db_create_all, category_fixtures, product_factory,
        make_auth_header, order_pair,
    ):
        """语法坏/非对象沿原 body 错优先（fields.body 而非 expected_price）。"""
        seller, buyer = order_pair
        product = product_factory(seller, category_fixtures.items[0].id)
        res = _post_raw(
            client, make_auth_header(buyer["id"]),
            b'{"product_id": %d, "expected_price": 1..2}' % product.id,
        )
        assert res.get_json()["data"]["fields"] == {"body": "请求体必须为 JSON 对象"}


class TestValidationOrdering:
    def test_resource_checks_precede_price_field_error(
        self, client, db_create_all, category_fixtures, product_factory,
        make_auth_header, order_pair,
    ):
        """可识别无效价格先记待判：商品不存在（404）先于缺价字段错。"""
        seller, buyer = order_pair
        res = _post_raw(
            client, make_auth_header(buyer["id"]),
            b'{"product_id": 424242}',  # 无商品 + 缺价
        )
        assert (res.status_code, res.get_json()["code"]) == (404, 9002)
        # 自购 + 缺价 → 自购 9003 先于缺价
        product = product_factory(seller, category_fixtures.items[0].id)
        res = _post_raw(
            client, make_auth_header(seller["id"]),
            b'{"product_id": %d}' % product.id,
        )
        assert (res.status_code, res.get_json()["code"]) == (409, 9003)
        assert res.get_json()["message"] == "不能购买自己发布的商品"
        # 非在售 + 缺价 → 3001 先于缺价
        off = product_factory(
            seller, category_fixtures.items[1].id, status="off_sale"
        )
        res = _post_raw(
            client, make_auth_header(buyer["id"]),
            b'{"product_id": %d}' % off.id,
        )
        assert (res.status_code, res.get_json()["code"]) == (409, 3001)


class TestPriceChangedVsBusy:
    def test_price_changed_message_distinct_from_busy(
        self, client, db_create_all, category_fixtures, product_factory,
        make_auth_header, order_pair, monkeypatch,
    ):
        """变价与系统忙两条 9003 分岔互斥：不等价→变价；1213→系统忙。"""
        seller, buyer = order_pair
        product = product_factory(seller, category_fixtures.items[0].id, price="100.00")
        res = _post_raw(
            client, make_auth_header(buyer["id"]),
            b'{"product_id": %d, "expected_price": 99.99}' % product.id,
        )
        assert res.get_json()["message"] == PRICE_CHANGED
        assert res.get_json()["message"] != BUSY

        def _boom(*_args, **_kwargs):
            raise OperationalError("stmt", {}, Exception(1213, "deadlock"))

        monkeypatch.setattr(db.session, "execute", _boom)
        res = _post_raw(
            client, make_auth_header(buyer["id"]),
            b'{"product_id": %d, "expected_price": 99.99}' % product.id,
        )
        assert res.get_json()["message"] == BUSY
        assert res.get_json()["message"] != PRICE_CHANGED


class TestMultipleOfCentUnit:
    """``_is_multiple_of_cent`` 纯整数判断（as_tuple，不受上下文精度影响）。"""

    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            ("0.01", True),
            ("0.05", True),
            ("1", True),
            ("1.0", True),
            ("1.00", True),
            ("1.000", True),
            ("1.23", True),
            ("1.2300", True),
            ("1.23e0", True),
            ("99999.99", True),
            ("1e2", True),
            ("0.005", False),
            ("1.0000000000000001", False),
            ("0.0100000000000000001", False),
            ("100.0005", False),
            ("1e-3", False),
        ],
    )
    def test_matrix(self, value, expected):
        from decimal import Decimal

        assert _is_multiple_of_cent(Decimal(value)) is expected, value
