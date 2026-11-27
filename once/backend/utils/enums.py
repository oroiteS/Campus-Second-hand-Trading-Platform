PRODUCT_STATUS = {
    "PENDING": "待审核",
    "ON_SALE": "在售",
    "ORDERED": "已下单",
    "SOLD": "已售出",
    "OFF_SHELF": "已下架",
    "REJECTED": "已驳回",
}
PRODUCT_STATUS_VALUES = list(PRODUCT_STATUS.values())

ORDER_STATUS = {
    "PENDING_PAY": "待支付",
    "PENDING_SHIP": "待发货",
    "PENDING_RECEIVE": "待收货",
    "COMPLETED": "已完成",
    "CANCELLED": "已取消",
    "REFUNDING": "退款中",
    "REFUNDED": "已退款",
    "ARBITRATING": "仲裁中",
}
ORDER_STATUS_VALUES = list(ORDER_STATUS.values())

ESCROW_STATUS = {
    "NOT_ESCROWED": "未托管",
    "ESCROWED": "已托管",
    "SETTLED": "已结算",
    "REFUNDED": "已退回",
}
ESCROW_STATUS_VALUES = list(ESCROW_STATUS.values())

CREDIT_LEVELS = ["优秀", "良好", "一般", "待提升"]

ACCOUNT_STATUS = ["正常", "锁定", "禁用"]
CERT_STATUS = ["待认证", "已认证", "未通过"]
USER_ROLES = ["user", "admin"]

CATEGORIES = ["数码", "书籍", "生活用品", "服饰", "运动户外", "美妆", "乐器", "其他"]
CONDITIONS = ["全新", "九成新", "八成新", "有瑕疵"]
TRADE_MODES = {
    "ESCROW": "escrow",
    "OFFLINE": "offline",
}


def credit_level_of(score: int) -> str:
    if score is None:
        return "一般"
    if score >= 150:
        return "优秀"
    if score >= 110:
        return "良好"
    if score >= 60:
        return "一般"
    return "待提升"


def enums_dict() -> dict:
    return {
        "categories": CATEGORIES,
        "conditions": CONDITIONS,
        "trade_modes": list(TRADE_MODES.values()),
        "product_status": PRODUCT_STATUS_VALUES,
        "order_status": ORDER_STATUS_VALUES,
        "escrow_status": ESCROW_STATUS_VALUES,
        "credit_levels": CREDIT_LEVELS,
        "account_status": ACCOUNT_STATUS,
        "cert_status": CERT_STATUS,
        "user_roles": USER_ROLES,
    }