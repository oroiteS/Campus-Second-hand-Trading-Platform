"""管理员全局统计；只查当前模型前缀，不按请求的 school scope 过滤。

overview 固定四条集合聚合，trend 固定三条 DATE 分组聚合；不加载实体，
不跨事实表联查，避免用户/申请/商品/订单的一对多关系放大计数。
"""

from datetime import date, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy import case, func, select

from src.common.errors import ApiError, ErrorCode
from src.model import AuthApplication, Category, Order, Product, User, cst_now, db, money

_GMV_STATUSES = ("paid", "completed")


def _gmv_sum():
    # CASE 的金额分支保留 Numeric(10,2) 类型：MySQL SUM 在 Decimal 域计算，
    # SQLAlchemy 也将 SQLite 聚合结果归一为两位 Decimal，再交既有 money 输出。
    return func.coalesce(
        func.sum(case((Order.status.in_(_GMV_STATUSES), Order.amount), else_=0)),
        Decimal("0.00"),
    )


def overview() -> dict:
    """StatsOverview：全部用户/订单，未删商品，当前 paid/completed 的 GMV。

    每个事实表只聚合一趟；商品按分类同时计算总量/在售/已售计数，
    再对分类聚合行求和得到全局指标，不重复扫描商品表。分类为必填 FK，
    联查分类主键不放大计数；无商品分类不补零、空集合 []，停用仍归属。
    """
    users = db.session.execute(
        select(
            func.count(User.id).label("user_count"),
            func.count(case((User.auth_status == "approved", 1))).label("approved_count"),
        )
    ).one()
    pending = db.session.scalar(
        select(func.count(AuthApplication.id)).where(AuthApplication.status == "pending")
    )
    orders = db.session.execute(
        select(func.count(Order.id).label("order_count"), _gmv_sum().label("gmv_total"))
    ).one()
    categories = db.session.execute(
        select(
            Category.id,
            Category.name,
            func.count(Product.id).label("product_count"),
            func.count(case((Product.status == "on_sale", 1))).label("on_sale_count"),
            func.count(case((Product.status == "sold", 1))).label("sold_count"),
        )
        .select_from(Product)
        .join(Category, Category.id == Product.category_id)
        .where(Product.status != "deleted")
        .group_by(Category.id, Category.name)
        .order_by(Category.id)
    ).all()
    return {
        "user_count": users.user_count,
        "approved_count": users.approved_count,
        "pending_review_count": pending,
        "product_count": sum(row.product_count for row in categories),
        "on_sale_count": sum(row.on_sale_count for row in categories),
        "sold_count": sum(row.sold_count for row in categories),
        "order_count": orders.order_count,
        "gmv_total": money(orders.gmv_total),
        "category_distribution": [
            {"category_id": row.id, "category_name": row.name, "product_count": row.product_count}
            for row in categories
        ],
    }


def _date_key(value: date | str) -> str:
    """MySQL DATE 可返回 date，SQLite DATE 返回 ISO 字符串；均不再偏移。"""
    return value.isoformat() if isinstance(value, date) else date.fromisoformat(value).isoformat()


def trend(days: int) -> dict:
    """StatsTrend：含东八区今日的连续 1–30 日，升序补零。

    调用者须显式传 int（不接受 bool/字符串/浮点数），非法值抛 9001；
    缺省 7 与 HTTP 参数解析归 route，service 不读 request/环境。
    created_at 已是东八区墙钟时间，直接 DATE；半开窗口不含明日。
    商品创建数不随后续软删回溯；订单 GMV 归创建日、取当前状态快照，
    后续支付/取消会改变历史日 GMV，而非按 paid_at 统计成交流水。
    """
    if type(days) is not int or not 1 <= days <= 30:
        raise ApiError(
            ErrorCode.VALIDATION_ERROR,
            data={"fields": {"days": "days 必须为 1–30 的整数"}},
        )
    today = cst_now().date()
    first = today - timedelta(days=days - 1)
    # DATETIME 持久化不存时区，窗口使用同一东八区 naive 墙钟，禁止 UTC 转换。
    start = datetime.combine(first, time.min)
    end = datetime.combine(today + timedelta(days=1), time.min)
    points = {
        (first + timedelta(days=offset)).isoformat(): {
            "date": (first + timedelta(days=offset)).isoformat(),
            "new_users": 0,
            "new_products": 0,
            "new_orders": 0,
            "gmv": money(Decimal("0.00")),
        }
        for offset in range(days)
    }
    for model, field in ((User, "new_users"), (Product, "new_products"), (Order, "new_orders")):
        day = func.date(model.created_at)
        columns = [day.label("day"), func.count(model.id).label("new_count")]
        if model is Order:
            columns.append(_gmv_sum().label("gmv"))
        rows = db.session.execute(
            select(*columns)
            .where(model.created_at >= start, model.created_at < end)
            .group_by(day)
        ).all()
        # 只遍历聚合后至多 days 条结果，而非逐行加载 ORM 实体/逐日查库。
        for row in rows:
            point = points[_date_key(row.day)]
            point[field] = row.new_count
            if model is Order:
                point["gmv"] = money(row.gmv)
    return {"days": days, "points": list(points.values())}
