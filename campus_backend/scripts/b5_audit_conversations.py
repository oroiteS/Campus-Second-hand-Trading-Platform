"""b5 会话历史审计受控离线脚本（P2 修订 :40/:42/:43 + 白名单 L490）。

**运行前提（卡 :40，不满足即停止——脚本不核运行前提之外的事实）**：
唯一应用已停服排空（全部请求/后台线程/在途事务/SID），无其他应用实例、
未协调写者或遗留任务；单机同一 ``UPLOAD_DIR``、文件系统锁语义、所有写
者遵约。跨机/多写者场景文件锁不成立，本脚本不把文件锁声称为多机锁。

用法（工作目录 ``campus_backend``；与既有脚本同款 ``PYTHONPATH=.``）::

    OPENPYXL_DEFUSEDXML=True PYTHONPATH=. .venv/bin/python \
        scripts/b5_audit_conversations.py \
        --operator <操作者标识> --evidence <审计证据目录> --reason <理由>

``OPENPYXL_DEFUSEDXML=True`` 是**启动前提**（独审 S4）：维护工厂调用
xlsx guard（app.py ``initialize_import_runtime``），该变量非字面
``"True"`` 即 fail-closed 拒启动；本树 ``.env`` 未含该变量，**必须
显式前缀传入**，缺省拒绝启动属正确行为（解析安全基线不得省略）。

流程（卡 :40/:42/:43）：

1. **取锁**：对应用单实例守卫使用的**同一规范路径、同一锁文件**
   （``UPLOAD_DIR/.single-instance.lock``）经守卫唯一接口
   ``acquire_single_instance_lock`` 取得非阻塞系统独占锁——取锁失败即
   停止（退出码 1）；**不替换锁文件、不绕过守卫**；持锁直到 DB 事务
   结束、审计落点写入及脚本退出（进程退出 OS 回收，lease 无主动释放）。
2. **维护工厂**：``create_maintenance_app(lease)`` 经守卫验证后复用本
   进程 lease（不对同一锁文件另开 FD 取锁）；维护模式不接流、不启动
   任何后台任务、禁 fork/reloader。
3. **审计事务**：审计 ``history_audit_state='pending'`` 且无墓碑会话——
   **先锁相关用户行（id 升序逐主键 FOR UPDATE）→ 按会话 id 升序逐主键
   当前读并锁会话 → 锁后重新验证关系/证据/状态/墓碑**；判定：

   - 审计对象 = 曾经 approved 的用户（``auth_applications`` 有 approved
     行）；无 approved 行的一方不参与迁校判定（``never_approved`` 不产
     出 pending——R9/be-6）；双方均无 approved 行属前置破坏，fail-closed
     停机；
   - 仅能证明无迁校（审计对象全部 ``known`` 且 ``last_approved_school_id``
     等于会话 ``school_id``）→ ``pending → verified``；
   - 发现迁校（``last_approved_school_id`` ≠ 会话校）→ **同事务写永久
     墓碑**（``invalidated_at``；state 不动——四态派生 invalidated 优先，
     不清旧墓碑）并审计；
   - 证据缺失（``unknown``：有 approved 历史但 ``last_approved_school_id``
     为空）→ 不能证明无迁校 → manual_review 候选；
   - **混合场景优先级聚合**（tombstone > manual_review > verified；
     卡 :42 未裁决混合场景，本实现显式选择并声明待独审确认）：任一
     参与方确凿迁校 → 整会话 tombstone 同事务写永久墓碑（会话失效是
     双方共同事实，与既有 approve 异校分支「任一方异校即全部既有会话
     墓碑」同向）；否则任一 unknown → manual_review 不写状态（不猜测
     修复），其证据项仍完整在册兜底人工复核；
   - 数据矛盾（曾 approved 行存在但 ``school_history_state='never_approved'``、
     ``school_id`` 与 ``last_approved_school_id`` 组合不可能、锁后状态
     漂移、双方均无 approved 行）一律 ``RuntimeError`` fail-closed 停机。

4. **证据落盘**：证据/操作者/时间/原值/新值/理由/备份写 ``--evidence``
   目录（``audit-records.jsonl`` + ``summary.json``；备份为会话行与双方
   用户行的非敏感字段快照——不含 password_hash/email/student_no/消息内
   容）；凭据与敏感值不打印到 stdout/stderr。
5. **失败语义（卡 :43）**：任何失败/中断/commit 结果未知 → **禁止自动
   重试、禁止放流、保持关流、停并上报**（退出码非 0）；单事务整体
   commit——任何会话失败全部回滚、零部分写入。

退出码：0 成功；1 取锁失败/工厂拒绝启动（保持关流）；2 审计事务失败或
证据落盘失败（可能已提交——须核查权威 DB 后人工处置）。
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

# 审计记录/备份落盘的字段白名单（非敏感面：不含 password_hash/email/
# student_no/phone/消息内容；仅审计判定所需状态与归属字段）。
_CONVERSATION_BACKUP_FIELDS = (
    "id",
    "user_a_id",
    "user_b_id",
    "school_id",
    "history_audit_state",
    "invalidated_at",
    "last_message_id",
    "created_at",
)
_USER_BACKUP_FIELDS = (
    "id",
    "school_id",
    "campus_id",
    "auth_status",
    "status",
    "role",
    "school_history_state",
    "last_approved_school_id",
)


class AuditIntegrityError(RuntimeError):
    """锁后复核/证据矛盾——fail-closed 停机（禁止猜测修复）。"""


# verdict 优先级（独审 S1）：聚合判定取整会话最高——确凿迁校证据压过
# 证据缺失，证据缺失压过无迁校证明；与 docstring「混合场景优先级聚合」
# 同源，改动须两处同步并重新声明待独审确认。
_VERDICT_PRIORITY = {"verified": 0, "manual_review": 1, "tombstone": 2}


def _snapshot(obj, fields) -> dict:
    """ORM 行非敏感字段快照（datetime → ISO 8601；供审计备份落盘）。"""
    data = {}
    for name in fields:
        value = getattr(obj, name, None)
        if isinstance(value, datetime):
            value = value.isoformat()
        data[name] = value
    return data


def run_audit(*, operator: str, evidence_dir: str | Path, reason: str) -> dict:
    """审计核心（须在维护工厂 app context 内调用；单实例锁由调用方持有）。

    单事务：全部候选会话一次 commit——任何失败整体回滚零部分写入。
    成功后写审计证据文件（commit 后落盘；落盘失败如实上报，绝不掩盖
    「已提交但证据缺失」状态）。返回摘要 dict。
    """
    from src.model import AuthApplication, Conversation, User, cst_now, db

    evidence_dir = Path(evidence_dir)
    evidence_dir.mkdir(parents=True, exist_ok=True)
    now_label = datetime.now(UTC).isoformat()

    # ---- 无锁提示读：pending 且无墓碑的候选（id 升序） ----
    pending_ids = list(
        db.session.execute(
            db.select(Conversation.id)
            .where(
                Conversation.history_audit_state == "pending",
                Conversation.invalidated_at.is_(None),
            )
            .order_by(Conversation.id)
        ).scalars()
    )
    records: list[dict] = []
    if pending_ids:
        pairs = db.session.execute(
            db.select(Conversation.user_a_id, Conversation.user_b_id).where(
                Conversation.id.in_(pending_ids)
            )
        ).all()
        user_ids = sorted({uid for pair in pairs for uid in pair})
        # ---- ① 先锁相关用户行（id 升序逐主键 FOR UPDATE 当前读） ----
        for uid in user_ids:
            db.session.execute(
                db.select(User.id).where(User.id == uid).with_for_update()
            )
        # ---- ② 会话 id 升序逐主键当前读并锁会话 + 锁后复核 ----
        for cid in pending_ids:
            conv = db.session.execute(
                db.select(Conversation)
                .where(Conversation.id == cid)
                .with_for_update()
            ).scalar_one()
            if (
                conv is None
                or conv.history_audit_state != "pending"
                or conv.invalidated_at is not None
            ):
                raise AuditIntegrityError(
                    f"会话 {cid} 锁后状态漂移（非 pending 或已有墓碑）"
                    "——fail-closed 停机，禁止猜测修复"
                )
            ua = db.session.execute(
                db.select(User)
                .where(User.id == conv.user_a_id)
                .with_for_update()
            ).scalar_one()
            ub = db.session.execute(
                db.select(User)
                .where(User.id == conv.user_b_id)
                .with_for_update()
            ).scalar_one()
            if ua is None or ub is None:
                raise AuditIntegrityError(
                    f"会话 {cid} 锁后任一方用户不存在——关系破坏，停机"
                )
            # ---- 审计对象：曾经 approved（有 approved 行）的用户 ----
            approved_user_ids = set(
                db.session.execute(
                    db.select(AuthApplication.user_id).where(
                        AuthApplication.user_id.in_([ua.id, ub.id]),
                        AuthApplication.status == "approved",
                    )
                ).scalars()
            )
            if not approved_user_ids:
                raise AuditIntegrityError(
                    f"会话 {cid} 双方均无 approved 行——pending 不应由"
                    "无 approved 用户产出（R9/be-6 前置破坏），停机"
                )
            conv_backup = _snapshot(conv, _CONVERSATION_BACKUP_FIELDS)
            users_backup = {
                str(u.id): _snapshot(u, _USER_BACKUP_FIELDS) for u in (ua, ub)
            }
            before = {
                "history_audit_state": conv.history_audit_state,
                "invalidated_at": (
                    conv.invalidated_at.isoformat()
                    if conv.invalidated_at is not None
                    else None
                ),
            }
            verdict = "verified"
            evidence_items: list[dict] = []
            for user in (ua, ub):
                if user.id not in approved_user_ids:
                    continue  # 非 audit 对象（never_approved/从未 approved）
                item = {
                    "user_id": user.id,
                    "school_history_state": user.school_history_state,
                    "school_id": user.school_id,
                    "last_approved_school_id": user.last_approved_school_id,
                    "conversation_school_id": conv.school_id,
                }
                if user.school_history_state == "never_approved":
                    raise AuditIntegrityError(
                        f"会话 {cid} 用户 {user.id} 有 approved 行但"
                        "school_history_state=never_approved——状态矛盾，停机"
                    )
                if user.school_history_state == "unknown":
                    # 有 approved 历史但证据缺失：不能证明无迁校 → 人工核候选
                    branch = "manual_review"
                    item["finding"] = "证据缺失（unknown）——保持 pending 人工核"
                elif user.last_approved_school_id == conv.school_id:
                    if user.school_id not in (None, conv.school_id):
                        raise AuditIntegrityError(
                            f"会话 {cid} 用户 {user.id} school_id="
                            f"{user.school_id} 与 last_approved_school_id="
                            f"{user.last_approved_school_id} 组合矛盾"
                            "（approve 同步语义破坏），停机"
                        )
                    branch = "verified"
                    item["finding"] = "无迁校证据（最近认证校=会话校）"
                else:
                    branch = "tombstone"
                    item["finding"] = "迁校证据（最近认证校≠会话校）"
                if _VERDICT_PRIORITY[branch] > _VERDICT_PRIORITY[verdict]:
                    verdict = branch  # 优先级聚合，不顺序覆盖（S1）
                evidence_items.append(item)
            after = dict(before)
            if verdict == "verified":
                conv.history_audit_state = "verified"
                after["history_audit_state"] = "verified"
            elif verdict == "tombstone":
                conv.invalidated_at = cst_now()  # 同事务永久墓碑；state 不动
                after["invalidated_at"] = conv.invalidated_at.isoformat()
            # manual_review：数据零变化（保持 pending，不猜修复）
            records.append(
                {
                    "conversation_id": conv.id,
                    "verdict": verdict,
                    "operator": operator,
                    "reason": reason,
                    "audited_at": now_label,
                    "before": before,
                    "after": after,
                    "evidence": evidence_items,
                    "backup": {"conversation": conv_backup, "users": users_backup},
                }
            )
        # ---- 单事务整体 commit（任何异常向上抛 → CLI 层 rollback） ----
        db.session.commit()

    # ---- 证据落盘（commit 后；落盘失败如实上报为「已提交但证据缺失」） ----
    summary = {
        "audited_at": now_label,
        "operator": operator,
        "reason": reason,
        "scanned": len(records),
        "verified": sum(1 for r in records if r["verdict"] == "verified"),
        "tombstone": sum(1 for r in records if r["verdict"] == "tombstone"),
        "manual_review": sum(1 for r in records if r["verdict"] == "manual_review"),
        "pending_candidates": len(pending_ids),
    }
    try:
        if records:
            with (evidence_dir / "audit-records.jsonl").open(
                "w", encoding="utf-8"
            ) as fh:
                for record in records:
                    fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        (evidence_dir / "summary.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    except OSError as exc:
        raise AuditIntegrityError(
            f"审计已提交但证据落盘失败（{exc}）——须核查权威 DB 与事务"
            "结果后人工处置，禁止自动重试"
        ) from exc
    return summary


def main(argv: list[str] | None = None) -> int:
    """CLI 入口：取锁 → 维护工厂 → 审计 → 证据落盘（全程 fail-closed）。"""
    parser = argparse.ArgumentParser(
        description="b5 会话历史审计受控离线脚本（停服排空后运行）"
    )
    parser.add_argument("--operator", required=True, help="操作者标识（落盘审计）")
    parser.add_argument("--evidence", required=True, help="审计证据目录")
    parser.add_argument("--reason", required=True, help="本次审计理由（落盘审计）")
    args = parser.parse_args(argv)

    from src.common.file_coordination import acquire_single_instance_lock
    from src.config import get_config_class

    # ---- ① 同一规范路径、同一锁文件的非阻塞排他锁（失败即停止） ----
    upload_dir = get_config_class().UPLOAD_DIR
    try:
        lease = acquire_single_instance_lock(upload_dir)
    except RuntimeError as exc:
        print(
            f"[停机] 取锁失败（锁被占用即停止；不替换锁文件、不绕过守卫、"
            f"禁止自动重试）: {exc}",
            file=sys.stderr,
        )
        return 1
    print(f"[锁] 已取得单实例锁 {lease.canonical_lock_path}（持至脚本退出）")

    # ---- ② 维护工厂：复用本进程 lease（不自锁、不接流、零后台） ----
    from src.app import create_maintenance_app

    try:
        app = create_maintenance_app(lease)
    except RuntimeError as exc:
        print(
            f"[停机] 维护工厂拒绝启动（fail-closed，保持关流）: {exc}",
            file=sys.stderr,
        )
        return 1

    # ---- ③ 审计事务 + 证据落盘（失败禁止自动重试/放流，停并上报） ----
    from src.model import db

    try:
        with app.app_context():
            summary = run_audit(
                operator=args.operator,
                evidence_dir=args.evidence,
                reason=args.reason,
            )
    except Exception as exc:  # noqa: BLE001 - 任何失败均停机上报（fail-closed）
        try:
            db.session.rollback()
        except Exception:  # noqa: BLE001 - rollback 失败不掩盖原始错误
            print("[警告] rollback 亦失败——连接/事务状态未知", file=sys.stderr)
        print(
            "[停机] 审计失败（禁止自动重试、禁止放流、保持关流；"
            "须核查权威 DB、事务结果及审计/备份后再决定处置）: "
            f"{type(exc).__name__}: {exc}",
            file=sys.stderr,
        )
        return 2
    print(
        "[完成] 扫描 {scanned}（verified={verified} tombstone={tombstone} "
        "manual_review={manual_review}）；证据已落盘 {evidence}".format(
            evidence=args.evidence, **summary
        )
    )
    print("[退出] 释放锁（进程退出回收）；锁未释放前不得启动应用")
    return 0


if __name__ == "__main__":
    sys.exit(main())
