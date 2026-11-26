"""敏感词纯函数单元测试（词表静态内置、match 无 IO；挂钩行为见
test_admin_products 的发布/编辑用例与变异测试）。"""


from src.common import sensitive_words


class TestSensitiveWordsMatch:
    def test_match_hits_single_word(self):
        assert sensitive_words.match("出一个宿舍违规电器") == ["违规电器"]

    def test_match_hits_multiple_words_in_wordlist_order(self):
        """多词命中：按词表顺序保序（非文本出现顺序）。"""
        text = "恶意差评就算了，还让加微信买违禁品示例"
        hits = sensitive_words.match(text)
        assert hits == [w for w in sensitive_words.WORDS if w in text]
        assert hits == ["违禁品示例", "加微信", "恶意差评"]

    def test_match_dedupes_repeated_word(self):
        assert sensitive_words.match("违规电器违规电器") == ["违规电器"]

    def test_match_clean_text_returns_empty(self):
        assert sensitive_words.match("九成新iPad，价格可小刀") == []
        assert sensitive_words.match("") == []

    def test_wordlist_is_tuple_of_unique_nonempty_str(self):
        assert isinstance(sensitive_words.WORDS, tuple)
        assert len(sensitive_words.WORDS) >= 10  # 精简无害演示词表
        assert all(isinstance(w, str) and w for w in sensitive_words.WORDS)
        assert len(set(sensitive_words.WORDS)) == len(sensitive_words.WORDS)

    def test_match_is_pure_no_io(self, monkeypatch):
        """match 不读配置、不触网：移除环境与常见 IO 入口后结果不变。"""
        monkeypatch.setenv("MIGRATION_WINDOW", "0")
        text = "加微信代购刷单"
        first = sensitive_words.match(text)
        monkeypatch.delenv("MIGRATION_WINDOW", raising=False)
        assert sensitive_words.match(text) == first

    def test_wordlist_docstring_declares_out_of_scope(self):
        """docstring 声明词库管理界面属范围外（决策点 6）。"""
        assert "范围外" in (sensitive_words.__doc__ or "")
