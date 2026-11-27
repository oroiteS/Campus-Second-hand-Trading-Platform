from utils.times import utcnow
from extensions import db


class TimestampMixin:
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class User(TimestampMixin, db.Model):
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    account = db.Column(db.String(64), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    nickname = db.Column(db.String(20), nullable=False)
    avatar_url = db.Column(db.String(255))
    contact = db.Column(db.String(64))
    campus_no = db.Column(db.String(32), unique=True, nullable=False)
    campus_name = db.Column(db.String(64), nullable=False)
    real_name = db.Column(db.String(32), nullable=False)
    cert_status = db.Column(db.String(16), nullable=False, default="待认证")
    role = db.Column(db.String(16), nullable=False, default="user")
    account_status = db.Column(db.String(16), nullable=False, default="正常")
    fail_count = db.Column(db.Integer, nullable=False, default=0)
    lock_until = db.Column(db.DateTime)
    credit_score = db.Column(db.Integer, nullable=False, default=100)
    credit_level = db.Column(db.String(16), nullable=False, default="一般")

    def to_brief(self):
        return {
            "id": self.id,
            "nickname": self.nickname,
            "avatar": self.avatar_url,
            "credit_level": self.credit_level,
            "credit_score": self.credit_score,
            "cert_status": self.cert_status,
            "status": self.account_status,
        }

    def to_profile(self):
        return {
            "id": self.id,
            "account": self.account,
            "nickname": self.nickname,
            "avatar": self.avatar_url,
            "contact": self.contact,
            "campus_no": self.campus_no,
            "campus_name": self.campus_name,
            "real_name": self.real_name,
            "cert_status": self.cert_status,
            "role": self.role,
            "account_status": self.account_status,
            "credit_score": self.credit_score,
            "credit_level": self.credit_level,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class Certification(TimestampMixin, db.Model):
    __tablename__ = "credentials"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    campus_no = db.Column(db.String(32), nullable=False)
    campus_name = db.Column(db.String(64), nullable=False)
    real_name = db.Column(db.String(32), nullable=False)
    status = db.Column(db.String(16), nullable=False, default="审核中")
    reject_reason = db.Column(db.String(200))
    verified_by = db.Column(db.String(64))


class Product(TimestampMixin, db.Model):
    __tablename__ = "products"
    id = db.Column(db.Integer, primary_key=True)
    seller_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    title = db.Column(db.String(50), nullable=False)
    description = db.Column(db.String(1000), nullable=False)
    price = db.Column(db.Numeric(10, 2), nullable=False)
    category = db.Column(db.String(32), nullable=False)
    condition = db.Column(db.String(16), nullable=False)
    trade_mode = db.Column(db.String(16), nullable=False)
    status = db.Column(db.String(16), nullable=False, default="待审核", index=True)
    reject_reason = db.Column(db.String(200))
    reviewed_at = db.Column(db.DateTime)
    sold_at = db.Column(db.DateTime)

    images = db.relationship(
        "ProductImage", backref="product", cascade="all, delete-orphan", order_by="ProductImage.sort_order"
    )

    def to_card(self, seller=None):
        return {
            "id": self.id,
            "title": self.title,
            "price": float(self.price),
            "cover_image": self.images[0].file_key if self.images else None,
            "category": self.category,
            "condition": self.condition,
            "trade_mode": self.trade_mode,
            "status": self.status,
            "seller": seller or {"id": self.seller_id, "nickname": "", "credit_level": ""},
        }

    def to_detail(self, seller=None, images=None, is_favorite=None, can_trade=None):
        return {
            "id": self.id,
            "title": self.title,
            "description": self.description,
            "price": float(self.price),
            "category": self.category,
            "condition": self.condition,
            "trade_mode": self.trade_mode,
            "status": self.status,
            "reject_reason": self.reject_reason,
            "images": [i.file_key for i in self.images],
            "seller": seller,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "is_favorite": is_favorite,
            "can_trade": can_trade,
            "order_active": self.status == "已下单",
        }


class ProductImage(db.Model):
    __tablename__ = "product_images"
    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id"), nullable=False, index=True)
    file_key = db.Column(db.String(255), nullable=False)
    sort_order = db.Column(db.Integer, nullable=False, default=0)


class Conversation(TimestampMixin, db.Model):
    __tablename__ = "conversations"
    __table_args__ = (
        db.UniqueConstraint("user_a_id", "user_b_id", "product_id", name="uq_conv_product"),
        db.UniqueConstraint("user_a_id", "user_b_id", "wantbuy_id", name="uq_conv_wantbuy"),
    )
    id = db.Column(db.Integer, primary_key=True)
    user_a_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    user_b_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id"))
    wantbuy_id = db.Column(db.Integer, db.ForeignKey("wantbuys.id"))
    last_message_at = db.Column(db.DateTime)


class Message(db.Model):
    __tablename__ = "messages"
    __table_args__ = (
        db.Index("idx_conv_id_msgs", "conversation_id", "id"),
    )
    id = db.Column(db.Integer, primary_key=True)
    conversation_id = db.Column(db.Integer, db.ForeignKey("conversations.id"), nullable=False, index=True)
    sender_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    content = db.Column(db.String(500), nullable=False)
    is_read = db.Column(db.Boolean, nullable=False, default=False)
    sent_at = db.Column(db.DateTime, nullable=False, default=utcnow)


class Favorite(db.Model):
    __tablename__ = "favorites"
    __table_args__ = (db.UniqueConstraint("user_id", "product_id", name="uq_fav_user_product"),)
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id"), nullable=False, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)


class ActiveOrderIndex(db.Index):
    pass


class Order(TimestampMixin, db.Model):
    __tablename__ = "orders"
    __table_args__ = (
        db.Index(
            "uk_active_order",
            "product_id",
            unique=True,
            sqlite_where=db.text("status IN ('待支付', '待发货', '待收货', '退款中')"),
        ),
        db.Index("idx_buyer", "buyer_id", "created_at"),
        db.Index("idx_seller", "seller_id", "created_at"),
        db.Index("idx_status_escrow", "status", "escrow_status"),
    )
    id = db.Column(db.Integer, primary_key=True)
    order_no = db.Column(db.String(32), unique=True, nullable=False, index=True)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id"), nullable=False)
    buyer_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    seller_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    amount = db.Column(db.Numeric(10, 2), nullable=False)
    status = db.Column(db.String(16), nullable=False, default="待支付")
    escrow_status = db.Column(db.String(16), nullable=False, default="未托管")
    paid_at = db.Column(db.DateTime)
    shipped_at = db.Column(db.DateTime)
    confirmed_at = db.Column(db.DateTime)
    closed_at = db.Column(db.DateTime)
    auto_confirm_at = db.Column(db.DateTime)
    refund_reason = db.Column(db.String(300))

    flows = db.relationship("EscrowFlow", backref="order", lazy="dynamic")
    dispute = db.relationship("Dispute", backref="order", uselist=False)

    def to_summary(self, product=None, counter_party=None):
        return {
            "order_no": self.order_no,
            "product_summary": {
                "id": self.product_id,
                "title": product.title if product else None,
                "price": float(product.price) if product else float(self.amount),
                "cover_image": product.images[0].file_key if product and product.images else None,
            },
            "counter_party": counter_party,
            "amount": float(self.amount),
            "status": self.status,
            "escrow_status": self.escrow_status,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class EscrowFlow(db.Model):
    __tablename__ = "escrow_flows"
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("orders.id"), nullable=False, index=True)
    action = db.Column(db.String(32), nullable=False)
    amount = db.Column(db.Numeric(10, 2), nullable=False)
    from_status = db.Column(db.String(16), nullable=False)
    to_status = db.Column(db.String(16), nullable=False)
    operator_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)


class Dispute(TimestampMixin, db.Model):
    __tablename__ = "disputes"
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("orders.id"), nullable=False, unique=True)
    applicant_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    reason = db.Column(db.String(500), nullable=False)
    evidence = db.Column(db.Text)
    status = db.Column(db.String(16), nullable=False, default="待仲裁")
    arbitrator_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    verdict = db.Column(db.String(32))
    comment = db.Column(db.String(500))
    resolved_at = db.Column(db.DateTime)


class Review(TimestampMixin, db.Model):
    __tablename__ = "reviews"
    __table_args__ = (db.UniqueConstraint("order_id", "reviewer_id", name="uq_review_order_reviewer"),)
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("orders.id"), nullable=False, index=True)
    reviewer_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    reviewee_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    score = db.Column(db.Integer, nullable=False)
    content = db.Column(db.String(300))
    status = db.Column(db.String(16), nullable=False, default="正常")


class CreditRecord(db.Model):
    __tablename__ = "credit_records"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    delta = db.Column(db.Integer, nullable=False)
    reason = db.Column(db.String(64), nullable=False)
    ref_type = db.Column(db.String(32))
    ref_id = db.Column(db.Integer)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)


class WantBuy(TimestampMixin, db.Model):
    __tablename__ = "wantbuys"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    title = db.Column(db.String(50), nullable=False)
    price_min = db.Column(db.Numeric(10, 2), nullable=False)
    price_max = db.Column(db.Numeric(10, 2), nullable=False)
    condition = db.Column(db.String(16))
    description = db.Column(db.String(500))
    status = db.Column(db.String(16), nullable=False, default="进行中", index=True)

    offers = db.relationship("Offer", backref="wantbuy", lazy="dynamic")

    def to_card(self, publisher=None, offer_count=None):
        return {
            "id": self.id,
            "title": self.title,
            "price_min": float(self.price_min),
            "price_max": float(self.price_max),
            "condition": self.condition,
            "description": self.description,
            "status": self.status,
            "offer_count": offer_count if offer_count is not None else self.offers.count(),
            "publisher": publisher,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class Offer(TimestampMixin, db.Model):
    __tablename__ = "offers"
    __table_args__ = (db.UniqueConstraint("wantbuy_id", "seller_id", name="uq_offer_wantbuy_seller"),)
    id = db.Column(db.Integer, primary_key=True)
    wantbuy_id = db.Column(db.Integer, db.ForeignKey("wantbuys.id"), nullable=False, index=True)
    seller_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    price = db.Column(db.Numeric(10, 2), nullable=False)
    message = db.Column(db.String(200))
    status = db.Column(db.String(16), nullable=False, default="有效")


class AdminLog(db.Model):
    __tablename__ = "admin_logs"
    id = db.Column(db.Integer, primary_key=True)
    admin_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    action = db.Column(db.String(64), nullable=False)
    target_type = db.Column(db.String(32), nullable=False)
    target_id = db.Column(db.Integer, nullable=False)
    detail = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)


class Notification(db.Model):
    __tablename__ = "notifications"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    type = db.Column(db.String(32), nullable=False)
    title = db.Column(db.String(100), nullable=False)
    content = db.Column(db.String(500), nullable=False)
    is_read = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)


class FileRecord(db.Model):
    __tablename__ = "files"
    id = db.Column(db.Integer, primary_key=True)
    file_key = db.Column(db.String(255), unique=True, nullable=False)
    uploader_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    mime = db.Column(db.String(64), nullable=False)
    size = db.Column(db.Integer, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)


class SensitiveWord(db.Model):
    __tablename__ = "sensitive_words"
    id = db.Column(db.Integer, primary_key=True)
    word = db.Column(db.String(64), unique=True, nullable=False)
    category = db.Column(db.String(16), nullable=False)
    action = db.Column(db.String(16), nullable=False, default="block")