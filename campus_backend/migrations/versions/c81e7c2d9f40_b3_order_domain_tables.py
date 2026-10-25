"""b3 order domain tables

Revision ID: c81e7c2d9f40
Revises: 0ba95ef975bf
Create Date: 2026-10-24 17:30:00.000000

交易域四表（orders / order_status_logs / payments / reviews）+ 索引。

- 表名经 ``src.model.prefix()`` 统一包裹（随 ``DB_TABLE_PREFIX`` 变化，
  与同库并存的主仓/其他 worktree 互不撞名）。
- 显式命名 FK 约束名同样经前缀参数化（MySQL 8.0+ 约束名 schema 内唯一，
  重复报错 1826）：模型与迁移脚本统一引用 ``src.model`` 的 FK_* 常量，
  单一来源。索引名/唯一约束名仅表内唯一，保持裸名。
- 本批新表只引用 b1/b2 旧表（users / schools / products），无成环 FK，
  全部约束随 CREATE TABLE 内联创建；downgrade 按依赖逆序 DROP
  （约束随表消失）。payments.order_id / reviews.order_id 的 1:1 / 一单一评
  唯一约束为命名 UniqueConstraint（uk_order_id / uk_order），表内唯一
  保持裸名。
"""

from alembic import op
import sqlalchemy as sa

from src.model import (
    FK_ORDERS_BUYER,
    FK_ORDERS_PRODUCT,
    FK_ORDERS_SCHOOL,
    FK_ORDERS_SELLER,
    FK_ORDER_STATUS_LOGS_OPERATOR,
    FK_ORDER_STATUS_LOGS_ORDER,
    FK_PAYMENTS_ORDER,
    FK_REVIEWS_ORDER,
    FK_REVIEWS_PRODUCT,
    FK_REVIEWS_REVIEWEE,
    FK_REVIEWS_REVIEWER,
    prefix,
)

# revision identifiers, used by Alembic.
revision = 'c81e7c2d9f40'
down_revision = '0ba95ef975bf'
branch_labels = None
depends_on = None

_BIGINT_PK = sa.BigInteger().with_variant(sa.Integer(), 'sqlite')


def upgrade():
    op.create_table(
        prefix("orders"),
        sa.Column('id', _BIGINT_PK, autoincrement=True, nullable=False),
        sa.Column('order_no', sa.String(length=32), nullable=False),
        sa.Column('product_id', _BIGINT_PK, nullable=False),
        sa.Column('seller_id', _BIGINT_PK, nullable=False),
        sa.Column('buyer_id', _BIGINT_PK, nullable=False),
        sa.Column('school_id', _BIGINT_PK, nullable=False),
        sa.Column('amount', sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column('status', sa.String(length=16), nullable=False),
        sa.Column('deal_place', sa.String(length=50), nullable=True),
        sa.Column('buyer_remark', sa.String(length=200), nullable=True),
        sa.Column('paid_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['product_id'], [prefix("products.id")], name=FK_ORDERS_PRODUCT),
        sa.ForeignKeyConstraint(['seller_id'], [prefix("users.id")], name=FK_ORDERS_SELLER),
        sa.ForeignKeyConstraint(['buyer_id'], [prefix("users.id")], name=FK_ORDERS_BUYER),
        sa.ForeignKeyConstraint(['school_id'], [prefix("schools.id")], name=FK_ORDERS_SCHOOL),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('order_no', name='uk_order_no'),
    )
    with op.batch_alter_table(prefix("orders"), schema=None) as batch_op:
        batch_op.create_index('idx_order_buyer_status', ['buyer_id', 'status'], unique=False)
        batch_op.create_index('idx_order_seller_status', ['seller_id', 'status'], unique=False)
        batch_op.create_index('idx_order_school_created', ['school_id', 'created_at'], unique=False)
    op.create_table(
        prefix("order_status_logs"),
        sa.Column('id', _BIGINT_PK, autoincrement=True, nullable=False),
        sa.Column('order_id', _BIGINT_PK, nullable=False),
        sa.Column('from_status', sa.String(length=16), nullable=True),
        sa.Column('to_status', sa.String(length=16), nullable=False),
        sa.Column('operator_id', _BIGINT_PK, nullable=False),
        sa.Column('note', sa.String(length=255), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['order_id'], [prefix("orders.id")], name=FK_ORDER_STATUS_LOGS_ORDER),
        sa.ForeignKeyConstraint(['operator_id'], [prefix("users.id")], name=FK_ORDER_STATUS_LOGS_OPERATOR),
        sa.PrimaryKeyConstraint('id'),
    )
    with op.batch_alter_table(prefix("order_status_logs"), schema=None) as batch_op:
        batch_op.create_index('idx_order', ['order_id'], unique=False)
    op.create_table(
        prefix("payments"),
        sa.Column('id', _BIGINT_PK, autoincrement=True, nullable=False),
        sa.Column('order_id', _BIGINT_PK, nullable=False),
        sa.Column('channel', sa.String(length=16), nullable=False),
        sa.Column('status', sa.String(length=16), nullable=False),
        sa.Column('transaction_no', sa.String(length=32), nullable=False),
        sa.Column('paid_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['order_id'], [prefix("orders.id")], name=FK_PAYMENTS_ORDER),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('order_id', name='uk_order_id'),
    )
    op.create_table(
        prefix("reviews"),
        sa.Column('id', _BIGINT_PK, autoincrement=True, nullable=False),
        sa.Column('order_id', _BIGINT_PK, nullable=False),
        sa.Column('product_id', _BIGINT_PK, nullable=True),
        sa.Column('reviewer_id', _BIGINT_PK, nullable=False),
        sa.Column('reviewee_id', _BIGINT_PK, nullable=False),
        sa.Column('rating', sa.SmallInteger(), nullable=False),
        sa.Column('content', sa.String(length=500), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['order_id'], [prefix("orders.id")], name=FK_REVIEWS_ORDER),
        sa.ForeignKeyConstraint(['product_id'], [prefix("products.id")], name=FK_REVIEWS_PRODUCT),
        sa.ForeignKeyConstraint(['reviewer_id'], [prefix("users.id")], name=FK_REVIEWS_REVIEWER),
        sa.ForeignKeyConstraint(['reviewee_id'], [prefix("users.id")], name=FK_REVIEWS_REVIEWEE),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('order_id', name='uk_order'),
    )
    with op.batch_alter_table(prefix("reviews"), schema=None) as batch_op:
        batch_op.create_index('idx_reviewee', ['reviewee_id'], unique=False)


def downgrade():
    # 依赖逆序 DROP；FK 约束随表消失，无需显式 drop_constraint（无成环）。
    # 复合索引（idx_order_buyer_status / idx_order_seller_status / idx_order_school_created /
    # idx_order / idx_reviewee）首列均兼作 FK 列索引，按 b1 教训（MySQL 1553）
    # **不可先删**——约束随表删、索引随表删。
    op.drop_table(prefix("reviews"))
    op.drop_table(prefix("payments"))
    op.drop_table(prefix("order_status_logs"))
    op.drop_table(prefix("orders"))
