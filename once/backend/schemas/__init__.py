import re
from marshmallow import Schema, fields, validates, ValidationError, validate
from utils.enums import CATEGORIES, CONDITIONS


class RegisterSchema(Schema):
    account = fields.Str(required=True, validate=lambda v: len(v) <= 64)
    password = fields.Str(required=True)
    nickname = fields.Str(required=True, validate=lambda v: 1 <= len(v) <= 20)
    campus_no = fields.Str(required=True, validate=lambda v: 1 <= len(v) <= 32)
    campus_name = fields.Str(required=True, validate=lambda v: 1 <= len(v) <= 64)
    real_name = fields.Str(required=True, validate=lambda v: 1 <= len(v) <= 32)
    avatar_url = fields.Str(load_default=None, allow_none=True)

    @validates("password")
    def check_password(self, value):
        if len(value) < 8 or not re.search(r"[A-Za-z]", value) or not re.search(r"\d", value):
            raise ValidationError("密码长度至少8位且需包含字母和数字")


class LoginSchema(Schema):
    account = fields.Str(required=True)
    password = fields.Str(required=True)


class AuthStatusSchema(Schema):
    cert_status = fields.Str(validate=lambda v: v in ("待认证", "已认证", "未通过"))


class ProfileUpdateSchema(Schema):
    nickname = fields.Str(validate=lambda v: 1 <= len(v) <= 20)
    avatar_url = fields.Str(validate=lambda v: len(v) <= 255)
    contact = fields.Str(validate=lambda v: len(v) <= 64)

    @validates("nickname")
    def _v(self, value):
        if len(value) < 1:
            raise ValidationError("昵称不能为空")


class ProductCreateSchema(Schema):
    title = fields.Str(required=True, validate=lambda v: 1 <= len(v) <= 50)
    description = fields.Str(required=True, validate=lambda v: 1 <= len(v) <= 1000)
    price = fields.Decimal(required=True, places=2)
    category = fields.Str(required=True, validate=validate.OneOf(CATEGORIES))
    condition = fields.Str(required=True, validate=validate.OneOf(CONDITIONS))
    trade_mode = fields.Str(required=True, validate=validate.OneOf(["escrow", "offline"]))
    images = fields.List(fields.Str(), required=True, validate=lambda v: 1 <= len(v) <= 9)

    @validates("price")
    def check_price(self, value):
        if value <= 0:
            raise ValidationError("价格必须大于0")


class ProductUpdateSchema(Schema):
    title = fields.Str(validate=lambda v: 1 <= len(v) <= 50)
    description = fields.Str(validate=lambda v: 1 <= len(v) <= 1000)
    price = fields.Decimal(places=2)
    category = fields.Str(validate=validate.OneOf(CATEGORIES))
    condition = fields.Str(validate=validate.OneOf(CONDITIONS))
    trade_mode = fields.Str(validate=validate.OneOf(["escrow", "offline"]))
    images = fields.List(fields.Str(), validate=lambda v: 1 <= len(v) <= 9)

    @validates("price")
    def check_price(self, value):
        if value <= 0:
            raise ValidationError("价格必须大于0")


class ConversationCreateSchema(Schema):
    product_id = fields.Int(required=False)
    wantbuy_id = fields.Int(required=False)
    peer_user_id = fields.Int(required=False)

    @validates("product_id")
    def _v(self, value):
        if value is None:
            raise ValidationError("请提供关联商品")


class MessageSendSchema(Schema):
    content = fields.Str(required=True, validate=lambda v: 1 <= len(v) <= 500)


class OrderCreateSchema(Schema):
    product_id = fields.Int(required=True)


class ReviewCreateSchema(Schema):
    target_user_id = fields.Int(required=True)
    score = fields.Int(required=True, validate=validate.Range(1, 5))
    content = fields.Str(load_default=None, allow_none=True, validate=lambda v: v is None or len(v) <= 300)


class WantBuyCreateSchema(Schema):
    title = fields.Str(required=True, validate=lambda v: 1 <= len(v) <= 50)
    price_min = fields.Decimal(required=True, places=2)
    price_max = fields.Decimal(required=True, places=2)
    condition = fields.Str(load_default=None, allow_none=True, validate=validate.OneOf(CONDITIONS))
    description = fields.Str(load_default=None, allow_none=True, validate=lambda v: v is None or len(v) <= 500)

    @validates("price_min")
    def _pmin(self, value):
        if value <= 0:
            raise ValidationError("预算下限必须大于0")

    @validates("price_max")
    def _pmax(self, value, **kw):
        if "price_min" in self.context:
            if value < self.context["price_min"]:
                raise ValidationError("预算上限不能小于下限")


class OfferCreateSchema(Schema):
    price = fields.Decimal(required=True, places=2)
    message = fields.Str(load_default=None, allow_none=True, validate=lambda v: v is None or len(v) <= 200)

    @validates("price")
    def _p(self, value):
        if value <= 0:
            raise ValidationError("报价必须大于0")


class DisputeCreateSchema(Schema):
    reason = fields.Str(required=True, validate=lambda v: 1 <= len(v) <= 500)
    evidence_files = fields.List(fields.Str(), load_default=None)


class RefundApplySchema(Schema):
    reason = fields.Str(required=True, validate=lambda v: 1 <= len(v) <= 300)


class RefundDecideSchema(Schema):
    approve = fields.Bool(required=True)
    reply = fields.Str(load_default=None, allow_none=True, validate=lambda v: v is None or len(v) <= 300)