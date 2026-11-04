"""b5 admin domain tables

Revision ID: d5f1a2b3c4e5
Revises: a3f8c2d91e47
Create Date: 2026-11-04 15:00:00.000000

管理域两表（admin_logs / order_covers）+ 各域新列：

- ``admin_logs``：管理操作日志（只增不改）；FK 约束名引
  ``FK_ADMIN_LOGS_OPERATOR`` 常量（模型与迁移建/删两处统一引用）。
- ``order_covers``：订单封面私有副本引用（1:1 主键挂订单）。
- ``users``：``token_version``（R5/B7 持久令牌版本，ban 自增/unban 不回退）、
  ``school_history_state``（never_approved/known/unknown）、
  ``last_approved_school_id``（撤销保留旧校，FK 引
  ``FK_USERS_LAST_APPROVED_SCHOOL``）。
- ``conversations``：``invalidated_at``（单向永久墓碑）、
  ``history_audit_state``（verified/pending，R8 裁定 2 pending 只读）。
- ``orders``：``snapshot_state/snapshot_title/snapshot_condition``（v2.3；
  旧单 unavailable/null，不回填现值）。
- ``images``：``preview_state``（unused/consumed/unknown；存量默认 unknown）。

**降级保护（用户裁定 2026-10-29 + 规范 v0.7.3 例外）**：downgrade 本体在
任何 DDL 之前预检——存在 ``invalidated_at`` 墓碑、``history_audit_state=
'pending'`` 会话或 ``snapshot_state='available'`` 快照任一（计数非零）即
拒绝降级；三者全零仅允许隔离空库结构回放（旧代码不是安全回滚）。与
``scripts/b5_migration_precheck.py`` 同一口径的双保险。
"""

from alembic import op
import sqlalchemy as sa

from src.model import (
    FK_ADMIN_LOGS_OPERATOR,
    FK_ORDER_COVERS_ORDER,
    FK_USERS_LAST_APPROVED_SCHOOL,
    prefix,
)

# revision identifiers, used by Alembic.
revision = 'd5f1a2b3c4e5'
down_revision = 'a3f8c2d91e47'
branch_labels = None
depends_on = None

_BIGINT_PK = sa.BigInteger().with_variant(sa.Integer(), 'sqlite')
_BIGINT_FK = sa.BigInteger().with_variant(sa.Integer(), 'sqlite')


def _quote_ident(dialect_name: str, name: str) -> str:
    """按方言引用带连字符的表名（``b5be-`` 前缀）。MySQL 用反引号，
    其余（SQLite 等）用双引号。"""
    if dialect_name == "mysql":
        return f"`{name}`"
    return f'"{name}"'


def _count_guard_rows(bind) -> tuple[int, int, int]:
    """三项降级保护计数（墓碑 / pending 会话 / available 快照）。

    显式接收 bind（测试可直连调用）；表尚不存在（极早期库）按 0 处理，
    保证空库可回放。
    """
    inspector = sa.inspect(bind)
    existing = set(inspector.get_table_names())
    dialect_name = inspector.dialect.name

    def _count(table: str, where: str) -> int:
        quoted = _quote_ident(dialect_name, prefix(table))
        if prefix(table) not in existing:
            return 0
        return int(
            bind.execute(
                sa.text(f"SELECT COUNT(*) FROM {quoted} WHERE {where}")
            ).scalar_one()
        )

    tombstones = _count("conversations", "invalidated_at IS NOT NULL")
    pending_audits = _count("conversations", "history_audit_state = 'pending'")
    available_snapshots = _count("orders", "snapshot_state = 'available'")
    return tombstones, pending_audits, available_snapshots


def _assert_downgrade_allowed(bind) -> None:
    """墓碑 / pending / available 任一非零即拒绝降级（不得自动删封面）。"""
    tombstones, pending_audits, available_snapshots = _count_guard_rows(bind)
    blocked = (
        tombstones > 0
        or pending_audits > 0
        or available_snapshots > 0
    )
    if blocked:
        raise RuntimeError(
            "降级被拒绝：存在会话墓碑（invalidated_at 非空）"
            f"{tombstones} 条、pending 会话（history_audit_state=pending）"
            f"{pending_audits} 条或 available 订单快照{available_snapshots} 条——"
            "任一非零即不可降级；请先按 docs/ops/b5-unknown-台账.md 审计处置"
            "（结构降级仅用于隔离空库，不是安全生产回滚）"
        )


def upgrade():
    # ---- 新列（全部带 server_default，存量行非空口径与模型 default 一致）----
    with op.batch_alter_table(prefix("users"), schema=None) as batch_op:
        batch_op.add_column(
            sa.Column('token_version', sa.Integer(), nullable=False, server_default='0')
        )
        batch_op.add_column(
            sa.Column(
                'school_history_state', sa.String(length=16), nullable=False,
                server_default='never_approved',
            )
        )
        batch_op.add_column(sa.Column('last_approved_school_id', _BIGINT_FK, nullable=True))
    # users.last_approved_school_id → schools.id：约束名经前缀参数化
    # （MySQL 8.0+ schema 级唯一），SQLite 批量模式随列内联由 batch 摘要处理
    op.create_foreign_key(
        FK_USERS_LAST_APPROVED_SCHOOL,
        source_table=prefix("users"),
        referent_table=prefix("schools"),
        local_cols=['last_approved_school_id'],
        remote_cols=['id'],
    )
    with op.batch_alter_table(prefix("conversations"), schema=None) as batch_op:
        batch_op.add_column(sa.Column('invalidated_at', sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(
            sa.Column(
                'history_audit_state', sa.String(length=16), nullable=False,
                server_default='verified',
            )
        )
    with op.batch_alter_table(prefix("orders"), schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                'snapshot_state', sa.String(length=16), nullable=False,
                server_default='unavailable',
            )
        )
        batch_op.add_column(sa.Column('snapshot_title', sa.String(length=50), nullable=True))
        batch_op.add_column(sa.Column('snapshot_condition', sa.String(length=16), nullable=True))
    with op.batch_alter_table(prefix("images"), schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                'preview_state', sa.String(length=16), nullable=False,
                server_default='unknown',
            )
        )

    # ---- admin_logs：只增不改日志表 ----
    op.create_table(
        prefix("admin_logs"),
        sa.Column('id', _BIGINT_PK, autoincrement=True, nullable=False),
        sa.Column('operator_id', _BIGINT_FK, nullable=False),
        sa.Column('target_type', sa.String(length=16), nullable=False),
        sa.Column('target_id', _BIGINT_PK, nullable=False),
        sa.Column('target_label', sa.String(length=160), nullable=False),
        sa.Column('action', sa.String(length=32), nullable=False),
        sa.Column('reason', sa.String(length=200), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['operator_id'], [prefix("users.id")], name=FK_ADMIN_LOGS_OPERATOR),
        sa.PrimaryKeyConstraint('id'),
    )
    with op.batch_alter_table(prefix("admin_logs"), schema=None) as batch_op:
        batch_op.create_index('idx_logs_target', ['target_type', 'target_id'], unique=False)
        batch_op.create_index('idx_logs_created', ['created_at'], unique=False)

    # ---- order_covers：订单封面私有副本引用（1:1 主键挂订单）----
    op.create_table(
        prefix("order_covers"),
        sa.Column('order_id', _BIGINT_PK, autoincrement=False, nullable=False),
        sa.Column('storage_key', sa.String(length=255), nullable=False),
        sa.Column('mime', sa.String(length=64), nullable=False),
        sa.Column('size_bytes', sa.BigInteger(), nullable=False),
        sa.Column('sha256', sa.String(length=64), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['order_id'], [prefix("orders.id")], name=FK_ORDER_COVERS_ORDER),
        sa.PrimaryKeyConstraint('order_id'),
    )
    with op.batch_alter_table(prefix("order_covers"), schema=None) as batch_op:
        batch_op.create_unique_constraint('uk_order_cover_storage', ['storage_key'])


def downgrade():
    # 先预检（墓碑 / pending / available 任一非零即拒绝），再按 FK 逆序回滚
    _assert_downgrade_allowed(op.get_bind())
    op.drop_table(prefix("order_covers"))
    op.drop_table(prefix("admin_logs"))
    op.drop_constraint(
        FK_USERS_LAST_APPROVED_SCHOOL, table_name=prefix("users"), type_='foreignkey'
    )
    with op.batch_alter_table(prefix("users"), schema=None) as batch_op:
        batch_op.drop_column('last_approved_school_id')
        batch_op.drop_column('school_history_state')
        batch_op.drop_column('token_version')
    with op.batch_alter_table(prefix("conversations"), schema=None) as batch_op:
        batch_op.drop_column('history_audit_state')
        batch_op.drop_column('invalidated_at')
    with op.batch_alter_table(prefix("orders"), schema=None) as batch_op:
        batch_op.drop_column('snapshot_condition')
        batch_op.drop_column('snapshot_title')
        batch_op.drop_column('snapshot_state')
    with op.batch_alter_table(prefix("images"), schema=None) as batch_op:
        batch_op.drop_column('preview_state')
