"""b5 降级前置预检（R9/api-N3 + 用户裁定 2026-10-29 + 规范 v0.7.3 例外）。

``flask db downgrade`` 前运行（工作目录 ``campus_backend``，与 E1 脚本
同款 ``PYTHONPATH=.``, 不入包树）：

    PYTHONPATH=. .venv/bin/python scripts/b5_migration_precheck.py

三项保护计数（任一非零即拒绝降级，退出码 1）：

1. ``conversations.invalidated_at IS NOT NULL``（单向永久墓碑）；
2. ``conversations.history_audit_state = 'pending'``（只读待核会话——降级
   丢列后再 upgrade 会使 pending 会话回到可写，与裁定 2 相反）；
3. ``orders.snapshot_state = 'available'``（订单封面/快照引用，降级不自动
   删除封面、不回灌）。

三者全零仅允许**隔离空库结构回放**（旧代码不是安全回滚；生产回滚一律前
向修复或一致备份恢复）。与迁移脚本 ``downgrade`` 内的
``_assert_downgrade_allowed`` 是同一口径的双保险。
"""

import sys

from src.config import Config


def _guard_counts() -> dict[str, int]:
    """读取三项保护计数（凭据取自既有环境配置，不回显）。"""
    import sqlalchemy as sa

    engine = sa.create_engine(Config.SQLALCHEMY_DATABASE_URI)
    try:
        with engine.connect() as conn:
            inspector = sa.inspect(conn)
            existing = set(inspector.get_table_names())
            dialect = inspector.dialect.name

            def _quote(name: str) -> str:
                # 带连字符的表名按方言引用：MySQL 反引号，其余双引号
                return f"`{name}`" if dialect == "mysql" else f'"{name}"'

            def _count(table: str, where: str) -> int:
                full = f"{Config.DB_TABLE_PREFIX}{table}"
                if full not in existing:
                    return 0
                return int(
                    conn.execute(
                        sa.text(f"SELECT COUNT(*) FROM {_quote(full)} WHERE {where}")
                    ).scalar_one()
                )

            return {
                "invalidated_tombstones": _count(
                    "conversations", "invalidated_at IS NOT NULL"
                ),
                "pending_audits": _count(
                    "conversations", "history_audit_state = 'pending'"
                ),
                "available_snapshots": _count(
                    "orders", "snapshot_state = 'available'"
                ),
            }
    finally:
        engine.dispose()


def main() -> int:
    counts = _guard_counts()
    blocked = [f"{name}={value}" for name, value in counts.items() if value > 0]
    if blocked:
        print("降级预检：拒绝（任一保护计数非零即不可降级）", file=sys.stderr)
        for line in blocked:
            print(f"  - {line}", file=sys.stderr)
        print(
            "处置：先按 docs/ops/b5-unknown-台账.md 人工核验/审计（脚本退出码非零，"
            "迁移已中止）；不得自动删除封面或清墓碑。",
            file=sys.stderr,
        )
        return 1
    print("降级预检：通过（墓碑 / pending / available 全零；仅允许隔离空库结构回放）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
