import re

JAMO_ONLY_RE = re.compile(r"^[ㄱ-ㅎㅏ-ㅣ]+$")
ONLY_SYMBOL_RE = re.compile(r"^[^0-9A-Za-z가-힣]+$")
HAS_HANGUL_RE = re.compile(r"[가-힣]")

# MVP: 의미없는 플레이스홀더 입력 차단
PLACEHOLDERS = {"test", "테스트", "asdf", "qwer", "ㅁㄴㅇㄹ"}


def is_invalid_symptom(symptom: str) -> bool:
    s = (symptom or "").strip()
    s_norm = s.replace(" ", "").lower()

    if len(s) < 2:
        return True

    if s_norm in PLACEHOLDERS:
        return True

    if JAMO_ONLY_RE.match(s):
        return True

    if ONLY_SYMBOL_RE.match(s):
        return True

    # MVP: 최소한 한글 음절이 1개 이상은 있어야 "증상"으로 간주
    # (test / hello 같은 입력 방지)
    if not HAS_HANGUL_RE.search(s):
        return True

    meaningful = sum(("가" <= ch <= "힣") or ch.isdigit() for ch in s)
    if meaningful < 2:
        return True

    return False
