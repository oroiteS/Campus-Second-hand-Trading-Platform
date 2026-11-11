# b5 P2-a 受控离线核验 · 完整任务级审查报告（T1 首审/换审）

**结论：通过（0 阻断 / 4 建议）；真实 MySQL FOR UPDATE 串行、多机锁语义与 P2-b 在线恢复路径分账归后续阶段。本通过≠合并授权，不等于批次/G1/G2/G3 放行。**

- 审查日期：2026-11-11（Asia/Shanghai）。
- **换审/首审声明：本报告是 b5 P2-a 卡的第一份完整任务级审查。审阅员为全新独立实例，未参与本卡任何块的实现（实现者为不可调用的上一实例），亦非任何先前审查的同源复审；适用清单 8 项全部重跑，非抽点。** 与持久证据目录的关系仅为核对引用——开发侧证据 `/Users/syn/my/projects/Campus-Second-hand-Trading-Platform-evidence/b5/b5p2-audit-20261111-778886/`（15 文件 + manifest）由本审独立复算双 SHA256 交叉核验（见 §F），不作为免审凭据。
- 被审对象：`.worktree/b5p2`，分支 `feat/be/b5-p2` @ `61ded8ee`（`61ded8ee5a2e831be454ca78c0e0b2746cb3e2b3`，审查起止树干净，审查后树仍干净）。
- 累计范围：基线 `a743d450`（=`integration/b5-admin` tip，实测 `git rev-parse integration/b5-admin` 全等）→ HEAD 三提交：`66540622`（lease 接口与维护工厂，+331/−7：file_coordination +155/−7、app.py +43/−0、test_file_coordination +133/−0）、`d2b06748`（审计脚本 +937/−0：脚本新建 353 行、test_p2_audit_script +584/−0）、`61ded8ee`（真实子进程矩阵 +370/−0，test_p2_audit_script 累计 954 行）。
- 对照依据：[任务卡 05-管理模块.md](../../docs/plan/backend/05-管理模块.md) §「P2 修订：离线核验与在线恢复」:36-45（重点 :40 唯一写进程与受控脚本、:41 lease/维护工厂候选与真实子进程验收矩阵、:42 人工核验事务与恢复、:44 在线恢复属 P2-b 不在本审）；代码白名单 L481（file_coordination 单实例守卫提供 P2 同进程 lease）与 L490（审计脚本白名单行）；验收 L539（本审只覆盖 P2-a 可达项）；主树 `docs/plan/b5-r5-义务汇总.md` F 组（L78/L89：P2 审计脚本/lease 面不在接缝范围、不得混入四处打勾）——该文件属主树，本 worktree 无此文件，仅只读参照未触碰。
- 审查方式：只读审查（唯一仓库写入为本报告）；测试独立复跑、flock/ofd 语义最小实验、源码变异负控与顺序依赖复现实验均在本树 `campus_backend/.venv/bin/python` 直调执行。未 `uv run/install/sync`、未装依赖、未启停服务/容器、未 flush Redis、未清库/重放迁移、未用 ps/reset/clean/stash、未触碰其他树与主仓工作树（主树义务汇总只读）。
- 评审证据目录：`/tmp/b5p2-review.7df3c0/`（实验脚本、备份、负控产物、manifest，见 §F）。

---

## A. 范围核验 — ✅

1. **`git diff --name-only a743d450..HEAD` 恰 5 文件**，逐一对账无多无少：
   - `campus_backend/src/common/file_coordination.py`（+155/−7）
   - `campus_backend/src/app.py`（+43/−0）
   - `campus_backend/scripts/b5_audit_conversations.py`（新建 353 行）
   - `campus_backend/tests/test_file_coordination.py`（+133/−0）
   - `campus_backend/tests/test_p2_audit_script.py`（新建 954 行）
   - 实测 numstat 与开发侧上报逐文件一致；`docs/**`（含 `docs/api/**`、看板）、`pyproject.toml`、`uv.lock`、`migrations/**`、契约三文件、`main.py` 均零 diff。
2. **契约与指定零触碰面实测**：`config.py` / `errors.py` / `common/socketio.py` / `router.py` / `common/chat_ws.py` 逐一 `git diff a743d450..HEAD -- <file>` 均为空（程序化逐文件核验，非抽点）。
3. **`create_app` 既有段零触碰（逐 hunk 核对）**：app.py 全部 diff 恰一个 hunk（`@@ -104,6 +104,49 @@`），位于 `create_app` 的 `return app` 之后、`_backfill_indexes_if_pending` 之前，**纯新增 +43/−0**；errorhandler 段（[app.py:185-249](../../campus_backend/src/app.py#L185-L249)）、xlsx guard 时序（[app.py:41](../../campus_backend/src/app.py#L41) 在 socketio/router 后置导入之前，[app.py:42-43](../../campus_backend/src/app.py#L42-L43) 注释与实现原样）、三处 MIGRATION_WINDOW 跳过段（[app.py:77-103](../../campus_backend/src/app.py#L77-L103)）在本 diff 中无任何 hunk 触及——零触碰由 diff 形态直接成立。
4. **提交粒度与信息规范**：三提交按「lease 接口与维护工厂 → 审计脚本 → 测试」分段，类型前缀 `feat(p2)`/`feat(p2)`/`test(p2)`，信息体含守卫唯一验证、锁序、三分支、六项矩阵等关键词；与卡「避免工厂自锁的具体候选」（:41）的实施顺序一致。

## B. 适用清单逐项判定（8 项：7 过 + 1 过带建议）

| # | 清单项 | 判定 | 核心证据（文件:行） |
| --- | --- | --- | --- |
| 1 | 范围与零触碰面 | ✅ 通过 | §A；恰 5 文件；唯一 hunk 纯新增；六文件零 diff |
| 2 | lease 验证矩阵正确性 | ✅ 通过 | §C1；构造令牌/owner_pid/双保险/F_GETFD/路径/三重身份/两步判据逐项实证；flock/ofd 语义独立实验 ALL-PASS |
| 3 | 维护工厂 | ✅ 通过 | §C2；复用不自锁、fail-closed 九用例、零线程实证、`create_app` 零触碰 |
| 4 | 审计脚本 | ✅ 通过（挂 S1/S4） | §C3；锁序/墓碑/fail-closed/白名单/参数/空库 exit 0 全过；verdict 顺序依赖见 §D-S1 |
| 5 | 测试质量与真实子进程矩阵 | ✅ 通过（挂 S2/S3） | §C4；六项矩阵真实子进程逐项覆盖且断言非恒真（一处恒真除外，S3）；批 3 无实现期红分账可接受（判断见 §C4.3） |
| 6 | 独立复跑与负控 | ✅ 通过 | §C5；1327/0/0、ruff 全绿、矩阵 56/56、负控 1a/1b/2 |
| 7 | 环境与证据合规 | ✅ 通过 | §C6；18 表/Redis db0–3 全空/槽位声明/venv 无 .pth/凭据零出现 |
| 8 | 分账声明 | ✅ 成立 | §E；三项分账如实转述并逐一核其成立性 |

## C. 分项详证

### C1. lease 验证矩阵 — ✅

验证矩阵六要素逐项对实现（[file_coordination.py:241-332](../../campus_backend/src/common/file_coordination.py#L241-L332)）与测试：

1. **构造令牌拒外部构造**：[file_coordination.py:182](../../campus_backend/src/common/file_coordination.py#L182) 模块级 `_LEASE_CREATION_TOKEN = object()`；构造器 keyword-only `_token` 不符即 `RuntimeError`（[:208-214](../../campus_backend/src/common/file_coordination.py#L208-L214)）。测试进程内（test_file_coordination.py `test_external_construction_rejected`）与真实子进程（test_p2_audit_script.py 矩阵④ `external` 步）双覆盖。
2. **owner_pid 快照**：[:217](../../campus_backend/src/common/file_coordination.py#L217) 构造期记录；[:278-282](../../campus_backend/src/common/file_coordination.py#L278-L282) 验证期拒绝跨进程/传子进程。白盒改 `_owner_pid` 用例覆盖。
3. **O_CLOEXEC + set_inheritable(False) 双保险**：acquire 侧 [:349](../../campus_backend/src/common/file_coordination.py#L349)（`os.open` 带 `O_CLOEXEC`）+ [:351](../../campus_backend/src/common/file_coordination.py#L351)（显式 `set_inheritable(False)`）；验证侧 probe fd 亦 `O_CLOEXEC`（[:305](../../campus_backend/src/common/file_coordination.py#L305)）、dup 用 `F_DUPFD_CLOEXEC`（[:319](../../campus_backend/src/common/file_coordination.py#L319)）。测试断言 `get_inheritable is False` + `F_GETFD & FD_CLOEXEC`，并以**真实子进程 exec 后 `F_GETFD` 失败**（`test_lease_fd_not_usable_in_child_process`）实证继承拒绝——即卡 :41「FD 禁止继承、lease 不可传给子进程」。注：Python 3.4+ `os.open` 默认已 non-inheritable（PEP 446），显式双保险为冗余强化而非行为变更，方向正确。
4. **F_GETFD 有效性**：[:289-291](../../campus_backend/src/common/file_coordination.py#L289-L291) 已关闭/非本进程 fd 拒绝；进程内与子进程 `closed` 步双覆盖。
5. **规范路径核对**：[:283-286](../../campus_backend/src/common/file_coordination.py#L283-L286) lease 锁路径 `resolve()` 与 `UPLOAD_DIR/.single-instance.lock` 期望路径全等；异目录用例拒绝。
6. **三重身份（st_dev/st_ino）**：FD 所指 `os.fstat`（[:292](../../campus_backend/src/common/file_coordination.py#L292)）↔ 磁盘当前 `expected.stat()`（[:294-297](../../campus_backend/src/common/file_coordination.py#L294-L297)）↔ 创建期快照 `lease.file_identity`（[:302-303](../../campus_backend/src/common/file_coordination.py#L302-L303)）三边全查；替换锁文件（新 inode）用例拒绝。
7. **FD 锁定状态两步判据**（[:304-331](../../campus_backend/src/common/file_coordination.py#L304-L331)）：①独立 fd 非阻塞试锁成功 → 锁空闲 → `LOCK_UN` 自释后拒绝（FD 存在/身份相符不构成持锁证明）；②试锁失败 → 对 lease FD 的 `F_DUPFD_CLOEXEC` dup 非阻塞重入：成功即本 ofd 持锁，失败即锁属其他 ofd，拒绝；dup fd 核验后立即 close。**本审以最小实验独立验证该 flock/open-file-description 语义在本平台（macOS dev）成立**（实验脚本 [exp_flock_ofd_semantics.py](/tmp/b5p2-review.7df3c0/exp_flock_ofd_semantics.py)，`.venv/bin/python` 直调）：
   - A 独立 open 两 fd：先持锁者另一 fd `flock(LOCK_EX|LOCK_NB)` 失败 `EWOULDBLOCK`（errno 35）——独立 ofd 互斥 ✅
   - B 对持锁 fd `F_DUPFD_CLOEXEC` dup 后重入**成功**（同 ofd 不与自身互斥）✅
   - C close dup 后原 ofd 锁**仍在**（独立 fd 试锁仍失败）；仅关闭 ofd 全部引用才释放 ✅
   - D probe `LOCK_UN` 后锁空闲（两步判据①自释语义）✅
   - 补充跨进程实验：独立进程独立 ofd 互斥成立 ✅
   - Linux 目标侧：`flock(2)` man page 明文同语义（锁挂 open file description、dup/fork 共享、同 ofd 重入转换不自阻）；跨平台差异面与真实 Linux 复核按既有分账归 int5（§E）。
8. **TOCTOU 披露与卡 :40 前提一致性**：[file_coordination.py:269-272](../../campus_backend/src/common/file_coordination.py#L269-L272) docstring 明示两步判据间理论窗口（①释放后他人抢锁）仅存在于非停服前提，并声明跨机/多写者文件锁语义不成立——与卡 :40「停止唯一应用并排空……单机同一 UPLOAD_DIR、文件系统锁语义和所有写者遵约是前提；无法确认即停止，不把文件锁声称为多机锁」逐点一致；审计脚本 docstring（[b5_audit_conversations.py:3-6](../../campus_backend/scripts/b5_audit_conversations.py#L3-L6)）同口径复述。
9. **acquire 对 create_app 既有语义零改变**：基线对照（`git show a743d450:...file_coordination.py`）——取锁流程（open→flock(LOCK_EX|LOCK_NB)→失败 close+RuntimeError 同文案）、锁文件路径/永不删除、工厂幂等挂载约定全部保持；差异仅为新增 `O_CLOEXEC`/`set_inheritable(False)`（冗余强化，见第 3 点）与 lease 凭证字段（owner_pid/identity/token）。基线测试文件未修改（+133/−0 纯新增），既有用例在 1327 全量复跑中零回归。

### C2. 维护工厂 — ✅

- **显式 lease 经全矩阵验证后原对象复用**：[app.py:132-145](../../campus_backend/src/app.py#L132-L145)——`validate_single_instance_lease` 通过后 `app.extensions["single_instance_lock"] = lease`（原对象，`is` 同一性由测试断言），全程无第二处 `os.open`/`flock` 同一锁文件；`test_reuses_lease_without_relocking` 断言 FD 号未变 + 二次 `acquire_single_instance_lock` 仍失败（锁未被另开 FD 顶掉）。
- **fail-closed 拒绝矩阵**（九用例，进程内 + 子进程双账）：None（[app.py:134-139](../../campus_backend/src/app.py#L134-L139)）、SimpleNamespace 伪造、外部构造（token）、其他 PID、失效 FD（F_GETFD）、路径身份不符、文件替换、**锁空闲但 FD/身份有效**（两步判据①）、**锁属其他 ofd**（`test_rejects_unlocked_lease`：real 持锁 + fake 独立 fd 未持锁 → dup 重入失败拒绝，证明工厂核的是「该 lease 的锁」而非「文件有人锁」）。工厂异常后原 lease 锁状态零破坏（`test_fail_closed_keeps_lock`）。
- **不 import `src.common.socketio` 的决策核验**：行号证据——[socketio.py:113](../../campus_backend/src/common/socketio.py#L113) 模块级 `socketio = SocketIO(...)`、[:727](../../campus_backend/src/common/socketio.py#L727) 模块级 `gate = Gate(socketio, EmitGuard())`（Gate 构造内 [:236-242](../../campus_backend/src/common/socketio.py#L236-L242) 即 start `gate-reaper`/`gate-watchdog` 两 daemon 线程）、[:748](../../campus_backend/src/common/socketio.py#L748) 模块级 `_wrap_init_app()`——**导入即启动线程**成立。维护工厂 import 链（app.py 顶部：config/common responses·auth·errors·xlsx_guard/model；model.py 仅 os/datetime/flask_sqlalchemy）零 socketio 触点，socketio/router 仅存在于 `create_app` 体内后置导入。**零线程实证**：子进程 `threads_before` 集合断言（test_p2_audit_script.py `_CHILD_FACTORY_REUSE` L648/L662）+ 进程内同款断言（`test_no_background_workers_or_startup_tasks`：TESTING=False、两 worker 开关全开、MIGRATION_WINDOW=0 下 monkeypatch 三启动入口零调用 + 线程集合不变），56 用例复跑全绿。
- **不接流/无路由/无 JWT/无 errorhandler 的合理性**：`url_map` 无 `/api`、`socketio` 不在 extensions（双用例断言）；无请求面则 errorhandler/JWT/before_request 无挂载对象，异常由脚本 CLI 层统一 fail-closed（[b5_audit_conversations.py:330-341](../../campus_backend/scripts/b5_audit_conversations.py#L330-L341) 任何异常 → rollback → 退出码 2 → 禁止重试/放流）——与卡 :41「维护模式不接流」「脚本及 factory 异常均 fail-closed」一致。
- **`initialize_import_runtime`（xlsx guard）必要性与方向**：[app.py:141](../../campus_backend/src/app.py#L141) 在 config 生效后调用，与 `create_app` 同款时序；实现为纯校验 + CSV limit + `register_at_fork` 子进程拒绝（[xlsx_guard.py:76-101](../../campus_backend/src/common/xlsx_guard.py#L76-L101)），`OPENPYXL_DEFUSEDXML != "True"` 即拒启——**偏保守 fail-closed**，使维护进程继承与生产一致的解析安全基线并禁止 fork，方向正确。副作用面：验证失败时 guard 已执行但其仅做校验/全局初始化，无文件系统写入，不产生需回滚的状态。附带运维提示见 §D-S4（`.env` 无该变量，CLI 须显式传入）。

### C3. 审计脚本 — ✅（挂 S1/S4）

- **同锁文件经守卫唯一接口非阻塞取锁**：[b5_audit_conversations.py:296-298](../../campus_backend/scripts/b5_audit_conversations.py#L296-L298) 经 `acquire_single_instance_lock(get_config_class().UPLOAD_DIR)`——与守卫同一规范路径同一锁文件；失败退出码 1、打印「不替换锁文件、不绕过守卫、禁止自动重试」（[:299-305](../../campus_backend/scripts/b5_audit_conversations.py#L299-L305)）。无任何直接 `flock`/锁文件替换旁路（全文件仅此一处取锁）。
- **锁序**：候选提示读（无锁，[:116-125](../../campus_backend/scripts/b5_audit_conversations.py#L116-L125)，pending 且无墓碑 id 升序）→ **①相关用户行 id 升序逐主键 `with_for_update`**（[:134-138](../../campus_backend/scripts/b5_audit_conversations.py#L134-L138)）→ **②会话 id 升序逐主键当前读并锁**（[:140-145](../../campus_backend/scripts/b5_audit_conversations.py#L140-L145)）→ 锁后复核。SQL 语句序断言用例（`test_lock_order_users_then_conversations_ascending`，SQLAlchemy `before_cursor_execute` 事件）钉死：用户行升序恰一遍 → 会话恰两主键查询无 IN 批量 → 用户行锁全部先于会话锁。与卡 :42「先锁相关用户行、再按会话 ID 升序逐主键当前读并锁会话」及 L490 白名单「用户 → 会话 id 升序」逐字一致。
- **锁后复核五类矛盾 fail-closed**（`AuditIntegrityError`/`RuntimeError` 停机，[:146-182](../../campus_backend/scripts/b5_audit_conversations.py#L146-L182)、[:207-223](../../campus_backend/scripts/b5_audit_conversations.py#L207-L223)）：会话锁后非 pending/已有墓碑漂移；任一方用户不存在；双方均无 approved 行（R9/be-6 前置破坏）；有 approved 行但 `school_history_state='never_approved'` 状态矛盾；`school_id` 与 `last_approved_school_id` 组合不可能（approve 同步语义破坏）。
- **三分支**：pending→verified 仅当全部审计对象 known 且 `last_approved_school_id == conv.school_id`（[:216-224](../../campus_backend/scripts/b5_audit_conversations.py#L216-L224)、[:230-232](../../campus_backend/scripts/b5_audit_conversations.py#L230-L232)）；迁校（最近认证校≠会话校）→ 同事务写 `invalidated_at` 永久墓碑、**state 不动**（[:233-235](../../campus_backend/scripts/b5_audit_conversations.py#L233-L235)，四态派生 invalidated 优先语义由测试 `assert history_audit_state == "pending"` 钉死）；unknown/证据缺失 → manual_review 台账、**数据零变化**（[:212-215](../../campus_backend/scripts/b5_audit_conversations.py#L212-L215)，`after == before` 结构保证）。不清旧墓碑：候选筛选排除 `invalidated_at IS NOT NULL`（[:121](../../campus_backend/scripts/b5_audit_conversations.py#L121)），`test_existing_tombstone_untouched` 断言墓碑值原样。
- **失败语义**：单事务整体 commit（[:251](../../campus_backend/scripts/b5_audit_conversations.py#L251)）；任何异常 → CLI 层 rollback（含 rollback 自身失败的兜底打印）→ 退出码 2 → 无重试循环、无放流通道；commit 后证据落盘失败如实上报「已提交但证据缺失」并停机（[:264-278](../../campus_backend/scripts/b5_audit_conversations.py#L264-L278)）——与卡 :43「失败/中断或 commit 结果未知时禁止自动重试、禁止放流」一致。
- **备份白名单**：[b5_audit_conversations.py:65-84](../../campus_backend/scripts/b5_audit_conversations.py#L65-L84) 会话/用户字段白名单不含 password_hash/email/student_no/phone/消息内容；`test_evidence_files_written` 断言落盘 JSON 无敏感键与明文密码。
- **参数与空库**：`--operator/--evidence/--reason` 均 required（[:287-289](../../campus_backend/scripts/b5_audit_conversations.py#L287-L289)）；空库演练 exit 0——开发侧留档（evidence `audit-cli-dryrun-run.log`：扫描 0 → 完成）之外，**本审独立复跑真实 CLI**（隔离 `UPLOAD_DIR`，真实 `.env` MySQL `b5p2-` 空表）exit 0、summary.json 齐全。
- **verdict 判定顺序依赖缺陷**（本审独立发现与复现，S1）：见 §D。

### C4. 测试质量与真实子进程互斥矩阵 — ✅（挂 S2/S3）

- **六项矩阵（卡 :41 末）逐项真实覆盖**（`TestSubprocessMutex`，子进程均为 `sys.executable` 真实 spawn，非线程桩；持锁者为真实 `create_app`（TESTING 不设置）或脚本同款守卫接口）：
  1. 脚本持锁时应用启动失败：真实 `create_app` 子进程 RuntimeError「单实例锁获取失败」exit≠0，期间独立 fd 试锁确认锁仍被持有，持锁者退出后释放；
  2. 应用持锁时脚本失败：**真实 CLI `scripts/b5_audit_conversations.py`** exit=1 + stderr「取锁失败」，应用仍持锁、退出后释放；
  3. 脚本内 factory 复用不自锁：子进程内守卫取锁 → 工厂复用（同对象/FD 不变/二次取锁失败）→ validate 通过 → 退出后锁释放、锁文件留存；
  4. 伪造/关闭 lease 拒绝：forged（SimpleNamespace）/closed（失效 FD）/external（外部构造）三参数化子进程全拒；**继承场景**由 C1 第 3 点的真实子进程 exec 后 fd 关闭用例承担（CLOEXEC 语义即「继承场景拒绝」的机制面），矩阵④命名中「inherited」的实质覆盖点在 test_file_coordination.py——如实记录，不视为缺项；
  5. 正常退出/异常退出/SIGKILL 三参数化后锁释放（kill 分支在 `_wait_ready` 之后发信号，消除启动竞态）；
  6. 实际路径/文件身份与无后台任务：③子进程内断言 + 主进程侧独立复核双账（规范路径、st_dev/st_ino、线程集合、无 /api、无 socketio）。
  断言非恒真核查：矩阵断言均绑定具体事实（返回码/stderr 文案/试锁结果/身份元组/线程集合差集）；一处例外为 S3 恒真断言。
- **批 3「无实现期红」分账判断（独立结论：可接受）**：红绿分账为批 1 接口缺失红 18 failed→37 绿、批 2 脚本缺失红→9/9 绿，批 3 为实现收敛后的**验证性真实进程矩阵**（10/10）。任务级红绿的价值在于证明「测试锚定实现行为」而非「实现由该测试驱动」——后者已由批 1/2 承担；且本审负控实证矩阵具有真实杀伤力（§C5 负控 1b 恰红 2 用例）。开发侧如实披露无实现期红而非构造假红，披露诚实性成立。残余风险为 S2（两步判据①分支未被任何红锚定），已单列。
- **4 轮测试自缺陷修正披露完整性**：三处披露均可在代码痕迹对账——①子进程 `_Cfg` 继承 `Config`（[test_p2_audit_script.py:607](../../campus_backend/tests/test_p2_audit_script.py#L607) `class _Cfg(_Base)`，xlsx guard 全字段在位）；②SIGKILL 竞态（[:924](../../campus_backend/tests/test_p2_audit_script.py#L924) `_wait_ready(ready)` 后 `proc.kill()`）；③Path==str（[:658-659](../../campus_backend/tests/test_p2_audit_script.py#L658-L659) `os.path.realpath + "/..."` 与 `str(canonical)` 归一比较）。披露与代码一致，无未披露的测试放水痕迹（无 sleep-靠运气断言、无跳过断言、无恒真占位——S3 一处除外）。

### C5. 独立复跑与变异负控 — ✅

| 项 | 命令/对象 | 结果 |
| --- | --- | --- |
| 全树回归 | `OPENPYXL_DEFUSEDXML=True TMPDIR=/tmp .venv/bin/python -m pytest -q --basetemp=/tmp/b5p2-review.7df3c0/pytest` | **1327 passed / 0 failed / 0 skipped**（349.52s），与开发侧上报一致 |
| ruff | `.venv/bin/python -m ruff check .` | All checks passed（exit 0） |
| P2 测试复跑 | test_p2_audit_script.py + test_file_coordination.py | **56 passed**（真实子进程矩阵 9 + 参数化 6 + 进程内矩阵全量） |
| 空库演练 | 真实 CLI + 真实 `.env`（`b5p2-` 空表，只读 COUNT 先行确认 4 表 rows=0） | exit 0，扫描 0，summary.json 齐全 |
| flock/ofd 语义实验 | [exp_flock_ofd_semantics.py](/tmp/b5p2-review.7df3c0/exp_flock_ofd_semantics.py) | A/B/C/D + 跨进程共 5 项 ALL-PASS |

**变异负控**（恢复法：cp 备份 → SHA256 对账 → 变异 → 跑对应用例 → cp 恢复 → SHA256 对账 → 复绿；全程未 git reset/clean/stash，两文件恢复后 SHA256 与原值及 manifest 记录逐字节一致）：

1. **负控 1a**：移除两步判据①「锁空闲拒绝」分支（[file_coordination.py:312-318](../../campus_backend/src/common/file_coordination.py#L312-L318)）→ 对应 20 用例**仍全绿**——②dup 归属判断拦截了全部现有「未持锁」用例场景。**发现**：①分支当前无测试红锚定（S2）。
2. **负控 1b**：移除两步判据②「dup 重入失败拒绝」分支（[:319-329](../../campus_backend/src/common/file_coordination.py#L319-L329)）→ `test_validate_rejects_unlocked_lease_with_valid_fd` + `TestMaintenanceFactory::test_rejects_unlocked_lease` **恰红 2/2** ✅（②分支被测试锚定，杀伤力实证）。
3. **负控 2**：移除迁校墓碑写入（[b5_audit_conversations.py:234](../../campus_backend/scripts/b5_audit_conversations.py#L234)）→ `test_migration_writes_permanent_tombstone` **恰红** ✅。

**顺序依赖复现实验**（[exp_verdict_override.py](/tmp/b5p2-review.7df3c0/exp_verdict_override.py)，sqlite 内存库独立造数）：

- caseA（user_a=确凿迁校先遍历 + user_b=unknown）：`verdict=manual_review`、**墓碑未写**、state=pending；
- caseB（user_a=unknown + user_b=确凿迁校后遍历）：`verdict=tombstone`、**墓碑已写**；
- **REPRODUCED**：同一逻辑事实因 user_a/user_b id 分配顺序产生两种处置（详见 §D-S1）。

### C6. 环境与证据合规 — ✅

- **迁移链**：实测 `SHOW TABLES`——`b5p2-` 恰 **18 张**（17 业务表 + `b5p2-alembic_version`，版本 `d5f1a2b3c4e5` rows=1）；前缀隔离完好（历史批次 b5be-/b5be2-/bvd4fd21-/int5- 表集在位、零混入）。`MIGRATION_WINDOW` 生效值 0（审计），迁移期=1 由 manifest migration 段留档（effective_window: 1，全部业务表 rows=0）。
- **Redis 槽位**：带认证只读复探 db0–3 **dbsize 全 0**；`.env` 后值生效 PORT=5040 / DB_TABLE_PREFIX=b5p2- / REDIS_DB_BASE=0，与主 agent 裁定（db0–3）及 manifest slot_declaration 一致（probe1 db16 停手上报 → 裁定 → probe2 全空的过程留档完整）。
- **venv 合规**：`.venv` 整树拷贝，site-packages 无任何 `.pth`/editable 指针（实测目录为空）。
- **凭据安全**：`.env` 值全程未打印（本审输出仅过滤后的键与 REDACTED 占位）；证据目录 manifest redaction 声明与抽查一致（dryrun 日志/summary 无凭据、无邮箱/学号/消息内容）；审计备份白名单双保险（§C3）。
- **义务汇总 F 组**：本批 `docs/**` 零改动（diff 空）——P2 审计脚本/lease 面未混入任何四处打勾或看板勾选（主树 `b5-r5-义务汇总.md` L78/L89 义务在 P2-a 侧成立）。
- **持久证据交叉核验**：manifest 记录的 5 文件双 SHA256 + 字节数由本审独立重算 **5/5 ALL-PASS**；范围/提交/红绿分账/矩阵六项/分账边界与树 HEAD 及本审实测逐项吻合。

## D. 发现分级

**阻断：0。**

**建议：4**（均不构成停机理由，修复可随下一块或 int5 前顺手完成）：

| # | 级别 | 位置 | 发现与依据 | 建议处置 |
| --- | --- | --- | --- | --- |
| S1 | 建议（高优先） | [b5_audit_conversations.py:195/214/226](../../campus_backend/scripts/b5_audit_conversations.py#L195-L226) | **verdict 判定顺序依赖**：双方逐个判定直接赋值覆盖，user_a 确凿迁校 + user_b unknown 时 tombstone 被 manual_review 覆盖 → 不写墓碑；id 顺序反转则写。独立复现 REPRODUCED（§C5）。卡 :42 对「一方迁校+一方 unknown」混合场景未裁决，实现选择保守方向（pending 禁写 + unknown 台账兜底 + 证据项仍完整记录），无错误写入；但同一事实两种处置属审计工具确定性缺陷，且 `test_p2_audit_script.py` 无该组合用例（现有墓碑用例恰为 verified→tombstone 顺序，掩盖覆盖方向） | verdict 改显式优先级判定（tombstone > manual_review > verified）或文档化「任一 unknown 即整会话转人工」的选择依据；补 ua-migrated+ub-unknown 组合用例钉死所选语义 |
| S2 | 建议（中） | [file_coordination.py:312-318](../../campus_backend/src/common/file_coordination.py#L312-L318) | **两步判据①「锁空闲拒绝」分支无测试红锚定**：负控 1a 实证移除后 20 用例全绿（现有「未持锁」用例全部处于「他人持锁」场景，被②拦截）。「锁完全空闲 + FD 有效身份相符 + 未持锁」场景（FD 存在≠持锁的本义）无专属用例 | 补一例：无任何 flock 持有者时对 `__new__` 构造的同身份 lease 验证恰红，使①②两分支各被负控锚定 |
| S3 | 建议（低） | [test_file_coordination.py:276](../../campus_backend/tests/test_file_coordination.py#L276) | **恒真断言**：`assert lease._fd == lease._fd`（自身比自身），「守卫独占同一 FD（未另开/未更换）」意图未实际证明 | 改为与验证前记录值比较（`fd_before = lease._fd` → 两次验证后 `assert lease._fd == fd_before`） |
| S4 | 建议（低） | [b5_audit_conversations.py:8-11](../../campus_backend/scripts/b5_audit_conversations.py#L8-L11)；`.env`（无该变量） | **用法注释未提 `OPENPYXL_DEFUSEDXML=True`**：维护工厂调用 xlsx guard（[app.py:141](../../campus_backend/src/app.py#L141)），本树 `.env` 无该变量，真实停写窗口运行 CLI 缺变量即 fail-closed 拒启动（行为正确，文档不完整） | 脚本 docstring 用法块补 `OPENPYXL_DEFUSEDXML=True ` 前缀与说明 |

## E. 分账声明（三项如实转述并核其成立性）

1. **P2-b 不在本审**：真实停写窗口端到端（停服→脚本核验→重启→新 SID 双向消息/已读）与在线恢复路径（suspended→同校重认证→正常，多 SID WS、E1 门控、屏障与旧世代不复活）属卡 :44/:45 与 L539 的后续义务——manifest `remaining_boundary` 如实声明；本审被审对象（lease/维护工厂/审计脚本/子进程互斥矩阵）不含该面，P2-b 的验收测试不在本树。**成立**。
2. **SQLite FOR UPDATE no-op**：审计锁序在 SQLite 下仅为 SQL 语句序 + 主键升序断言（[test_p2_audit_script.py:434-436](../../campus_backend/tests/test_p2_audit_script.py#L434-L436) docstring 明示），真实 MySQL InnoDB 行锁串行、RR 隔离下的交错与死锁面归 int5（卡 :45「int5 用真实 MySQL RR……复核相关交错及脚本互斥」）——脚本/测试/manifest 三处口径一致。**成立**。
3. **两步判据 TOCTOU 按停服前提披露**：[file_coordination.py:269-272](../../campus_backend/src/common/file_coordination.py#L269-L272) 明示理论窗口与「停服排空后的单机单写者」前提（卡 :40）的依存关系、并声明跨机/多写者文件锁语义不成立——本审 §C1 第 7/8 点独立验证了语义正确性与披露一致性。**成立**。

## F. 零漂移证明与评审证据

- **报告唯一性**：本报告为本审唯一仓库写入（新文件 `docs/review/b5-p2-a-T1.md`，单独提交 `review(b5-p2): …`）；提交后 `git status` 干净、`git diff 61ded8ee..HEAD` 仅本报告文件（提交后实测记录于提交说明与下方数字）。
- **审查全程零漂移**：负控前后两文件 SHA256 与基线/manifest 记录三方一致——`file_coordination.py` `6c8dac1c…73e`、`b5_audit_conversations.py` `fd2955be…8a3`；审查结束 `git status --porcelain` 输出 0 行（写入报告前）。
- **评审证据目录**：`/tmp/b5p2-review.7df3c0/`——`exp_flock_ofd_semantics.py` + 运行输出（ALL-PASS）、`exp_verdict_override.py` + caseA/caseB 输出（REPRODUCED）、`backup/`（两文件变异前备份 + SHA256）、`dryrun-evidence/`（独立空库演练 summary）、`verdict-exp/`（复现证据 jsonl）、`self-path.txt`、本 manifest（逐文件双 SHA256 + 字节数 + 脱敏声明）；不含任何凭据/邮箱/学号/消息内容。不写 evidence 根目录（父代理迁移）；不删原 `/tmp` 与开发侧证据。
- **持久证据**（开发侧，本审仅核对引用）：`/Users/syn/my/projects/Campus-Second-hand-Trading-Platform-evidence/b5/b5p2-audit-20261111-778886/`（15 文件 + manifest.json；5 文件双 SHA256 独立重算 5/5 ALL-PASS）。

## G. 门禁提示

1. **本通过≠合并授权**：不构成批次/G1/G2/G3 放行；merge 决策权在批次流程。
2. **P2-b 与 int5 分账未清**：真实停写窗口端到端、在线恢复多 SID WS、真实 MySQL FOR UPDATE 串行与 Linux 侧 flock 复核均未发生；在上述完成前不得宣称「P2 离线核验全链路安全」。
3. **运维前提不可省略**：审计脚本仅可在卡 :40 停服排空前提满足后运行；`OPENPYXL_DEFUSEDXML=True` 必须显式在位（§D-S4）；锁未释放不得启动应用。
4. 建议 S1/S2 建议在 int5 真实 MySQL 复核前修复并补用例，避免台账语义与分支锚定问题带入真实停写窗口演练。

---

## H. R2 同源聚焦复审（修复环第二环）— ✅ 通过（0 新增阻断 / 0 新增建议）

**同源声明：本节由 T1 原独审员（同一实例）执行，非新独审、非抽点——聚焦 42c24555 修复增量与接缝，§A–§G 原文零删改继续有效。** 修复提交恰一个（`42c24555`），基线为本报告提交 `66334944`（全等实测）；审查起止树干净，复审后树仍干净。

### H1. 修复范围核验 — ✅

- `git diff --name-only 66334944..HEAD` **恰三文件**：`scripts/b5_audit_conversations.py`（+26/−6）、`tests/test_file_coordination.py`（+33/−1）、`tests/test_p2_audit_script.py`（+57/−0）；**`campus_backend/src/` 零 diff（独立自核 0 行）**——S1/S2/S3 修复不触碰生产语义面（S1 常量与聚合逻辑在 `scripts/` 审计脚本内，属卡 L490 白名单文件）、`docs/`（除本报告追加节）零 diff、看板零触碰。
- 提交信息逐项对应 S1–S4，无夹带改动（diff 逐 hunk 核对：脚本仅 S1 聚合+docstring/S4 用法块、测试仅 S1 两向用例+S2 新用例+S3 三行）。

### H2. 逐项判定

| # | 项 | 判定 | 核心证据（文件:行） |
| --- | --- | --- | --- |
| 1 | S1 修复正确性 | ✅ | 见 H3 |
| 2 | S2 锚定有效性 | ✅ | 见 H4 |
| 3 | S3/S4 兑现且无夹带 | ✅ | 见 H5 |
| 4 | 独立复跑与负控 | ✅ | 见 H6 |

### H3. S1 优先级聚合 — ✅（实现/语义/声明/用例四维）

- **实现**：[b5_audit_conversations.py:102-107](../../campus_backend/scripts/b5_audit_conversations.py#L102-L107) `_VERDICT_PRIORITY = {"verified": 0, "manual_review": 1, "tombstone": 2}`；判定循环逐方赋局部 `branch`（[:236-243](../../campus_backend/scripts/b5_audit_conversations.py#L236-L243)），循环尾 `if _VERDICT_PRIORITY[branch] > _VERDICT_PRIORITY[verdict]: verdict = branch`（[:246-247](../../campus_backend/scripts/b5_audit_conversations.py#L246-L247)）——**严格只升不降聚合，与遍历顺序无关**；`continue`（非 audit 对象）在 branch 使用前发生，无未定义路径。
- **卡 :42 语义一致性**：verified 仅当全部参与方无迁校可证（任何 manual_review/tombstone 均压过 verified）；任一方确凿迁校 → 整会话 tombstone 同事务写永久墓碑；unknown 不压过确凿证据——三句逐一对应卡面原文。docstring 取舍声明（[:46-51](../../campus_backend/scripts/b5_audit_conversations.py#L46-L51)）显式记录「卡 :42 未裁决混合场景，本实现显式选择并声明待独审确认」，其论据（「与既有 approve 异校分支『任一方异校即全部既有会话墓碑』同向」）**实证真实**：[certification_service.py:226-229](../../campus_backend/src/services/certification_service.py#L226-L229) 既有语义恰为异校 → 全部既有会话同事务置 `invalidated_at`——取舍与业务既有方向一致，T1 建议的「优先级判定或文档化选择」双轨兑现。
- **两向用例真实钉死**（[test_p2_audit_script.py:431-487](../../campus_backend/tests/test_p2_audit_script.py#L431-L487)）：向 1（迁校在 a 位）+ 向 2（id 分配反转、迁校在 b 位）同一逻辑事实；断言 `tombstone == 2`（修复前向 1 恰为 1——**非恒真，精确命中旧缺陷**）、`manual_review == 0`、两会话 `invalidated_at` 已写且 `history_audit_state` 保持 pending（四态派生）、两 record `verdict == "tombstone"` 且 findings 同时含「迁校证据」与「证据缺失」——unknown 方证据项不因墓碑丢失（台账兜底保留）。**独立负控实证**：恢复旧逐方覆盖逻辑 → 仅本用例恰红（:464 `tombstone==2` 断言），三个单方既有用例（verified/tombstone/manual_review-only）仍绿——负控精确命中顺序依赖面而非误伤（cp+SHA256 恢复 `dbef66aa…` 对账一致、复绿、树干净）。
- **既有用例零回归**：`test_pending_to_verified`/`test_migration_writes_permanent_tombstone`/`test_unknown_user_manual_review_keeps_pending`/`test_only_approved_side_audited`/`test_evidence_files_written` 全部在两文件 58 例与全树复跑中通过。

### H4. S2 锚定 — ✅

- 新用例 `test_validate_rejects_fully_unlocked_lease`（[test_file_coordination.py:281-308](../../campus_backend/tests/test_file_coordination.py#L281-L308)）：锁文件存在但**无任何 flock 持有者**（直接 `os.open` 创建、进程未 acquire）+ `__new__` 构造 lease（FD 有效/身份相符/owner_pid 本进程/路径正确）→ 断言 `RuntimeError, match="无持有者"`——精确锚定分支①拒绝文案（[file_coordination.py:316](../../campus_backend/src/common/file_coordination.py#L316)），非泛 match。场景构造正确（T1 负控 1a 缺口的本义场景）。
- **锚定自证独立重做**：移除实现分支① → 本用例**恰红**（:303），同批「他人持锁」两用例仍绿（分支②拦截）——①②两分支现各被专属红锚定；恢复 SHA256 `6c8dac…` 对账一致、复绿、树干净。开发侧声称的自证闭环与本审独立重做等效成立。

### H5. S3/S4 兑现且无夹带 — ✅

- **S3**：[test_file_coordination.py:273-279](../../campus_backend/tests/test_file_coordination.py#L273-L279)——`fd_before = lease._fd` 记录 → `assert lease._fd == fd_before`（真实比较）+ `F_GETFD >= 0` 有效性补充断言；恒真自比消除。
- **S4**：[b5_audit_conversations.py:10-15](../../campus_backend/scripts/b5_audit_conversations.py#L10-L15)——用法块补 `OPENPYXL_DEFUSEDXML=True` 前缀 + 启动前提说明段（含「.env 未含该变量、必须显式传入、缺省拒绝属正确行为」）；仅 docstring/注释，**行为零变化**（`git diff` 证实该 hunk 无代码语句改动）。
- **无夹带**：src/ 零 diff（独立自核）；三文件 diff 逐 hunk 与四条建议一一对应，无超范围改动。

### H6. 独立复跑与负控汇总 — ✅

| 项 | 结果 |
| --- | --- |
| 两测试文件 | **58 passed**（预期 58；+2 恰为 S1/S2 新用例） |
| 全树 | **1329 passed / 0 failed / 0 skipped**（363.36s，`OPENPYXL_DEFUSEDXML=True TMPDIR=/tmp`，唯一 basetemp `/tmp/b5p2-review-r2.a7f1e2/pytest`；= 1327 + 2） |
| ruff | All checks passed（exit 0） |
| 负控 R2-S1 | 恢复旧逐方覆盖 → 混合两向用例恰红（:464），单方 3 用例仍绿；恢复对账 `dbef66aa…` 一致复绿 |
| 负控 R2-S2 | 移除分支① → 新用例恰红（:303），他人持锁 2 用例仍绿；恢复对账 `6c8dac…` 一致复绿 |
| 树状态 | 两次负控恢复后 `git status` 均 0 行 |

### H7. 边界与门禁（R2 重申）

1. 本复审通过≠合并授权；真实 MySQL/停写窗口端到端仍归 P2-b/int5，合入 int5 确认由主 agent 按批次流程向用户申请。
2. T1 的 §E 三项分账与 §G 门禁提示继续有效；S4 的运维前提（`OPENPYXL_DEFUSEDXML=True` 显式传入）已在脚本用法块固化为文档。
3. R2 评审证据：`/tmp/b5p2-review-r2.a7f1e2/`（两负控变异前备份 + SHA256、manifest 含负控数字与对账记录；不含凭据/邮箱/学号/消息内容）。
