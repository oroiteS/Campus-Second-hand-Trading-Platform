from models import SensitiveWord


class SensitiveWordService:
    def _hit_all(self, text, action=None):
        words = []
        for w in SensitiveWord.query.all():
            if action and w.action != action:
                continue
            if w.word in text:
                words.append({"word": w.word, "category": w.category, "action": w.action})
        return words

    def check(self, text, category=None):
        blocked = []
        for hit in self._hit_all(text):
            if hit["action"] == "block":
                if category is None or hit["category"] == category:
                    blocked.append(hit["word"])
        if blocked:
            return {"blocked": True, "words": blocked}
        return {"blocked": False, "words": []}

    def warn(self, text):
        return [h for h in self._hit_all(text, action="warn")]


sensitive = SensitiveWordService()