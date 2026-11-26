"""敏感词静态词表与子串匹配纯函数（FR-ADM-04；批次计划决策点 6）。

**词库静态内置，管理界面（词库增删）属范围外（YAGNI，决策点 6）**：词表
为本模块 ``WORDS`` 常量，采用精简无害校园演示词（校园禁售示例 / 站外导流
/ 交易不文明），不落库、不读配置、零 IO。``match`` 为纯函数（无 IO、无项目内
依赖），发布/编辑挂钩点仅在 ``product_service.create`` / ``update_product``
两处——命中即 ``moderation_status="pending_review"``（商品照常上架，不拦截
发布），命中词列表仅写结构化日志（不入库、不进响应，避免向发布者泄露词库）。
"""

# 敏感词表（精简无害演示口径；tuple 保序、去重由 match 保证）。三类各取若干：
# 校园禁售示例 / 站外广告导流 / 交易不文明。词面均为普通子串，不做分词与变体归一
# （简单子串匹配是钉死的实现口径——`match` docstring）。
WORDS: tuple[str, ...] = (
    # 校园禁售 / 违规演示词
    "违禁品示例",
    "违规电器",
    "代写论文",
    "替考代考",
    # 站外广告 / 导流
    "加微信",
    "加VX",
    "加QQ",
    "兼职刷单",
    "代购刷单",
    "低价引流",
    # 交易不文明演示词
    "恶意差评",
    "拉黑跑路",
)


def match(text: str) -> list[str]:
    """简单子串匹配：返回 ``text`` 命中的词表条目（去重、按词表顺序保序）。

    纯函数（无 IO、无项目内依赖）：逐词 ``in`` 判断即命中，不做分词 /
    变体归一 / 大小写折叠（中文词面无大小写语义，英文类词按字面大小写
    精确匹配——实现口径钉死，变异测试以此为判据）。命中即标记
    （``moderation_status="pending_review"``），不拦截发布。
    """
    hits: list[str] = []
    for word in WORDS:
        if word in text and word not in hits:
            hits.append(word)
    return hits
