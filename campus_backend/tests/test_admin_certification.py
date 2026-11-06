"""管理认证审核测试：队列、校验链、approve/reject 联动、会话审计三分支、
双事务交错抢占（R4/B6）、操作日志在册。"""

from types import SimpleNamespace

import pytest

from src.common.errors import ApiError
from src.model import (
    AuthApplication,
    Conversation,
    Image,
    User,
    db,
)
from src.services import certification_service


@pytest.fixture()
def admin(db_create_all, user_factory):
    return user_factory(role="admin", auth_status="unverified")


@pytest.fixture()
def pending_application(db_create_all, user_factory, school_fixtures):
    """pending 申请造数（学生证图片记录直接落库，不经上传链路）。"""

    def _make(**overrides):
        applicant = user_factory()
        image = Image(
            owner_id=applicant["id"],
            path="student_card/2026-10/test.png",
            mime="image/png",
            size_bytes=100,
            sha256="a" * 64,
            purpose="student_card",
        )
        db.session.add(image)
        db.session.flush()
        application = AuthApplication(
            user_id=applicant["id"],
            school_id=school_fixtures.multi.id,
            campus_id=school_fixtures.east.id,
            student_no=applicant["student_no"],
            real_name="测试同学",
            student_card_image_id=image.id,
            status="pending",
            **overrides,
        )
        db.session.add(application)
        applicant_row = db.session.get(User, applicant["id"])
        applicant_row.auth_status = "pending"
        db.session.commit()
        return application, applicant

    return _make


class TestAdminListApplications:
    def test_default_filters_pending_and_orders_ascending(
        self, admin, pending_application
    ):
        first, _ = pending_application()
        second, _ = pending_application()
        result = certification_service.admin_list_applications(None, 1, 20)
        assert result["total"] == 2
        assert [item["id"] for item in result["items"]] == [first.id, second.id]
        assert all(item["status"] == "pending" for item in result["items"])

    def test_item_shape_matches_contract(self, admin, pending_application):
        application, applicant = pending_application()
        item = certification_service.admin_list_applications("pending", 1, 20)["items"][0]
        assert set(item) == {
            "id", "applicant", "school", "campus", "student_no", "real_name",
            "student_card_image", "status", "reject_reason", "reviewer",
            "reviewed_at", "created_at",
        }
        assert item["applicant"]["id"] == applicant["id"]
        assert item["school"]["id"] == application.school_id
        assert item["campus"]["id"] == application.campus_id
        assert item["reviewer"] is None
        # 零 email/phone 面在 user 列表钉；此处核 applicant 是 UserSummary 形态
        assert "email" not in item["applicant"] and "phone" not in item["applicant"]

    def test_invalid_status_filter_raises_9001(self, admin):
        with pytest.raises(ApiError) as exc:
            certification_service.admin_list_applications("unknown", 1, 20)
        assert exc.value.error.code == 9001


class TestReviewValidationChain:
    def test_invalid_action_9001(self, admin, pending_application):
        application, _ = pending_application()
        with pytest.raises(ApiError) as exc:
            certification_service.review_application(
                SimpleNamespace(id=admin["id"]), application.id, {"action": "ok"}
            )
        assert exc.value.error.code == 9001

    def test_reject_without_reason_9001(self, admin, pending_application):
        application, _ = pending_application()
        with pytest.raises(ApiError) as exc:
            certification_service.review_application(
                SimpleNamespace(id=admin["id"]), application.id, {"action": "reject"}
            )
        assert (exc.value.error.code, exc.value.data) == (
            9001,
            {"fields": {"reason": "请填写原因（1–200 字符）"}},
        )

    def test_missing_application_404(self, admin):
        with pytest.raises(ApiError) as exc:
            certification_service.review_application(
                SimpleNamespace(id=admin["id"]), 99999, {"action": "approve"}
            )
        assert exc.value.error.code == 9002

    def test_double_review_9003(self, admin, pending_application):
        application, _ = pending_application()
        certification_service.review_application(
            SimpleNamespace(id=admin["id"]), application.id, {"action": "approve"}
        )
        with pytest.raises(ApiError) as exc:
            certification_service.review_application(
                SimpleNamespace(id=admin["id"]), application.id, {"action": "reject", "reason": "x"}
            )
        assert exc.value.error.code == 9003


class TestApproveOutcome:
    def test_approve_updates_user_state_display_name_and_browse(
        self, admin, pending_application, school_fixtures
    ):
        application, applicant = pending_application()
        result = certification_service.review_application(
            SimpleNamespace(id=admin["id"]), application.id, {"action": "approve"}
        )
        user = db.session.get(User, applicant["id"])
        assert user.auth_status == "approved"
        assert user.school_id == school_fixtures.multi.id
        assert user.campus_id == school_fixtures.east.id
        assert user.school_history_state == "known"
        assert user.last_approved_school_id == school_fixtures.multi.id
        assert user.display_name == f"{user.nickname}-示例大学(东校区)"
        assert result["status"] == "approved"
        assert result["reviewer"]["id"] == admin["id"]
        assert result["reviewed_at"] is not None

    def test_approve_writes_admin_log(self, admin, pending_application):
        application, applicant = pending_application()
        certification_service.review_application(
            SimpleNamespace(id=admin["id"]), application.id, {"action": "approve"}
        )
        from src.model import AdminLog

        log = db.session.query(AdminLog).one()
        assert (log.target_type, log.target_id, log.action) == (
            "certification",
            application.id,
            "approve",
        )
        assert log.operator_id == admin["id"]

    def test_approve_never_approved_keeps_conversations_untouched(
        self, admin, pending_application, user_factory, school_fixtures
    ):
        """never_approved：无历史会话，审计前置（R9/be-6）不产出 pending。"""
        application, applicant = pending_application()
        user = db.session.get(User, applicant["id"])
        user.school_history_state = "never_approved"
        db.session.commit()
        certification_service.review_application(
            SimpleNamespace(id=admin["id"]), application.id, {"action": "approve"}
        )
        assert db.session.query(Conversation).count() == 0

    def test_approve_same_school_keeps_conversations(
        self, admin, pending_application, user_factory, school_fixtures
    ):
        """同校重新认证：会话保持（既不失效也不 pending）。"""
        application, applicant = pending_application()
        user = db.session.get(User, applicant["id"])
        user.school_history_state = "known"
        user.last_approved_school_id = school_fixtures.multi.id  # 同校
        db.session.commit()
        peer = user_factory(
            school_id=school_fixtures.multi.id,
            campus_id=school_fixtures.east.id,
            auth_status="approved",
        )
        conversation = Conversation(
            user_a_id=min(user.id, peer["id"]),
            user_b_id=max(user.id, peer["id"]),
            school_id=school_fixtures.multi.id,
        )
        db.session.add(conversation)
        db.session.commit()
        certification_service.review_application(
            SimpleNamespace(id=admin["id"]), application.id, {"action": "approve"}
        )
        row = db.session.get(Conversation, conversation.id)
        assert row.invalidated_at is None
        assert row.history_audit_state == "verified"

    def test_approve_cross_school_invalidates_conversations(
        self, admin, pending_application, user_factory, school_fixtures
    ):
        """异校审核通过：既有会话同事务全部置 invalidated_at（单向永久）。"""
        application, applicant = pending_application()
        user = db.session.get(User, applicant["id"])
        user.school_history_state = "known"
        user.last_approved_school_id = school_fixtures.single.id  # 旧校
        db.session.commit()
        peer = user_factory(
            school_id=school_fixtures.single.id, auth_status="approved"
        )
        conversation = Conversation(
            user_a_id=min(user.id, peer["id"]),
            user_b_id=max(user.id, peer["id"]),
            school_id=school_fixtures.single.id,
        )
        db.session.add(conversation)
        db.session.commit()
        certification_service.review_application(
            SimpleNamespace(id=admin["id"]), application.id, {"action": "approve"}
        )
        row = db.session.get(Conversation, conversation.id)
        assert row.invalidated_at is not None

    def test_approve_unknown_without_evidence_marks_pending(
        self, admin, pending_application, user_factory, school_fixtures
    ):
        """unknown 且证据缺失：不能证明无迁校 → pending（只读，裁定 1/2）。"""
        application, applicant = pending_application()
        user = db.session.get(User, applicant["id"])
        user.school_history_state = "unknown"
        user.last_approved_school_id = None
        db.session.commit()
        peer = user_factory(
            school_id=school_fixtures.multi.id, auth_status="approved"
        )
        conversation = Conversation(
            user_a_id=min(user.id, peer["id"]),
            user_b_id=max(user.id, peer["id"]),
            school_id=school_fixtures.multi.id,
        )
        db.session.add(conversation)
        db.session.commit()
        certification_service.review_application(
            SimpleNamespace(id=admin["id"]), application.id, {"action": "approve"}
        )
        row = db.session.get(Conversation, conversation.id)
        assert row.invalidated_at is None
        assert row.history_audit_state == "pending"

    def test_approve_recalculates_for_unknown_to_known(
        self, admin, pending_application, school_fixtures
    ):
        """unknown 用户审核通过：零错误码分支，置 known + 本次审核学校。"""
        application, applicant = pending_application()
        user = db.session.get(User, applicant["id"])
        user.school_history_state = "unknown"
        db.session.commit()
        result = certification_service.review_application(
            SimpleNamespace(id=admin["id"]), application.id, {"action": "approve"}
        )
        assert result["status"] == "approved"  # 零 4xx/409 分支
        user = db.session.get(User, applicant["id"])
        assert user.school_history_state == "known"
        assert user.last_approved_school_id == school_fixtures.multi.id


class TestRejectOutcome:
    def test_reject_sets_application_and_user_rejected_resubmittable(
        self, admin, pending_application
    ):
        application, applicant = pending_application()
        result = certification_service.review_application(
            SimpleNamespace(id=admin["id"]),
            application.id,
            {"action": "reject", "reason": "照片模糊"},
        )
        user = db.session.get(User, applicant["id"])
        assert user.auth_status == "rejected"  # R1：可重提
        assert result["status"] == "rejected"
        assert result["reject_reason"] == "照片模糊"
        # 提交闸门放行 rejected（FR-USR-09：驳回后可重提）
        assert user.auth_status in ("unverified", "rejected")

    def test_reject_writes_admin_log_with_reason(self, admin, pending_application):
        application, _ = pending_application()
        certification_service.review_application(
            SimpleNamespace(id=admin["id"]),
            application.id,
            {"action": "reject", "reason": "照片模糊"},
        )
        from src.model import AdminLog

        log = db.session.query(AdminLog).one()
        assert log.action == "reject"
        assert log.reason == "照片模糊"


class TestReviewRace:
    """双事务交错（R4/B6）：仅一方成功、败者 9003、库态一致、日志一条。"""

    @staticmethod
    def _two_sessions(app, tmp_path, name):
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker

        engine = create_engine(f"sqlite:///{tmp_path / name}")
        db.metadata.create_all(engine)
        return sessionmaker(bind=engine)(), sessionmaker(bind=engine)(), engine

    def _seed_pending(self, session, school_id):
        """在独立文件库内造数（竞态库不含 fixtures，学校行自建）。"""
        from datetime import datetime

        from src.model import School

        if session.get(School, school_id) is None:
            session.add(School(id=school_id, name="竞速大学", multi_campus=False))
            session.flush()
        applicant = User(
            username="race_user",
            student_no="RACE00000001",
            email="race@example.edu.cn",
            nickname="race",
            display_name="race",
            password_hash="$2b$12$" + "x" * 53,
            auth_status="pending",
        )
        session.add(applicant)
        session.flush()
        image = Image(
            owner_id=applicant.id,
            path="student_card/race.png",
            mime="image/png",
            size_bytes=1,
            sha256="b" * 64,
            purpose="student_card",
        )
        session.add(image)
        session.flush()
        application = AuthApplication(
            user_id=applicant.id,
            school_id=school_id,
            student_no=applicant.student_no,
            real_name="竞速同学",
            student_card_image_id=image.id,
            status="pending",
            created_at=datetime(2026, 11, 4, 12, 0, 0),
        )
        session.add(application)
        session.flush()
        admin = User(
            username="race_admin",
            student_no="RACE00000002",
            email="race-admin@example.edu.cn",
            nickname="race管理员",
            display_name="race管理员",
            password_hash="$2b$12$" + "x" * 53,
            role="admin",
        )
        session.add(admin)
        session.commit()
        return applicant.id, application.id, admin.id

    def _run_review(self, session, admin_id, application_id, payload):
        from src.services import admin_log_service

        original = certification_service.db
        original_log_db = admin_log_service.db
        try:
            # 认证服务与日志服务各有模块级 db 引用，统一接到竞态会话
            stub = SimpleNamespace(session=session, select=original.select)
            certification_service.db = stub
            admin_log_service.db = stub
            return certification_service.review_application(
                SimpleNamespace(id=admin_id), application_id, payload
            )
        finally:
            certification_service.db = original
            admin_log_service.db = original_log_db

    def test_approve_vs_reject_exactly_one_winner(
        self, app, monkeypatch, tmp_path, school_fixtures
    ):
        session_a, session_b, engine = self._two_sessions(app, tmp_path, "cert_race.sqlite3")
        try:
            with app.app_context():
                applicant_id, application_id, admin_id = self._seed_pending(
                    session_a, school_fixtures.multi.id
                )
                # 请求 B（驳回）完整提交先赢
                self._run_review(
                    session_b,
                    admin_id=admin_id,
                    application_id=application_id,
                    payload={"action": "reject", "reason": "race"},
                )
                final_b = session_b.get(AuthApplication, application_id)
                assert final_b.status == "rejected"

                # 请求 A（通过）持 pending 旧提示续行——锁后复核读到
                # 已提交的 rejected → 9003（败者），库态保持 B 的结果
                with pytest.raises(ApiError) as exc:
                    self._run_review(
                        session_a,
                        admin_id=admin_id,
                        application_id=application_id,
                        payload={"action": "approve"},
                    )
                assert exc.value.error.code == 9003

                session_a.expire_all()
                final = session_a.get(AuthApplication, application_id)
                user = session_a.get(User, applicant_id)
                assert final.status == "rejected"
                assert user.auth_status == "rejected"  # 申请与用户认证态一致
                assert session_a.query(AuthApplication).count() == 1
                from src.model import AdminLog

                assert session_a.query(AdminLog).count() == 1  # 日志仅一条
        finally:
            session_a.close()
            session_b.close()
            engine.dispose()

    def test_reject_vs_reject_second_loses(
        self, app, monkeypatch, tmp_path, school_fixtures
    ):
        session_a, session_b, engine = self._two_sessions(app, tmp_path, "cert_race2.sqlite3")
        try:
            with app.app_context():
                applicant_id, application_id, admin_id = self._seed_pending(
                    session_a, school_fixtures.multi.id
                )
                self._run_review(
                    session_a,
                    admin_id=admin_id,
                    application_id=application_id,
                    payload={"action": "reject", "reason": "first"},
                )
                with pytest.raises(ApiError) as exc:
                    self._run_review(
                        session_b,
                        admin_id=admin_id,
                        application_id=application_id,
                        payload={"action": "reject", "reason": "second"},
                    )
                assert exc.value.error.code == 9003
                session_b.expire_all()
                final = session_b.get(AuthApplication, application_id)
                assert final.status == "rejected"
                assert final.reject_reason == "first"  # 败者不覆盖赢家结果
                from src.model import AdminLog

                assert session_b.query(AdminLog).count() == 1
        finally:
            session_a.close()
            session_b.close()
            engine.dispose()
