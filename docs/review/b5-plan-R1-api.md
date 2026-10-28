# b5 计划审查 R1 · 契约与流程一致（计划文档审查）

_2026-10-27 · 审查对象：plan5 四件套 @ `4186d025`（总纲/双端任务卡/看板，对照需求分析、00-项目规范 v0.7、openapi.yaml、现有代码）· 审查 agent：独立实例（只读，未改动文件/索引/数据库/环境，未派子代理）· 方式：静态审查（未运行测试/数据库/接口）_

## 阻断

1. **G1/接力顺序矛盾**：总纲 :77（b5be 清零并入后 b5be2 接力检出）与 :82（双端 G1 后并入）冲突；规范 :195、:233、:271–272、:439 要求 G1=双端清零确认才并入。若双端含 b5be2 则 G1 前无法完成（其前置是 b5be 已并入集成）；若不含则 b5be2 并入无门禁。需用户批准分段门禁（G1 对象=b5be+b5fe；b5be2 凭据=T1 清零 + 第 6 步批次审查覆盖，合流点在联调前——b2be2 先例）。
2. **封禁即时性矛盾 + 算法反向**：总纲 :156–160/:159、:352 "事务内/立即生效" vs 任务卡 :83–85/:113–117 "commit 后拉黑 + 故障跳过"；ZRANGEBYSCORE(0,now) 取过期而非未过期（:73–80）；历史存量与并发登录漏网未覆盖。
3. **校区迁移 FK 阻断 + 单校区展示名冲突**：仅迁 users 即删校区（总纲 :196–200）；auth_applications.campus_id（model.py:340–343）与 products.campus_id FK 阻止删除；单校区 campus_id 应置空（需求 :222）而 recalc 只看 campus 非空（model.py:270–283）——与"保留绑定且无后缀"矛盾。
4. **认证驳回后无法重提**：计划 :145 "reject 用户认证态不变"；现状 submit 置 user.auth_status=pending（certification_service.py:85–98）、重提仅允许 unverified/rejected（:46–53）→ 驳回后用户停在 pending 永不能重提，违反需求 :102、:241 与计划 :323。reject 应同步置用户 rejected。
5. **trading 强下架与订单状态机冲突**：订单取消/超时/完成均要求商品 trading（order_service.py:240–265，0 行回滚）；restore→on_sale 可重复下单（NFR-10）。
6. **moderation 枚举漂移**：既有契约 handled（openapi.yaml:5160–5165），计划用 disposed（:170、:178）且禁改既有枚举未列迁移；处置后 disposed、restore 仅 pending→normal（任务卡 :126–130）→ 永不可达；前端 :88 期待恢复 normal；缺误报直接放行动作。

## 重要与建议

7. 导入错误码矛盾（总纲 6001 vs 接力卡 9001）+ 分号多校区 vs 单行单校区口径 + MAX_ROWS 超限未定义；
8. 自封禁 9003 不可达（先 404 吞掉）——校验链顺序调整；
9. 校区输入无 id（总纲 :196–200、:253–255）→ 不可识别既有/删除/新增；需 id + 归属校验；
10. 字段缺口：分类页"在售/全部"（FE :42）vs CategoryManageItem 仅 product_count（总纲 :260）；用户页"在售数"（FE :39）vs product_count 口径未定义；
11. 日志接力死锁：核心卡逐动作验收含 import（:64、:181–187、:230）但 import 在接力卡；record_admin_log target_type/id 非空 vs 导入只给 label/action/reason（接力卡 :64–65）；import 不在 target_type 契约（:231–233）；
12. FR-ADM-03 处置原因：删除无 body（总纲 :181–183）、restore 可无原因——与需求 :157 "填写处置原因并留痕"冲突；
13. 文件范围互斥：核心卡要求扩展 certification/user/school 等 service（:98–149、:173–175）但 :192–202、:232、:244 只允许五个存量文件；前端 :29、:46、:51 要求改 Dashboard/lazyPages/types 但 :82 只容两文件 + 文案——列完整白名单并用真实 `git diff --name-only` 验证；
14. 统计 GMV 口径（created_at + 当前状态快照会历史回退）需用户明确；CST GROUP BY 需钉死时区口径；
15. b5api 验收 "18 path" 应为 18 operation（约 16 path）；b5api 开工前置"并入 main"违反分支模型（规范 :326、:432–439）；
16. 测试以 fake 为主但迁移/Redis/FK/并发需真实环境验证——归属 int5 联调清单。

## 未判断

未实际运行测试/数据库/接口；未核验用户历史决策完整上下文；静态审查不保证穷尽。

**总体结论：不建议按现稿冻结契约或开工。核心阻断：G1 接力顺序、封禁即时保障、校区 FK/单校区语义、认证驳回重提、交易处置状态机、moderation 状态机。**
