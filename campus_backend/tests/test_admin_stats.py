"""统计服务层实库测试；路由/鉴权在三端点统一接线时另行追加。

真实 SQLite ORM + SQL 观察，不桩聚合结果；MySQL 仅做方言编译验证，
不替代 int5 的真实 DATE/Decimal、EXPLAIN 与预热 2 次/正式 10 次 P95。
"""

from contextlib import contextmanager
from datetime import date, datetime, timedelta
from decimal import Decimal
from itertools import count
from types import SimpleNamespace

import pytest
from flask import g
from sqlalchemy import event, text
from sqlalchemy.dialects import mysql

from src.common import security
from src.common.errors import ApiError, ErrorCode
from src.config import Config
from src.model import (
    CST,
    AuthApplication,
    Category,
    Image,
    Order,
    Product,
    School,
    User,
    db,
)
from src.services import stats_service

_TODAY = date(2026, 11, 8)
_OLD = datetime(2025, 1, 1)
_ZERO = {
    "user_count": 0,
    "approved_count": 0,
    "pending_review_count": 0,
    "product_count": 0,
    "on_sale_count": 0,
    "sold_count": 0,
    "order_count": 0,
    "gmv_total": 0.0,
    "category_distribution": [],
}


@pytest.fixture(autouse=True)
def stats_clock(monkeypatch):
    # UTC 仍是前一天；若以 UTC 日或主机本地日替代东八区，会错一天。
    monkeypatch.setattr(
        stats_service, "cst_now", lambda: datetime(2026, 11, 8, 0, 0, tzinfo=CST)
    )


@pytest.fixture()
def rows(db_create_all):
    """集中构造真实 FK 关系；基础用户在窗口外，不混入每日新增数。"""
    db.session.execute(text("PRAGMA foreign_keys=ON"))
    assert db.session.scalar(text("PRAGMA foreign_keys")) == 1
    seq = count(1)
    password_hash = security.hash_password("Pass1234")

    def add(model):
        db.session.add(model)
        db.session.flush()
        return model

    school_a = add(School(name="甲校"))
    school_b = add(School(name="乙校", status="disabled"))
    cat_a = add(Category(name="图书"))
    cat_b = add(Category(name="停用分类", status="disabled"))
    empty = add(Category(name="空分类"))
    empty_disabled = add(Category(name="空停用分类", status="disabled"))
    deleted_only = add(Category(name="仅删分类"))

    def user(**kwargs):
        n = next(seq)
        fields = {
            "username": f"stats{n}", "student_no": f"stats{n}", "email": f"s{n}@example.test",
            "nickname": f"统计{n}", "display_name": f"统计{n}", "password_hash": password_hash,
            "school_id": school_a.id, "auth_status": "approved", "created_at": _OLD,
        }
        fields.update(kwargs)
        return add(User(**fields))

    seller_a, buyer_a = user(), user()
    seller_b, buyer_b = user(school_id=school_b.id), user(school_id=school_b.id)

    def product(**kwargs):
        fields = {
            "seller_id": seller_a.id, "school_id": school_a.id, "category_id": cat_a.id,
            "title": "统计商品", "description": "统计数据", "price": Decimal("999.99"),
            "condition": "excellent", "status": "on_sale", "created_at": _OLD,
        }
        fields.update(kwargs)
        return add(Product(**fields))

    def order(product, **kwargs):
        fields = {
            "order_no": f"STATS{next(seq):08d}", "product_id": product.id,
            "seller_id": product.seller_id, "buyer_id": buyer_a.id,
            "school_id": product.school_id, "amount": Decimal("0.10"),
            "status": "paid", "created_at": _OLD,
        }
        fields.update(kwargs)
        return add(Order(**fields))

    def application(user, status):
        image = add(Image(
            owner_id=user.id, path=f"stats/{next(seq)}.png", mime="image/png",
            size_bytes=1, sha256="0" * 64, purpose="student_card",
        ))
        return add(AuthApplication(
            user_id=user.id, school_id=user.school_id, student_no=user.student_no,
            real_name="申请人", student_card_image_id=image.id, status=status,
        ))

    db.session.commit()
    return SimpleNamespace(**locals())


@contextmanager
def _capture_sql():
    """记录真正发送给数据库的 SQL 和编译对象；不替换执行/结果。"""
    calls = []

    def before_execute(_conn, _cursor, statement, parameters, context, _many):
        calls.append((statement, parameters, context.compiled.statement))

    event.listen(db.engine, "before_cursor_execute", before_execute)
    try:
        yield calls
    finally:
        event.remove(db.engine, "before_cursor_execute", before_execute)


def _point(day, users=0, products=0, orders=0, gmv=0.0):
    return {
        "date": day.isoformat(), "new_users": users, "new_products": products,
        "new_orders": orders, "gmv": gmv,
    }


def _assert_types(result):
    for key, value in result.items():
        if key.endswith("count"):
            assert type(value) is int
    assert type(result["gmv_total"]) is float
    for item in result["category_distribution"]:
        assert set(item) == {"category_id", "category_name", "product_count"}
        assert type(item["category_id"]) is int
        assert type(item["product_count"]) is int
        assert type(item["category_name"]) is str


def test_overview_empty_database(db_create_all):
    result = stats_service.overview()
    assert result == _ZERO
    _assert_types(result)


@pytest.mark.parametrize("days", [1, 7, 30])
def test_trend_empty_database_has_exact_zero_points(db_create_all, days):
    result = stats_service.trend(days)
    assert result == {
        "days": days,
        "points": [_point(_TODAY - timedelta(days=n)) for n in reversed(range(days))],
    }
    for point in result["points"]:
        assert type(point["gmv"]) is float
        assert all(type(point[key]) is int for key in ("new_users", "new_products", "new_orders"))


def test_overview_global_counts_states_and_no_join_multiplication(rows):
    rows.user(role="admin", school_id=None, auth_status="unverified")
    pending = rows.user(auth_status="pending")
    rows.user(auth_status="rejected")
    unverified = rows.user(auth_status="unverified")
    rows.user(status="banned")  # banned+approved 仍计认证人数
    rows.application(pending, "rejected")
    rows.application(pending, "approved")
    rows.application(pending, "pending")
    rows.application(unverified, "pending")  # 申请 pending 数 != 用户 pending 数
    sale = rows.product()
    rows.product(status="sold")
    rows.product(status="trading")
    rows.product(status="off_sale", forced_off=True, moderation_status="handled")
    other = rows.product(
        seller_id=rows.seller_b.id, school_id=rows.school_b.id,
        category_id=rows.cat_b.id, moderation_status="pending_review",
    )
    rows.product(status="deleted")
    rows.product(status="deleted", category_id=rows.deleted_only.id)
    for status, amount in [
        ("pending_payment", "9999.99"), ("paid", "0.10"), ("completed", "0.20"),
        ("cancelled", "100.00"), ("closed", "200.00"), ("completed", "0.07"),
    ]:
        rows.order(sale, status=status, amount=Decimal(amount))
    rows.order(other, buyer_id=rows.buyer_b.id, amount=Decimal("123.45"))
    db.session.commit()
    # 即使调用上下文留有学生学校，管理员 service 也不应偷偷 scoped。
    g.school_id, g.scope_all = rows.school_a.id, False
    result = stats_service.overview()
    assert result == {
        "user_count": 9, "approved_count": 5, "pending_review_count": 2,
        "product_count": 5, "on_sale_count": 2, "sold_count": 1,
        "order_count": 7, "gmv_total": 123.82,
        "category_distribution": [
            {"category_id": rows.cat_a.id, "category_name": "图书", "product_count": 4},
            {"category_id": rows.cat_b.id, "category_name": "停用分类", "product_count": 1},
        ],
    }
    _assert_types(result)
    # 手写 SQL 独立对账（标识符只来自可信 ORM 元数据，值均绑定参数）。
    users = db.session.execute(text(
        f'SELECT COUNT(*), SUM(CASE WHEN auth_status = :approved THEN 1 ELSE 0 END) '
        f'FROM "{User.__tablename__}"'
    ), {"approved": "approved"}).one()
    assert tuple(users) == (result["user_count"], result["approved_count"])
    applications = db.session.scalar(text(
        f'SELECT COUNT(*) FROM "{AuthApplication.__tablename__}" WHERE status = :pending'
    ), {"pending": "pending"})
    assert applications == result["pending_review_count"]
    products = db.session.execute(text(
        'SELECT COUNT(*), SUM(CASE WHEN status = :sale THEN 1 ELSE 0 END), '
        'SUM(CASE WHEN status = :sold THEN 1 ELSE 0 END) '
        f'FROM "{Product.__tablename__}" WHERE status != :deleted'
    ), {"sale": "on_sale", "sold": "sold", "deleted": "deleted"}).one()
    assert tuple(products) == (
        result["product_count"], result["on_sale_count"], result["sold_count"],
    )
    actual = db.session.execute(text(
        f'SELECT COUNT(*), SUM(CASE WHEN status IN (:paid, :completed) '
        f'THEN amount ELSE 0 END) FROM "{Order.__tablename__}"'
    ), {"paid": "paid", "completed": "completed"}).one()
    assert actual[0] == result["order_count"]
    assert Decimal(str(actual[1])).quantize(Decimal("0.01")) == Decimal("123.82")
    categories = db.session.execute(text(
        f'SELECT category_id, COUNT(*) FROM "{Product.__tablename__}" '
        'WHERE status != :deleted GROUP BY category_id ORDER BY category_id'
    ), {"deleted": "deleted"}).all()
    assert [tuple(row) for row in categories] == [
        (item["category_id"], item["product_count"]) for item in result["category_distribution"]
    ]


def test_category_distribution_empty_or_only_deleted_and_live_rename(rows):
    # 存在分类但没有商品时也必须 []，而非从分类 LEFT JOIN 补零。
    assert stats_service.overview()["category_distribution"] == []
    product = rows.product(status="deleted", category_id=rows.cat_b.id)
    db.session.commit()
    assert stats_service.overview()["category_distribution"] == []
    product.status = "off_sale"
    rows.cat_b.name = "停用后改名"
    db.session.commit()
    assert stats_service.overview()["category_distribution"] == [
        {"category_id": rows.cat_b.id, "category_name": "停用后改名", "product_count": 1}
    ]


@pytest.mark.parametrize("days", [1, 7, 30])
def test_trend_cst_midnight_window_and_missing_days(rows, days):
    first = datetime(2026, 11, 8) - timedelta(days=days - 1)
    end = datetime(2026, 11, 9)
    # 下界前/下界整点/今日00:00/今日07:59/今日23:59/上界整点。
    # 07:59 与 23:59 可抓重复 +/-8 小时偏移；首尾是半开窗口。
    stamps = [
        first - timedelta(microseconds=1), first,
        datetime(2026, 11, 8), datetime(2026, 11, 8, 7, 59, 59),
        end - timedelta(microseconds=1), end,
    ]
    for i, stamp in enumerate(stamps):
        rows.user(created_at=stamp, school_id=rows.school_b.id if i % 2 else rows.school_a.id)
        product = rows.product(
            created_at=stamp, status="deleted" if i == 1 else "on_sale",
            school_id=rows.school_b.id, seller_id=rows.seller_b.id,
        )
        rows.order(product, created_at=stamp, buyer_id=rows.buyer_b.id, amount=Decimal("0.11"))
    db.session.commit()
    result = stats_service.trend(days)
    expected = [_point(first.date() + timedelta(days=i)) for i in range(days)]
    if days == 1:
        expected[0] = _point(_TODAY, 4, 4, 4, 0.44)
    else:
        expected[0] = _point(first.date(), 1, 1, 1, 0.11)
        expected[-1] = _point(_TODAY, 3, 3, 3, 0.33)
    assert result == {"days": days, "points": expected}
    # 独立手写 DATE 对账，数据库真实归日而不是服务返回值桩。
    actual = db.session.execute(text(
        f'SELECT DATE(created_at), COUNT(*) FROM "{Product.__tablename__}" '
        'WHERE created_at >= :start AND created_at < :end '
        'GROUP BY DATE(created_at) ORDER BY DATE(created_at)'
    ), {"start": first.isoformat(sep=" "), "end": end.isoformat(sep=" ")}).all()
    assert [(row[0], row[1]) for row in actual] == [
        (p["date"], p["new_products"]) for p in expected if p["new_products"]
    ]


def test_trend_independent_fact_counts_and_order_current_state_snapshot(rows):
    d1 = datetime(2026, 11, 7, 23, 59, 59)
    d2 = datetime(2026, 11, 8, 0, 0)
    rows.user(created_at=d1)
    rows.user(created_at=d2, school_id=rows.school_b.id)
    rows.user(created_at=d2)
    product = rows.product(created_at=d1)
    order = rows.order(product, status="pending_payment", created_at=d1, amount=Decimal("88.53"))
    for state in ("cancelled", "closed"):
        rows.order(product, status=state, created_at=d2, amount=Decimal("1000.00"))
    db.session.commit()
    assert stats_service.trend(2) == {"days": 2, "points": [
        _point(d1.date(), 1, 1, 1), _point(d2.date(), 2, 0, 2),
    ]}
    for state, amount in [
        ("paid", 88.53), ("completed", 88.53), ("cancelled", 0.0), ("closed", 0.0),
    ]:
        order.status = state
        order.paid_at = d2
        order.completed_at = d2 if state == "completed" else None
        product.status = "deleted"  # 后续软删不回溯商品创建数
        db.session.commit()
        assert stats_service.trend(2) == {"days": 2, "points": [
            _point(d1.date(), 1, 1, 1, amount), _point(d2.date(), 2, 0, 2),
        ]}
        overview = stats_service.overview()
        assert overview["gmv_total"] == amount
        assert overview["order_count"] == 3
        assert overview["product_count"] == 0


@pytest.mark.parametrize("days", [0, -1, 31, 1000, True, False, 7.0, "7", None])
def test_trend_rejects_invalid_service_input_before_sql(db_create_all, days):
    with _capture_sql() as calls, pytest.raises(ApiError) as caught:
        stats_service.trend(days)
    assert calls == []
    assert caught.value.error is ErrorCode.VALIDATION_ERROR
    assert caught.value.http_status == 422
    assert caught.value.data == {"fields": {"days": "days 必须为 1–30 的整数"}}


@pytest.mark.parametrize("value", [date(2026, 11, 8), "2026-11-08"])
def test_date_key_mysql_date_and_sqlite_string(value):
    assert stats_service._date_key(value) == "2026-11-08"


def test_public_signatures_keep_route_default_out_of_service():
    import inspect

    assert str(inspect.signature(stats_service.overview)) == "() -> dict"
    assert str(inspect.signature(stats_service.trend)) == "(days: int) -> dict"


def test_fixed_statement_budget_real_aggregates_and_mysql_compilation(rows, monkeypatch):
    """0→1→40分类/行与1→7→30日均固定4/3条；禁止原始行加载/相关子查询。"""
    original_money = stats_service.money
    amounts = []

    def observed_money(value):
        # 观察而不伪造聚合结果：累计与 SQLAlchemy Numeric 归一之后才转 float。
        assert isinstance(value, Decimal)
        assert value.as_tuple().exponent == -2
        amounts.append(value)
        return original_money(value)

    monkeypatch.setattr(stats_service, "money", observed_money)

    def measure():
        db.session.commit()
        db.session.expunge_all()  # 确保不是已有 identity map 掩盖 ORM 加载
        with _capture_sql() as overview_calls:
            result = stats_service.overview()
        assert len(overview_calls) == 4
        # 商品只在分类分组这条出现一次，三项指标在同一聚合内计算。
        product_calls = [sql.lower() for sql, _, _ in overview_calls if "products" in sql]
        assert len(product_calls) == 1
        assert "group by" in product_calls[0]
        assert product_calls[0].count("count(") == 3
        assert product_calls[0].count("join ") == 1
        assert len(db.session.identity_map) == 0
        for days in (1, 7, 30):
            with _capture_sql() as trend_calls:
                trend = stats_service.trend(days)
            assert len(trend_calls) == 3
            assert len(trend["points"]) == days
            assert len(db.session.identity_map) == 0
            for sql, _params, _statement in trend_calls:
                assert "date(" in sql.lower() and "GROUP BY" in sql
                assert "created_at >=" in sql and "created_at <" in sql
        for sql, params, statement in overview_calls + trend_calls:
            normalized = sql.lower()
            assert normalized.lstrip().startswith("select")
            assert normalized.count("select ") == 1  # 不用相关子查询重复扫描
            assert "count(" in normalized
            assert "school_id =" not in normalized
            assert "*" not in normalized
            assert all(
                table.name.startswith(Config.DB_TABLE_PREFIX)
                for table in db.metadata.tables.values()
            )
            compiled = statement.compile(dialect=mysql.dialect())
            mysql_sql = str(compiled).lower()
            assert "count(" in mysql_sql
            assert any(
                model.__tablename__ in mysql_sql
                for model in (User, AuthApplication, Product, Order)
            )
            assert "filter (" not in mysql_sql  # MySQL 不支持 SQL FILTER 子句
            if "date(" in normalized:
                assert "date(" in mysql_sql and "group by" in mysql_sql
            if "orders" in normalized:
                assert "sum(case when" in mysql_sql
                assert "paid" not in mysql_sql and "completed" not in mysql_sql
                assert params  # 状态值绑定而非拼接 SQL
        return result

    # 保存标量后释放实体，后续造数无需为访问 expired 属性多查一次。
    school_id, seller_id, buyer_id = rows.school_a.id, rows.seller_a.id, rows.buyer_a.id
    first = measure()
    assert first["product_count"] == 0
    password_hash = security.hash_password("Pass1234")
    for size in (1, 39):
        for _ in range(size):
            n = next(rows.seq)
            category = Category(name=f"增长{n}")
            db.session.add(category)
            db.session.flush()
            user = User(
                username=f"grow{n}", student_no=f"grow{n}", email=f"g{n}@example.test",
                nickname="增长", display_name="增长", password_hash=password_hash,
                school_id=school_id, created_at=datetime(2026, 11, 8),
            )
            product = Product(
                seller_id=seller_id, school_id=school_id, category_id=category.id,
                title="增长商品", description="增长", price=Decimal("0.10"),
                condition="good", created_at=datetime(2026, 11, 8),
            )
            db.session.add_all([user, product])
            db.session.flush()
            db.session.add(Order(
                order_no=f"GROW{n}", product_id=product.id, seller_id=seller_id,
                buyer_id=buyer_id, school_id=school_id, amount=Decimal("0.10"),
                status="paid", created_at=datetime(2026, 11, 8),
            ))
        result = measure()
        expected_count = 1 if size == 1 else 40
        assert result["product_count"] == result["order_count"] == expected_count
        assert len(result["category_distribution"]) == expected_count
        assert result["gmv_total"] == float(Decimal(expected_count) * Decimal("0.10"))
        assert stats_service.trend(1)["points"] == [
            _point(_TODAY, expected_count, expected_count, expected_count,
                   float(Decimal(expected_count) * Decimal("0.10")))
        ]
    assert {Decimal("0.00"), Decimal("0.10"), Decimal("4.00")} <= set(amounts)


class TestStatsEndpointHTTP:
    """三端点接线 HTTP 面（b5be2 接线块追加）：鉴权、days 校验、契约形状。"""

    @pytest.fixture()
    def http(self, client, db_create_all, user_factory, make_auth_header):
        admin = user_factory(role="admin")
        student = user_factory()
        return client, make_auth_header(admin["id"]), make_auth_header(student["id"])

    def test_overview_http_contract_shape(self, http):
        client, headers, _ = http
        res = client.get("/api/admin/stats/overview", headers=headers)
        assert (res.status_code, res.get_json()["code"]) == (200, 0)
        data = res.get_json()["data"]
        assert set(data) == set(_ZERO)
        assert data["user_count"] == 2  # 库内仅本例管理员与学生各一名
        assert data["category_distribution"] == [] and data["gmv_total"] == 0.0

    def test_trend_http_days_default_and_range_boundary(self, http):
        client, headers, _ = http
        res = client.get("/api/admin/stats/trend", headers=headers)
        assert (res.status_code, res.get_json()["code"]) == (200, 0)
        body = res.get_json()["data"]
        assert body["days"] == 7  # 缺省 7
        assert body["points"] == [
            _point(_TODAY - timedelta(days=n)) for n in reversed(range(7))
        ]
        assert client.get(
            "/api/admin/stats/trend?days=1", headers=headers
        ).get_json()["data"]["days"] == 1
        body = client.get(
            "/api/admin/stats/trend?days=30", headers=headers
        ).get_json()["data"]
        assert (body["days"], len(body["points"])) == (30, 30)

    @pytest.mark.parametrize("raw", ["0", "31", "-1", "abc", "7.5", "1e0"])
    def test_trend_http_invalid_days_is_9001_fields(self, http, raw):
        client, headers, _ = http
        res = client.get(f"/api/admin/stats/trend?days={raw}", headers=headers)
        assert (res.status_code, res.get_json()["code"]) == (422, 9001)
        assert res.get_json()["data"] == {"fields": {"days": "days 必须为 1–30 的整数"}}

    def test_stats_endpoints_admin_required(self, http):
        client, admin_headers, student_headers = http
        for path in ("/api/admin/stats/overview", "/api/admin/stats/trend"):
            res = client.get(path, headers=student_headers)
            assert (res.status_code, res.get_json()["code"]) == (403, 1005)
            res = client.get(path)
            assert res.status_code == 401
            assert res.get_json()["code"] in (1001, 1002, 1003)
