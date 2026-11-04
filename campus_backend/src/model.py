"""数据库实例与 ORM 模型集中定义（b1 用户域五模型 + b2 商品域四模型 +
b3 交易域四模型 + b4 聊天域两模型 + b5 管理域两模型）。

分层规则：本文件是依赖链最底层，禁止 import 本项目任何其他模块；
模型方法仅放单行数据行为（序列化 ``to_dict`` / 纯计算 ``display_name_recalc``），
跨行业务一律在 services。
"""

import os
from datetime import datetime, timedelta, timezone

from flask_sqlalchemy import SQLAlchemy

# db 实例全项目唯一，只能在 model.py 创建；app.py 仅做 init_app。
db = SQLAlchemy()

# 契约格式约定：时间一律 ISO 8601 含 +08:00 偏移（统一东八区）。
_CST = timezone(timedelta(hours=8))

# 主键列：契约 id 为 int64，MySQL 用 BIGINT 自增；SQLite 测试库退回 INTEGER
# （SQLite 仅 INTEGER PRIMARY KEY 才是 rowid 别名，BIGINT 主键不会自增）。
_PK = db.BigInteger().with_variant(db.Integer, "sqlite")


def prefix(name: str) -> str:
    """表名前缀助手：业务模型统一写 ``__tablename__ = prefix("users")``。

    唯一例外点：``__tablename__`` 在类定义期求值，早于任何应用上下文，
    无法读 ``app.config``，故此处直接 ``os.getenv``。其成立的前提是
    ``src/app.py`` 的 import 顺序保证 ``src.config``（load_dotenv）先于
    本模块加载；除本函数外，项目任何位置不得直接读环境变量。

    同机制也适用于 **schema 级唯一**的显式命名：外键约束名在 MySQL 8.0+
    要求数据库内唯一（重复报错 1826），不随表名加前缀会让主仓与同库
    worktree 各自 upgrade 撞名，因此同样经 ``prefix()`` 生成（见下方
    ``FK_USERS_AVATAR_IMAGE``）。普通/唯一索引名仅要求表内唯一
    （MySQL 跨表同名索引合法），保持裸名，不参与前缀。
    """
    return f"{os.getenv('DB_TABLE_PREFIX', '')}{name}"


# users.avatar_image_id → images.id 成环 FK 的显式约束名：模型与迁移脚本
# （ForeignKeyConstraint 声明 / create_foreign_key / drop_constraint 三处）
# 一律引用本常量，单一来源；主仓空前缀 → ``fk_users_avatar_image``，
# worktree ``b1be-`` → ``b1be-fk_users_avatar_image``。
FK_USERS_AVATAR_IMAGE = prefix("fk_users_avatar_image")

# ---- b2 商品域 FK 约束名（模型与迁移建/删两处统一引用，单一来源）----
# MySQL 8.0+ 外键约束名 schema 内唯一（重复报错 1826），与同库并存的
# 主仓/其他 worktree 不撞名必须随前缀参数化；普通/唯一索引名仅表内唯一，
# 保持裸名（backend/00「迁移纪律」）。
FK_PRODUCTS_SELLER = prefix("fk_products_seller")            # products.seller_id → users
FK_PRODUCTS_SCHOOL = prefix("fk_products_school")            # products.school_id → schools
FK_PRODUCTS_CAMPUS = prefix("fk_products_campus")        # products.campus_id → campuses
FK_PRODUCTS_CATEGORY = prefix("fk_products_category")    # products.category_id → categories
# product_images.product_id → products / product_images.image_id → images
FK_PRODUCT_IMAGES_PRODUCT = prefix("fk_product_images_product")
FK_PRODUCT_IMAGES_IMAGE = prefix("fk_product_images_image")
FK_FAVORITES_USER = prefix("fk_favorites_user")          # favorites.user_id → users
FK_FAVORITES_PRODUCT = prefix("fk_favorites_product")    # favorites.product_id → products

# ---- b3 交易域 FK 约束名（模型与迁移建/删两处统一引用，单一来源）----
# orders.product_id/seller_id/buyer_id/school_id
FK_ORDERS_PRODUCT = prefix("fk_orders_product")
FK_ORDERS_SELLER = prefix("fk_orders_seller")
FK_ORDERS_BUYER = prefix("fk_orders_buyer")
FK_ORDERS_SCHOOL = prefix("fk_orders_school")
# order_status_logs.order_id / operator_id
FK_ORDER_STATUS_LOGS_ORDER = prefix("fk_order_status_logs_order")
FK_ORDER_STATUS_LOGS_OPERATOR = prefix("fk_order_status_logs_operator")
# payments.order_id（1:1）
FK_PAYMENTS_ORDER = prefix("fk_payments_order")
# reviews.order_id（一单一评）/ product_id? / reviewer_id / reviewee_id
FK_REVIEWS_ORDER = prefix("fk_reviews_order")
FK_REVIEWS_PRODUCT = prefix("fk_reviews_product")
FK_REVIEWS_REVIEWER = prefix("fk_reviews_reviewer")
FK_REVIEWS_REVIEWEE = prefix("fk_reviews_reviewee")

# ---- b4 聊天域 FK 约束名（模型与迁移建/删两处统一引用，单一来源）----
# conversations.user_a_id / user_b_id / school_id
FK_CONVERSATIONS_USER_A = prefix("fk_conversations_user_a")
FK_CONVERSATIONS_USER_B = prefix("fk_conversations_user_b")
FK_CONVERSATIONS_SCHOOL = prefix("fk_conversations_school")
# conversations.last_message_id → chat_messages.id（与 chat_messages.conversation_id
# 成环；模型 use_alter、迁移手工 create_foreign_key / drop_constraint，b1 教训）
FK_CONVERSATIONS_LAST_MESSAGE = prefix("fk_conversations_last_message")
# chat_messages.conversation_id / sender_id / receiver_id
FK_CHAT_MESSAGES_CONVERSATION = prefix("fk_chat_messages_conversation")
FK_CHAT_MESSAGES_SENDER = prefix("fk_chat_messages_sender")
FK_CHAT_MESSAGES_RECEIVER = prefix("fk_chat_messages_receiver")

# ---- b5 管理域 FK 约束名（模型与迁移建/删两处统一引用，单一来源）----
# admin_logs.operator_id → users.id（b1 教训：模型与迁移同引常量）
FK_ADMIN_LOGS_OPERATOR = prefix("fk_admin_logs_operator")
# users.last_approved_school_id → schools.id（R7 认证来源持久态：撤销保留旧校）
FK_USERS_LAST_APPROVED_SCHOOL = prefix("fk_users_last_approved_school")
# order_covers.order_id → orders.id（v2.3 订单封面引用表，1:1 主键挂订单）
FK_ORDER_COVERS_ORDER = prefix("fk_order_covers_order")


def _cst_now() -> datetime:
    """建行列默认值：当前东八区时间。"""
    return datetime.now(_CST)


def cst_now() -> datetime:
    """当前东八区时间的公开入口：b3 起 services 的时间戳与窗口计算
    （paid_at / completed_at / sold_at / 支付超时 / 评价窗口）统一复用，
    不再各自实现时区常量（与 ``model.iso8`` 序列化同一口径）。"""
    return _cst_now()


# 东八区时区常量（services 计算窗口/序列化共用，公开名）
CST = _CST


def as_cst(value: datetime) -> datetime:
    """把库内读出的时间归一到东八区 aware：naive 视为东八区墙钟时间
    （MySQL DATETIME / SQLite 均不存时区，写入侧恒 ``_cst_now``），aware
    原样返回。b3 起窗口/比较计算统一先经本函数，禁 naive/aware 直接比较。
    """
    if value.tzinfo is None:
        return value.replace(tzinfo=_CST)
    return value


def _iso8(value: datetime | None) -> str | None:
    """datetime → 契约 ISO 8601 字符串（+08:00）。

    naive 值视为库内东八区墙钟时间（写入侧恒为 ``_cst_now``），补挂偏移后
    归一到东八区输出；MySQL DATETIME 不保存时区，读回 naive 即此情形。
    """
    if value is None:
        return None
    return as_cst(value).astimezone(_CST).replace(microsecond=0).isoformat()


def iso8(value: datetime | None) -> str | None:
    """``_iso8`` 的公开别名：b2 起 services 组装响应（如 ``favorited_at``）
    需要同一套「naive 视为东八区 + 秒级精度」归一逻辑，公开复用而非各自实现。
    """
    return _iso8(value)


def _money(value) -> float | None:
    """金额 Decimal → 契约 number（两位小数语义由 DECIMAL(10,2) 列保证）。

    仅作序列化输出；业务比较/计算一律在 Decimal 域完成，禁 float 直比。
    """
    return None if value is None else float(value)


def money(value) -> float | None:
    """``_money`` 的公开别名：b3 起 services 组装支付金额响应复用同一序列化。"""
    return _money(value)


class School(db.Model):
    """学校（认证与展示用的公开基础数据，维护入口属批次 5 管理域）。"""

    __tablename__ = prefix("schools")

    id = db.Column(_PK, primary_key=True, autoincrement=True)
    name = db.Column(db.String(64), nullable=False, unique=True)
    multi_campus = db.Column(db.Boolean, nullable=False, default=False)
    status = db.Column(db.String(16), nullable=False, default="enabled")
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=_cst_now)

    campuses = db.relationship(
        "Campus", back_populates="school", order_by="Campus.name"
    )

    def ref_dict(self) -> dict:
        """契约 SchoolRef 概要形态。"""
        return {
            "id": self.id,
            "name": self.name,
            "multi_campus": bool(self.multi_campus),
        }


class Campus(db.Model):
    """校区；多校区不构成隔离边界，只影响展示与可选筛选。"""

    __tablename__ = prefix("campuses")
    __table_args__ = (db.Index("idx_school", "school_id"),)

    id = db.Column(_PK, primary_key=True, autoincrement=True)
    school_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey(prefix("schools.id")),
        nullable=False,
    )
    name = db.Column(db.String(64), nullable=False)
    status = db.Column(db.String(16), nullable=False, default="enabled")
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=_cst_now)

    school = db.relationship("School", back_populates="campuses")

    def ref_dict(self) -> dict:
        """契约 CampusRef 概要形态。"""
        return {"id": self.id, "school_id": self.school_id, "name": self.name}


class Image(db.Model):
    """图片实体记录（文件落 uploads/，经鉴权路由 GET /api/images/{id} 访问）。"""

    __tablename__ = prefix("images")

    id = db.Column(_PK, primary_key=True, autoincrement=True)
    owner_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey(prefix("users.id")),
        nullable=False,
    )
    # 相对 UPLOAD_DIR 的路径：<purpose>/<年月>/<内容哈希>.<扩展名>
    path = db.Column(db.String(255), nullable=False)
    mime = db.Column(db.String(64), nullable=False)
    size_bytes = db.Column(db.BigInteger, nullable=False)
    sha256 = db.Column(db.String(64), nullable=False)
    # 值域批次内为 avatar / student_card，批次 2 起商品图等随契约扩展
    purpose = db.Column(db.String(32), nullable=False)
    # 独立预览态（v2.3）：unused（新上传）/ consumed（已合法绑定）/
    # unknown（存量旧图）。只控制独立预览，不是绑定资格；合法绑定事务置
    # consumed，失败回滚，解绑不回退。
    preview_state = db.Column(db.String(16), nullable=False, default="unknown")
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=_cst_now)

    def ref_dict(self) -> dict:
        """契约 ImageRef 概要形态（指向鉴权访问路由）。"""
        return {"id": self.id, "url": f"/api/images/{self.id}"}


class User(db.Model):
    """用户。username / student_no 注册后不可改；phone 空串清除存 NULL。"""

    __tablename__ = prefix("users")
    __table_args__ = (
        db.UniqueConstraint("username", name="uk_username"),
        db.UniqueConstraint("student_no", name="uk_student_no"),
        db.Index("idx_school_auth", "school_id", "auth_status"),
    )

    id = db.Column(_PK, primary_key=True, autoincrement=True)
    username = db.Column(db.String(32), nullable=False)
    student_no = db.Column(db.String(32), nullable=False)
    # bcrypt 加盐哈希（NFR-05），任何链路不得明文/可逆
    password_hash = db.Column(db.String(128), nullable=False)
    email = db.Column(db.String(254), nullable=False)
    nickname = db.Column(db.String(32), nullable=False)
    display_name = db.Column(db.String(160), nullable=False)
    # ^1\d{10}$；空串 = 清除（存 NULL），列本身 nullable
    phone = db.Column(db.String(11), nullable=True)
    school_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey(prefix("schools.id")),
        nullable=True,
    )
    campus_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey(prefix("campuses.id")),
        nullable=True,
    )
    # users ↔ images 双向引用成环，该侧 FK 以 use_alter 后置 ALTER 创建；
    # 约束名与迁移脚本共用 FK_USERS_AVATAR_IMAGE（MySQL 8.0+ schema 级唯一）
    avatar_image_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey(prefix("images.id"), name=FK_USERS_AVATAR_IMAGE, use_alter=True),
        nullable=True,
    )
    role = db.Column(db.String(16), nullable=False, default="student")
    auth_status = db.Column(db.String(16), nullable=False, default="unverified")
    status = db.Column(db.String(16), nullable=False, default="active")
    # 信誉分：批次 3 起有评价后非空；两位小数
    credit_score = db.Column(db.Numeric(5, 2), nullable=True)
    # ---- b5 管理域新增列 ----
    # 持久令牌版本（R5/B7）：ban 同事务自增、unban 不回退；JWT 签发侧以
    # ``tv`` 声明携带，common/auth 汇合点比对——解封不可能复活旧令牌。
    token_version = db.Column(db.Integer, nullable=False, default=0)
    # 认证来源历史三态（R7/裁定 1）：never_approved / known / unknown。
    # 新注册显式 never_approved；审核通过一律按本次审核置 known；
    # unknown 不阻断任何业务（仅经会话 history_audit_state 影响旧会话读写）。
    school_history_state = db.Column(db.String(16), nullable=False, default="never_approved")
    # 撤销前最近一次审核通过的学校（可空 FK；撤销保留、迁校判定证据）
    last_approved_school_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey(prefix("schools.id"), name=FK_USERS_LAST_APPROVED_SCHOOL),
        nullable=True,
    )
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=_cst_now)

    school = db.relationship("School", foreign_keys=[school_id])
    campus = db.relationship("Campus", foreign_keys=[campus_id])
    avatar = db.relationship("Image", foreign_keys=[avatar_image_id])

    def display_name_recalc(self, school: "School | None", campus: "Campus | None") -> str:
        """FR-USR-10 展示名生成（全项目单处实现）。

        b5 微改（R2/B5 + §链.7 关联安全适配）：``(校区)`` 后缀**仅多校区
        学校**（``school.multi_campus``）且本人校区非空**且校区确属本人
        学校**（``campus.school_id == school.id``，异常关联不拼用他校
        校区名）时追加——单校区学校即使因校区合并残留 campus 关联也不再
        拼接括号后缀。本方法不检查认证态（R1）：调用方必须按用户自己的
        ``auth_status`` 显式传参——仅 approved 传本人学校/校区，其余认证态
        传 ``(None, None)``；banned 与认证态独立（banned+approved 仍按
        approved 规则）。
        """
        if school is None:
            self.display_name = self.nickname
        else:
            name = f"{self.nickname}-{school.name}"
            if (
                campus is not None
                and school.multi_campus
                and campus.school_id == school.id
            ):
                name = f"{name}({campus.name})"
            self.display_name = name
        return self.display_name

    def to_profile_dict(self) -> dict:
        """契约 UserProfile 完整形态（个人中心 / 注册 / 登录 / 更新响应）。"""
        return {
            "id": self.id,
            "username": self.username,
            "student_no": self.student_no,
            "email": self.email,
            "nickname": self.nickname,
            "display_name": self.display_name,
            "phone": self.phone,
            "avatar": self.avatar.ref_dict() if self.avatar is not None else None,
            "school": self.school.ref_dict() if self.school is not None else None,
            "campus": self.campus.ref_dict() if self.campus is not None else None,
            "role": self.role,
            "auth_status": self.auth_status,
            "status": self.status,
            "credit_score": (
                float(self.credit_score) if self.credit_score is not None else None
            ),
            "created_at": _iso8(self.created_at),
        }

    def to_summary_dict(self) -> dict:
        """契约 UserSummary 概要形态（b3 订单买卖双方 / 评价人 / 主页共用）。"""
        return {
            "id": self.id,
            "display_name": self.display_name,
            "nickname": self.nickname,
            "avatar": self.avatar.ref_dict() if self.avatar is not None else None,
            "credit_score": (
                float(self.credit_score) if self.credit_score is not None else None
            ),
            "auth_status": self.auth_status,
            "role": self.role,
        }


class AuthApplication(db.Model):
    """校园认证申请；历史保留，驳回后可重提（审核动作属批次 5）。"""

    __tablename__ = prefix("auth_applications")
    __table_args__ = (db.Index("idx_user_status", "user_id", "status"),)

    id = db.Column(_PK, primary_key=True, autoincrement=True)
    user_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey(prefix("users.id")),
        nullable=False,
    )
    school_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey(prefix("schools.id")),
        nullable=False,
    )
    campus_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey(prefix("campuses.id")),
        nullable=True,
    )
    # 提交时须与注册学号完全一致（防代认证）；快照存申请时的值
    student_no = db.Column(db.String(32), nullable=False)
    real_name = db.Column(db.String(32), nullable=False)
    student_card_image_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey(prefix("images.id")),
        nullable=False,
    )
    # pending / approved / rejected
    status = db.Column(db.String(16), nullable=False, default="pending")
    reject_reason = db.Column(db.String(255), nullable=True)
    reviewer_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey(prefix("users.id")),
        nullable=True,
    )
    reviewed_at = db.Column(db.DateTime(timezone=True), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=_cst_now)

    school = db.relationship("School", foreign_keys=[school_id])
    campus = db.relationship("Campus", foreign_keys=[campus_id])
    student_card = db.relationship("Image", foreign_keys=[student_card_image_id])

    def to_dict(self) -> dict:
        """契约 AuthApplication 形态。"""
        return {
            "id": self.id,
            "school": self.school.ref_dict(),
            "campus": self.campus.ref_dict() if self.campus is not None else None,
            "student_no": self.student_no,
            "real_name": self.real_name,
            "student_card": self.student_card.ref_dict(),
            "status": self.status,
            "reject_reason": self.reject_reason,
            "reviewed_at": _iso8(self.reviewed_at),
            "created_at": _iso8(self.created_at),
        }


# ============================================================
# b2 商品域四模型（Category / Product / ProductImage / Favorite）
# ============================================================


class Category(db.Model):
    """商品分类（全局单级，维护入口属批次 5 管理域；本批仅读侧）。"""

    __tablename__ = prefix("categories")
    __table_args__ = (db.UniqueConstraint("name", name="uk_name"),)

    id = db.Column(_PK, primary_key=True, autoincrement=True)
    name = db.Column(db.String(64), nullable=False)
    sort_order = db.Column(db.Integer, nullable=False, default=0)
    # enabled / disabled
    status = db.Column(db.String(16), nullable=False, default="enabled")
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=_cst_now)

    def ref_dict(self) -> dict:
        """契约 CategoryRef 概要形态。"""
        return {"id": self.id, "name": self.name}


# 成色 5 档（契约 ProductCondition，2026-10-21 用户确认定稿，双端不得私改）
PRODUCT_CONDITIONS = ("brand_new", "as_new", "excellent", "good", "fair")
# 商品状态机（契约 ProductStatus；trading/sold 流入边属 b3，forced_off 写入属 b5）
PRODUCT_STATUSES = ("on_sale", "trading", "sold", "off_sale", "deleted")
# 敏感词复核状态（契约 ModerationStatus；词库与匹配属 b5，本批恒 normal）
MODERATION_STATUSES = ("normal", "pending_review", "handled")


class Product(db.Model):
    """商品。``school_id`` 为冗余隔离列（写入时落，读取侧 scoped_query 单列过滤）。

    ``forced_off`` 为管理员强下标记（b5 写入）：卖家重新上架时 service 据此
    拒绝（3002）。价格全链路 Decimal（DECIMAL(10,2)），模型 CHECK 仅兜底，
    业务校验在 service（模型层不抛业务码）。
    """

    __tablename__ = prefix("products")
    __table_args__ = (
        db.Index("idx_school_status_created", "school_id", "status", "created_at"),
        db.Index("idx_seller_status", "seller_id", "status"),
        db.Index("idx_category", "category_id"),
        db.CheckConstraint("price >= 0.01 AND price <= 99999.99"),
        db.CheckConstraint(
            "original_price IS NULL OR (original_price >= 0.01 AND original_price <= 99999.99)"
        ),
    )

    id = db.Column(_PK, primary_key=True, autoincrement=True)
    seller_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey(prefix("users.id"), name=FK_PRODUCTS_SELLER),
        nullable=False,
    )
    school_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey(prefix("schools.id"), name=FK_PRODUCTS_SCHOOL),
        nullable=False,
    )
    campus_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey(prefix("campuses.id"), name=FK_PRODUCTS_CAMPUS),
        nullable=True,
    )
    category_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey(prefix("categories.id"), name=FK_PRODUCTS_CATEGORY),
        nullable=False,
    )
    title = db.Column(db.String(50), nullable=False)
    description = db.Column(db.Text, nullable=False)
    price = db.Column(db.Numeric(10, 2), nullable=False)
    original_price = db.Column(db.Numeric(10, 2), nullable=True)
    condition = db.Column(db.String(16), nullable=False)
    status = db.Column(db.String(16), nullable=False, default="on_sale")
    moderation_status = db.Column(db.String(16), nullable=False, default="normal")
    forced_off = db.Column(db.Boolean, nullable=False, default=False)
    view_count = db.Column(db.Integer, nullable=False, default=0)
    favorite_count = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=_cst_now)
    updated_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=_cst_now, onupdate=_cst_now
    )
    # 成交时间（b3 订单完成时写入）
    sold_at = db.Column(db.DateTime(timezone=True), nullable=True)

    seller = db.relationship("User", foreign_keys=[seller_id])
    # 学校冗余列的只读关联（b5 管理端 AdminProductItem.school 组装用）
    school = db.relationship("School", foreign_keys=[school_id])
    category = db.relationship("Category", foreign_keys=[category_id])
    campus = db.relationship("Campus", foreign_keys=[campus_id])
    # 图集关联（数组序=展示排序）；重写图集经 reassign 交给 delete-orphan
    product_images = db.relationship(
        "ProductImage",
        order_by="ProductImage.sort_order",
        cascade="all, delete-orphan",
        back_populates="product",
    )

    def _seller_summary_dict(self) -> dict:
        """契约 UserSummary 形态（卖家卡片；b3 前信誉分恒 null）。"""
        seller = self.seller
        return {
            "id": seller.id,
            "display_name": seller.display_name,
            "nickname": seller.nickname,
            "avatar": seller.avatar.ref_dict() if seller.avatar is not None else None,
            "credit_score": (
                float(seller.credit_score) if seller.credit_score is not None else None
            ),
            "auth_status": seller.auth_status,
            "role": seller.role,
        }

    def to_summary_dict(self) -> dict:
        """契约 ProductSummary 概要形态（列表/搜索/推荐/状态变更响应共用）。"""
        first = self.product_images[0].image if self.product_images else None
        return {
            "id": self.id,
            "title": self.title,
            "price": _money(self.price),
            "original_price": _money(self.original_price),
            "condition": self.condition,
            "status": self.status,
            "cover": first.ref_dict() if first is not None else None,
            "favorite_count": self.favorite_count,
            "category": self.category.ref_dict() if self.category is not None else None,
            "seller": self._seller_summary_dict(),
            "campus": self.campus.ref_dict() if self.campus is not None else None,
            "created_at": _iso8(self.created_at),
        }

    def to_detail_dict(self) -> dict:
        """契约 ProductDetail 的商品本体形态。

        **不含** ``view_count``（每次详情 +1）与 ``is_favorited``（随观看者
        变化）：两者由 service 组装响应时补齐，缓存亦只落本方法输出
        （任务卡「缓存商品本体序列化」约定）。
        """
        data = self.to_summary_dict()
        data.update(
            {
                "description": self.description,
                "images": [pi.image.ref_dict() for pi in self.product_images],
                "updated_at": _iso8(self.updated_at),
            }
        )
        return data


class ProductImage(db.Model):
    """商品-图片关联（数组序=展示排序；孤儿清理经 idx_image 反查引用）。"""

    __tablename__ = prefix("product_images")
    __table_args__ = (
        db.UniqueConstraint("product_id", "image_id", name="uk_product_image"),
        db.Index("idx_image", "image_id"),
    )

    id = db.Column(_PK, primary_key=True, autoincrement=True)
    product_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey(prefix("products.id"), name=FK_PRODUCT_IMAGES_PRODUCT),
        nullable=False,
    )
    image_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey(prefix("images.id"), name=FK_PRODUCT_IMAGES_IMAGE),
        nullable=False,
    )
    sort_order = db.Column(db.Integer, nullable=False, default=0)

    product = db.relationship("Product", back_populates="product_images")
    image = db.relationship("Image")


class Favorite(db.Model):
    """商品收藏（重复收藏靠 uk_user_product 兜底转 9003；软删商品的收藏保留）。"""

    __tablename__ = prefix("favorites")
    __table_args__ = (
        db.UniqueConstraint("user_id", "product_id", name="uk_user_product"),
        db.Index("idx_user", "user_id"),
    )

    id = db.Column(_PK, primary_key=True, autoincrement=True)
    user_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey(prefix("users.id"), name=FK_FAVORITES_USER),
        nullable=False,
    )
    product_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey(prefix("products.id"), name=FK_FAVORITES_PRODUCT),
        nullable=False,
    )
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=_cst_now)


# ============================================================
# b3 交易域四模型（Order / OrderStatusLog / Payment / Review）
# ============================================================

# 订单状态机（契约 OrderStatus）：流转合法性校验在 order_service
ORDER_STATUSES = ("pending_payment", "paid", "completed", "cancelled", "closed")
# 支付渠道（契约 PaymentChannel）
PAYMENT_CHANNELS = ("wechat", "alipay")
# 支付记录状态（契约 PaymentStatus）
PAYMENT_STATUSES = ("pending", "paid", "refunded")


class Order(db.Model):
    """订单。``school_id`` 为冗余隔离列（买卖双方必同校，写入时落商品学校）。

    ``amount`` 取下单时商品 ``price`` 快照（DECIMAL(10,2)，全链路 Decimal）；
    商品快照不落冗余列——详情/列表 ``product`` 为实时关联查询（决策点 15），
    绕过商品可见性矩阵（sold 可见、deleted 返 null），序列化见
    ``to_summary_dict``。状态流转只经 ``order_service`` 单一入口，每次流转
    写 ``order_status_logs``。
    """

    __tablename__ = prefix("orders")
    # 索引名带 order_ 前缀：SQLite（测试库）索引名库级唯一，裸名
    # idx_seller_status 与 b2 products 同名冲突（MySQL 表内唯一无此约束，
    # b1/b2 全部索引即按模式内唯一命名，此处对齐）
    __table_args__ = (
        db.UniqueConstraint("order_no", name="uk_order_no"),
        db.Index("idx_order_buyer_status", "buyer_id", "status"),
        db.Index("idx_order_seller_status", "seller_id", "status"),
        db.Index("idx_order_school_created", "school_id", "created_at"),
    )

    id = db.Column(_PK, primary_key=True, autoincrement=True)
    # ORD + yyyyMMddHHMMSS + 6 位随机大写十六进制（order_service 生成，uk 兜底重试一次）
    order_no = db.Column(db.String(32), nullable=False)
    product_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey(prefix("products.id"), name=FK_ORDERS_PRODUCT),
        nullable=False,
    )
    seller_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey(prefix("users.id"), name=FK_ORDERS_SELLER),
        nullable=False,
    )
    buyer_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey(prefix("users.id"), name=FK_ORDERS_BUYER),
        nullable=False,
    )
    school_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey(prefix("schools.id"), name=FK_ORDERS_SCHOOL),
        nullable=False,
    )
    amount = db.Column(db.Numeric(10, 2), nullable=False)
    status = db.Column(db.String(16), nullable=False, default="pending_payment")
    deal_place = db.Column(db.String(50), nullable=True)
    buyer_remark = db.Column(db.String(200), nullable=True)
    paid_at = db.Column(db.DateTime(timezone=True), nullable=True)
    completed_at = db.Column(db.DateTime(timezone=True), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=_cst_now)
    # ---- v2.3 订单快照列（标题/成色与封面引用 order_covers 同版本写入）----
    # available（新单）/ unavailable（升级前旧单，三项恒 null，不回填现值）
    snapshot_state = db.Column(db.String(16), nullable=False, default="unavailable")
    snapshot_title = db.Column(db.String(50), nullable=True)
    snapshot_condition = db.Column(db.String(16), nullable=True)

    product = db.relationship("Product", foreign_keys=[product_id])
    # 同表双 FK（buyer/seller 均指向 users）：必须显式 foreign_keys
    buyer = db.relationship("User", foreign_keys=[buyer_id])
    seller = db.relationship("User", foreign_keys=[seller_id])
    status_logs = db.relationship(
        "OrderStatusLog",
        order_by="OrderStatusLog.created_at",
        cascade="all, delete-orphan",
    )
    # 1:1（order_id unique）
    payment = db.relationship("Payment", uselist=False, cascade="all, delete-orphan")
    review = db.relationship("Review", uselist=False, cascade="all, delete-orphan")

    def to_summary_dict(self, *, product: dict | None = "auto") -> dict:
        """契约 OrderSummary 形态。

        ``product`` 快照为订单语境实时关联序列化：默认（``"auto"``）取关联
        商品本体序列化，商品已删除（``status="deleted"``）→ ``null``——
        **绕过商品可见性矩阵**（sold 商品在订单语境可见，决策点 15）；
        显式传 ``None`` 跳过（调用方已判定不输出商品本体的场景预留）。
        """
        snapshot = product
        if snapshot == "auto":
            snapshot = (
                self.product.to_summary_dict()
                if self.product is not None and self.product.status != "deleted"
                else None
            )
        return {
            "id": self.id,
            "order_no": self.order_no,
            "status": self.status,
            "amount": _money(self.amount),
            "product": snapshot,
            "buyer": self.buyer.to_summary_dict(),
            "seller": self.seller.to_summary_dict(),
            "created_at": _iso8(self.created_at),
        }

    def to_detail_dict(
        self,
        *,
        pay_deadline: datetime | None,
    ) -> dict:
        """契约 OrderDetail 形态（summary + 时间线 / 支付记录 / 评价）。

        ``pay_deadline`` 由调用方按「下单时间 + 支付超时窗口」计算后传入
        （``PAY_TIMEOUT_MINUTES`` 是配置项，模型层不读配置）——固定派生值，
        各状态均原样输出（与契约各成功示例一致），超时线程注入窗口同口径。
        时间线 / 支付记录 / 评价经关系懒加载（详情单订单场景无 N+1 面）。
        """
        data = self.to_summary_dict()
        data.update(
            {
                "deal_place": self.deal_place,
                "buyer_remark": self.buyer_remark,
                "pay_deadline": _iso8(pay_deadline),
                "timeline": [log.to_dict() for log in self.status_logs],
                "payment": self.payment.to_dict() if self.payment is not None else None,
                "review": self.review.to_item_dict() if self.review is not None else None,
            }
        )
        return data


class OrderStatusLog(db.Model):
    """订单状态流水：每次流转一条（创建行 ``from_status=None``），b5 统计消费。"""

    __tablename__ = prefix("order_status_logs")
    __table_args__ = (db.Index("idx_order", "order_id"),)

    id = db.Column(_PK, primary_key=True, autoincrement=True)
    order_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey(prefix("orders.id"), name=FK_ORDER_STATUS_LOGS_ORDER),
        nullable=False,
    )
    from_status = db.Column(db.String(16), nullable=True)
    to_status = db.Column(db.String(16), nullable=False)
    operator_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey(prefix("users.id"), name=FK_ORDER_STATUS_LOGS_OPERATOR),
        nullable=False,
    )
    note = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=_cst_now)

    operator = db.relationship("User", foreign_keys=[operator_id])

    def to_dict(self) -> dict:
        """契约 OrderStatusLogItem 形态。"""
        return {
            "from_status": self.from_status,
            "to_status": self.to_status,
            "operator": self.operator.to_summary_dict(),
            "note": self.note,
            "created_at": _iso8(self.created_at),
        }


class Payment(db.Model):
    """支付记录（模拟支付，1:1 挂订单；pending → paid / refunded）。"""

    __tablename__ = prefix("payments")
    # 1:1 挂订单（与迁移同名约束；不裸用列级 unique=True 以免与迁移声明漂移）
    __table_args__ = (db.UniqueConstraint("order_id", name="uk_order_id"),)

    id = db.Column(_PK, primary_key=True, autoincrement=True)
    order_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey(prefix("orders.id"), name=FK_PAYMENTS_ORDER),
        nullable=False,
    )
    channel = db.Column(db.String(16), nullable=False)
    status = db.Column(db.String(16), nullable=False, default="pending")
    # PAY + yyyyMMddHHMMSS + 6 位随机大写十六进制（模拟支付流水号）
    transaction_no = db.Column(db.String(32), nullable=False)
    paid_at = db.Column(db.DateTime(timezone=True), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=_cst_now)

    def to_dict(self) -> dict:
        """契约 OrderDetail.payment 概要形态。"""
        return {
            "channel": self.channel,
            "status": self.status,
            "transaction_no": self.transaction_no,
            "paid_at": _iso8(self.paid_at),
        }


class Review(db.Model):
    """订单评价（买家评卖家，一单一评不可修改：uk_order 兜底）。"""

    __tablename__ = prefix("reviews")
    __table_args__ = (
        db.UniqueConstraint("order_id", name="uk_order"),
        db.Index("idx_reviewee", "reviewee_id"),
    )

    id = db.Column(_PK, primary_key=True, autoincrement=True)
    order_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey(prefix("orders.id"), name=FK_REVIEWS_ORDER),
        nullable=False,
    )
    # 冗余展示列（评价时从订单快照）；商品删除后保留 id 供追溯
    product_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey(prefix("products.id"), name=FK_REVIEWS_PRODUCT),
        nullable=True,
    )
    reviewer_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey(prefix("users.id"), name=FK_REVIEWS_REVIEWER),
        nullable=False,
    )
    reviewee_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey(prefix("users.id"), name=FK_REVIEWS_REVIEWEE),
        nullable=False,
    )
    # 1–5 星整数（TINYINT；service 校验值域）
    rating = db.Column(db.SmallInteger, nullable=False)
    content = db.Column(db.String(500), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=_cst_now)

    reviewer = db.relationship("User", foreign_keys=[reviewer_id])
    product = db.relationship("Product", foreign_keys=[product_id])

    def to_item_dict(self) -> dict:
        """契约 ReviewItem 形态（订单详情内嵌与用户主页列表共用）。"""
        return {
            "id": self.id,
            "order_id": self.order_id,
            "product_id": self.product_id,
            "product_title": self.product.title if self.product is not None else None,
            "rating": self.rating,
            "content": self.content,
            "reviewer": self.reviewer.to_summary_dict(),
            "created_at": _iso8(self.created_at),
        }

# ============================================================
# b4 聊天域两模型（Conversation / ChatMessage）
# ============================================================

# 聊天消息类型（契约 ChatContentType，0.1.0 沿用；值域校验在 service）
CHAT_CONTENT_TYPES = ("text", "image")


class Conversation(db.Model):
    """会话（用户对维度单线，FR-CHT-02）。

    规范化存储 ``user_a_id < user_b_id``，``uk_user_pair`` 唯一约束兜底
    并发双开（撞库捕获转复用在 conversation_service）；``school_id`` 为
    冗余隔离列（双方必同校，创建时落）。``last_message_id`` 与
    ``ChatMessage.conversation_id`` 成环：模型 ``use_alter`` 后置建，
    迁移内手工 create_foreign_key（b1 教训）。
    """

    __tablename__ = prefix("conversations")
    __table_args__ = (
        db.UniqueConstraint("user_a_id", "user_b_id", name="uk_user_pair"),
        db.Index("idx_user_a", "user_a_id"),
        db.Index("idx_user_b", "user_b_id"),
    )

    id = db.Column(_PK, primary_key=True, autoincrement=True)
    user_a_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey(prefix("users.id"), name=FK_CONVERSATIONS_USER_A),
        nullable=False,
    )
    user_b_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey(prefix("users.id"), name=FK_CONVERSATIONS_USER_B),
        nullable=False,
    )
    school_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey(prefix("schools.id"), name=FK_CONVERSATIONS_SCHOOL),
        nullable=False,
    )
    # 最后一条消息（冗余列，send_message 单事务内同步；成环 FK 见类 docstring）
    last_message_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey(
            prefix("chat_messages.id"),
            name=FK_CONVERSATIONS_LAST_MESSAGE,
            use_alter=True,
        ),
        nullable=True,
    )
    last_message_at = db.Column(db.DateTime(timezone=True), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=_cst_now)
    # ---- b5 R6/R7 会话迁校列 ----
    # 单向永久墓碑（异校审核通过同事务置值；不可清除、迁回原校不复活）
    invalidated_at = db.Column(db.DateTime(timezone=True), nullable=True)
    # 会话历史审计态（裁定 2）：verified（正常）/ pending（只读：读放行、
    # 写 409/9003）。仅曾有 approved 记录的用户进入会话历史审计（R9/be-6）。
    history_audit_state = db.Column(db.String(16), nullable=False, default="verified")

    user_a = db.relationship("User", foreign_keys=[user_a_id])
    user_b = db.relationship("User", foreign_keys=[user_b_id])
    last_message = db.relationship("ChatMessage", foreign_keys=[last_message_id])

    def to_summary_dict(self, viewer: "User", *, unread_count: int = 0) -> dict:
        """契约 ConversationSummary 形态（会话列表条目 / 创建复用响应同型）。

        ``peer`` 取会话对端（``user_a if viewer==user_b else user_b``）；
        ``unread_count`` 是「我」作为接收方的未读数，来源（Redis meta 优先
        回源 MySQL）在 service 层组装后传入——模型层不读缓存。
        ``last_message`` 为空会话（尚未发消息）时为 None。
        """
        peer = self.user_a if viewer.id == self.user_b_id else self.user_b
        return {
            "id": self.id,
            "peer": peer.to_summary_dict(),
            "last_message": (
                self.last_message.to_preview_dict()
                if self.last_message is not None
                else None
            ),
            "unread_count": unread_count,
            "created_at": _iso8(self.created_at),
        }


class ChatMessage(db.Model):
    """聊天消息（MySQL 全量持久化，FR-CHT-04）。

    ``content_type`` 值域 text / image（服务层校验枚举）；DB 沿 ER 图仅
    ``content`` 一列：文本存原文（1–2000 字符），图片存 ``image_id`` 十进制
    字符串，序列化时组装 ``ImageRef``（决策点 5，不增冗余列）。``read_at``
    由 mark_read 单事务批量置值（receiver 维度）。
    """

    __tablename__ = prefix("chat_messages")
    __table_args__ = (db.Index("idx_conversation_created", "conversation_id", "created_at"),)

    id = db.Column(_PK, primary_key=True, autoincrement=True)
    conversation_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey(prefix("conversations.id"), name=FK_CHAT_MESSAGES_CONVERSATION),
        nullable=False,
    )
    sender_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey(prefix("users.id"), name=FK_CHAT_MESSAGES_SENDER),
        nullable=False,
    )
    receiver_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey(prefix("users.id"), name=FK_CHAT_MESSAGES_RECEIVER),
        nullable=False,
    )
    # text / image（枚举校验在 conversation_service）
    content_type = db.Column(db.String(16), nullable=False)
    # text 存原文；image 存 image_id 十进制字符串（序列化组装 ImageRef）
    content = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=_cst_now)
    # 对方已读时间（receiver 上报 mark_read 时置；未读为 NULL）
    read_at = db.Column(db.DateTime(timezone=True), nullable=True)

    conversation = db.relationship("Conversation", foreign_keys=[conversation_id])
    sender = db.relationship("User", foreign_keys=[sender_id])

    def _image_ref(self, image_ref: object) -> dict | None:
        """解析图片引用：``"auto"`` 按内嵌 image_id 查 images 表；否则透传。"""
        if self.content_type != "image":
            return None
        if image_ref != "auto":
            return image_ref  # type: ignore[return-value]
        image = db.session.get(Image, int(self.content or "0"))
        return image.ref_dict() if image is not None else None

    def _preview_fields(self, image_ref: object = "auto") -> dict:
        """message:new / ChatMessagePreview 共通字段（content/image 双字段口径）。"""
        return {
            "sender_id": self.sender_id,
            "content_type": self.content_type,
            "content": self.content if self.content_type == "text" else None,
            "image": self._image_ref(image_ref),
            "created_at": _iso8(self.created_at),
        }

    def to_preview_dict(self, *, image_ref: object = "auto") -> dict:
        """契约 ChatMessagePreview 形态（会话列表 last_message / WS message:new）。

        ``image_ref`` 缺省 ``"auto"`` 按行内 image_id 查 images 组装；
        批量序列化场景可显式传入预载结果（dict / None）防 N+1。
        """
        return {"message_id": self.id, **self._preview_fields(image_ref)}

    def to_dict(self, *, image_ref: object = "auto") -> dict:
        """契约 ChatMessage 形态（历史消息条目；与 message:new 逐字段对齐）。

        ``image_ref`` 语义同 ``to_preview_dict``。
        """
        return {
            "id": self.id,
            "conversation_id": self.conversation_id,
            **self._preview_fields(image_ref),
            "read_at": _iso8(self.read_at),
        }


# ============================================================
# b5 管理域两模型（AdminLog / OrderCover）
# ============================================================

# 管理操作日志动作枚举（契约 AdminLogItem.action；含 import/dismiss，
# 实现/查询两端不得加白名单拒写或漏列）
ADMIN_LOG_ACTIONS = (
    "approve",
    "reject",
    "ban",
    "unban",
    "revoke_cert",
    "force_off",
    "restore",
    "dismiss",
    "delete_product",
    "school_create",
    "school_update",
    "category_create",
    "category_update",
    "import_schools",
)
# 管理操作日志靶点类型枚举（契约 AdminLogItem.target_type；import 为批次对象）
ADMIN_LOG_TARGET_TYPES = (
    "certification",
    "user",
    "product",
    "school",
    "category",
    "import",
)


class AdminLog(db.Model):
    """管理操作日志（FR-ADM-09）：只增不改——无 update/delete 接口。

    ``target_label`` 为写入时快照（如「用户 smokeA」「商品 旧键盘」），
    不随对象后续改名漂移；``target_id`` 对 import 批次对象恒 0。
    写入纪律：``record_admin_log``（admin_log_service）在调用方事务内
    INSERT，与业务变更同一 commit。
    """

    __tablename__ = prefix("admin_logs")
    __table_args__ = (
        db.Index("idx_logs_target", "target_type", "target_id"),
        db.Index("idx_logs_created", "created_at"),
    )

    id = db.Column(_PK, primary_key=True, autoincrement=True)
    operator_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey(prefix("users.id"), name=FK_ADMIN_LOGS_OPERATOR),
        nullable=False,
    )
    target_type = db.Column(db.String(16), nullable=False)
    target_id = db.Column(db.BigInteger().with_variant(db.Integer, "sqlite"), nullable=False)
    target_label = db.Column(db.String(160), nullable=False)
    action = db.Column(db.String(32), nullable=False)
    reason = db.Column(db.String(200), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=_cst_now)

    operator = db.relationship("User", foreign_keys=[operator_id])

    def to_dict(self) -> dict:
        """契约 AdminLogItem 形态（operator 为当前 UserSummary 引用）。"""
        return {
            "id": self.id,
            "operator": self.operator.to_summary_dict(),
            "target_type": self.target_type,
            "target_id": self.target_id,
            "target_label": self.target_label,
            "action": self.action,
            "reason": self.reason,
            "created_at": _iso8(self.created_at),
        }


class OrderCover(db.Model):
    """订单封面私有副本引用（v2.3）：1:1 主键挂订单，文件独立于普通图集。

    ``storage_key`` 为 UPLOAD_DIR 下相对路径
    ``order_cover/YYYY-MM/<随机唯一订单存储键>/<sha256>.<ext>``；
    ``sha256`` 为原始字节（含 EXIF）哈希。文件与引用同一事务纪律见
    order_service（第 12 步改造；本卡仅落模型与迁移）。
    """

    __tablename__ = prefix("order_covers")

    order_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey(prefix("orders.id"), name=FK_ORDER_COVERS_ORDER),
        primary_key=True, autoincrement=False,
    )
    storage_key = db.Column(db.String(255), nullable=False, unique=True)
    mime = db.Column(db.String(64), nullable=False)
    size_bytes = db.Column(db.BigInteger, nullable=False)
    sha256 = db.Column(db.String(64), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=_cst_now)
