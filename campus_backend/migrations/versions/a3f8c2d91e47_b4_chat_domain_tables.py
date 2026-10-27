"""b4 chat domain tables

Revision ID: a3f8c2d91e47
Revises: c81e7c2d9f40
Create Date: 2026-10-26 20:30:00.000000

聊天域两表（conversations / chat_messages）+ 索引。

- 表名经 ``src.model.prefix()`` 统一包裹（随 ``DB_TABLE_PREFIX`` 变化，
  与同库并存的主仓/其他 worktree 互不撞名）。
- 显式命名 FK 约束名同样经前缀参数化（MySQL 8.0+ 约束名 schema 内唯一，
  重复报错 1826）：模型与迁移脚本统一引用 ``src.model`` 的 FK_* 常量，
  单一来源。索引名/唯一约束名仅表内唯一，保持裸名。
- conversations.last_message_id → chat_messages.id 与
  chat_messages.conversation_id → conversations.id **成环**：先建
  conversations（last_message_id 仅列、不带 FK），再建 chat_messages
  （conversation FK 随 CREATE TABLE 内联），最后手工
  ``create_foreign_key``（use_alter 的迁移等价，b1 教训）。
- downgrade：先 ``drop_constraint`` 摘成环 FK，再按依赖逆序 DROP 两表
  （复合索引 idx_conversation_created / idx_user_a / idx_user_b 首列均
  兼作 FK 列索引，按 MySQL 1553 教训**不可先删**——约束随表删、索引随表删）。
"""

from alembic import op
import sqlalchemy as sa

from src.model import (
    FK_CHAT_MESSAGES_CONVERSATION,
    FK_CHAT_MESSAGES_RECEIVER,
    FK_CHAT_MESSAGES_SENDER,
    FK_CONVERSATIONS_LAST_MESSAGE,
    FK_CONVERSATIONS_SCHOOL,
    FK_CONVERSATIONS_USER_A,
    FK_CONVERSATIONS_USER_B,
    prefix,
)

# revision identifiers, used by Alembic.
revision = 'a3f8c2d91e47'
down_revision = 'c81e7c2d9f40'
branch_labels = None
depends_on = None

_BIGINT_PK = sa.BigInteger().with_variant(sa.Integer(), 'sqlite')


def upgrade():
    # conversations：user_a/user_b 规范化唯一（uk_user_pair），school_id 冗余
    # 隔离列；last_message_id 此阶段仅建列（成环 FK 后置）
    op.create_table(
        prefix("conversations"),
        sa.Column('id', _BIGINT_PK, autoincrement=True, nullable=False),
        sa.Column('user_a_id', _BIGINT_PK, nullable=False),
        sa.Column('user_b_id', _BIGINT_PK, nullable=False),
        sa.Column('school_id', _BIGINT_PK, nullable=False),
        sa.Column('last_message_id', _BIGINT_PK, nullable=True),
        sa.Column('last_message_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['user_a_id'], [prefix("users.id")], name=FK_CONVERSATIONS_USER_A),
        sa.ForeignKeyConstraint(['user_b_id'], [prefix("users.id")], name=FK_CONVERSATIONS_USER_B),
        sa.ForeignKeyConstraint(['school_id'], [prefix("schools.id")], name=FK_CONVERSATIONS_SCHOOL),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_a_id', 'user_b_id', name='uk_user_pair'),
    )
    with op.batch_alter_table(prefix("conversations"), schema=None) as batch_op:
        batch_op.create_index('idx_user_a', ['user_a_id'], unique=False)
        batch_op.create_index('idx_user_b', ['user_b_id'], unique=False)
    # chat_messages：conversation FK 随表内联；content 图片态存 image_id 十进制串
    op.create_table(
        prefix("chat_messages"),
        sa.Column('id', _BIGINT_PK, autoincrement=True, nullable=False),
        sa.Column('conversation_id', _BIGINT_PK, nullable=False),
        sa.Column('sender_id', _BIGINT_PK, nullable=False),
        sa.Column('receiver_id', _BIGINT_PK, nullable=False),
        sa.Column('content_type', sa.String(length=16), nullable=False),
        sa.Column('content', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('read_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ['conversation_id'], [prefix("conversations.id")],
            name=FK_CHAT_MESSAGES_CONVERSATION,
        ),
        sa.ForeignKeyConstraint(['sender_id'], [prefix("users.id")], name=FK_CHAT_MESSAGES_SENDER),
        sa.ForeignKeyConstraint(['receiver_id'], [prefix("users.id")], name=FK_CHAT_MESSAGES_RECEIVER),
        sa.PrimaryKeyConstraint('id'),
    )
    with op.batch_alter_table(prefix("chat_messages"), schema=None) as batch_op:
        batch_op.create_index(
            'idx_conversation_created', ['conversation_id', 'created_at'], unique=False
        )
    # 成环 FK 后置：conversations.last_message_id → chat_messages.id
    op.create_foreign_key(
        FK_CONVERSATIONS_LAST_MESSAGE,
        source_table=prefix("conversations"),
        referent_table=prefix("chat_messages"),
        local_cols=['last_message_id'],
        remote_cols=['id'],
    )


def downgrade():
    # 先摘成环 FK（drop_constraint），再依赖逆序 DROP 两表；
    # 其余 FK 约束随表消失，索引随表删（MySQL 1553 教训，不显式先删）。
    op.drop_constraint(
        FK_CONVERSATIONS_LAST_MESSAGE, table_name=prefix("conversations"), type_='foreignkey'
    )
    op.drop_table(prefix("chat_messages"))
    op.drop_table(prefix("conversations"))
