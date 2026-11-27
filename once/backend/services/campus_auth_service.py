class CampusAuthService:
    def verify(self, campus_no: str, campus_name: str, real_name: str) -> dict:
        raise NotImplementedError


class MockCampusAuthService(CampusAuthService):
    REJECT_PREFIX = ("000",)

    def verify(self, campus_no, campus_name, real_name):
        if campus_no.startswith(self.REJECT_PREFIX):
            return {"ok": False, "reason": "学号无法通过校园身份核验，请核对后重试"}
        return {"ok": True, "reason": None}


campus_auth = MockCampusAuthService()