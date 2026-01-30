# app/service/triage.py
from app.service.hf_department import DeptRecommender
from app.service.symptom_guard import is_invalid_symptom

# =========================
# config (MVP)
# =========================
DANGER_KEYWORDS = ["숨", "호흡", "가슴", "흉통", "마비", "의식", "경련"]

# 범위 밖(치과/안과/미용 등) -> 모델 호출 전 차단
OUT_OF_SCOPE_KEYWORDS = [
    "치아",
    "이빨",
    "치과",
    "눈",
    "시력",
    "안과",
    "성형",
    "미용",
    "코수술",
    "쌍꺼풀",
]

DEPARTMENTS = ["내과", "이비인후과", "피부과", "정형외과", "신경과"]

# --- MVP: 키워드 기반 최소 후처리(진단 X, 선택지 안정화 목적) ---
ORTHO_PARTS = ["발목", "무릎", "손목", "어깨", "팔", "다리", "허리", "목"]
ORTHO_SIGNS = [
    "부음",
    "붓",
    "통증",
    "아픔",
    "삠",
    "삐",
    "접질",
    "멍",
    "부종",
    "골절",
    "염좌",
]

DERM_SIGNS = [
    "가려움",
    "가렵",
    "발진",
    "두드러기",
    "물집",
    "진물",
    "피부",
    "각질",
    "홍반",
    "붉",
    "트러블",
]

# ⚠️ 위험 키워드(마비/의식/경련)는 risk에서 처리하므로
#    여기서는 '저림/두통/어지럼' 위주로만 사용
NEURO_SIGNS = ["저림", "찌릿", "감각", "어지", "두통", "어지럼", "현기증"]

# 기저질환/상태(증상 아님) -> 진료과 추천이 튈 수 있어서 입력 보완 유도
CHRONIC_CONDITION_KEYWORDS = [
    "고혈압",
    "당뇨",
    "고지혈증",
    "고콜레스테롤",
    "협심증",
    "심부전",
    "부정맥",
    "천식",
    "간질환",
    "신장질환",
]

dept_model = DeptRecommender()


def normalize_symptom(symptom: str) -> str:
    """MVP: 공백/띄어쓰기 차이로 결과 흔들림 최소화"""
    return (symptom or "").strip().replace(" ", "")


def is_out_of_scope(symptom_norm: str) -> bool:
    s = symptom_norm
    return any(k in s for k in OUT_OF_SCOPE_KEYWORDS)


def is_chronic_only(symptom_norm: str) -> bool:
    """
    MVP: '고혈압' 같은 기저질환/상태만 단독 입력된 경우를 완화.
    - '고혈압인데 두통' 처럼 증상이 같이 있으면 통과시키기 위해
      길이가 아주 짧거나(상태만) / 상태 키워드만 포함된 경우만 잡는다.
    """
    s = symptom_norm
    if not any(k in s for k in CHRONIC_CONDITION_KEYWORDS):
        return False

    # 상태 키워드 외 추가 단서가 거의 없는 경우만 "상태-only"로 간주
    # (MVP: 과하게 정교화하지 않음)
    short = len(s) <= 6
    has_symptom_hint = any(k in s for k in (ORTHO_SIGNS + DERM_SIGNS + NEURO_SIGNS))
    return short and (not has_symptom_hint)


def refine_departments(symptom_norm: str, departments: list[str]) -> list[str]:
    """
    MVP: HF 모델 결과를 그대로 노출하면 흔들릴 수 있어 최소 룰로 안정화 (의료 진단 X)
    """
    s = symptom_norm

    # 1) 근골격/외상 느낌(부위 + 부음/통증) -> 정형외과 단일
    is_ortho = any(p in s for p in ORTHO_PARTS) and any(k in s for k in ORTHO_SIGNS)
    if is_ortho:
        return ["정형외과"]

    # 2) 피부 키워드 -> 피부과 단일
    if any(k in s for k in DERM_SIGNS):
        return ["피부과"]

    # 3) 신경 키워드 -> 신경과 단일
    if any(k in s for k in NEURO_SIGNS):
        return ["신경과"]

    # 4) 그 외: 모델 결과 최대 2개
    return (departments or [])[:2]


def triage(symptom: str, q1_sudden: bool, q2_over_24h: bool):
    """
    의료 진단 X
    행동 시급성 판단 + 진료과 선택지(1~2개) 반환
    (병원 추천은 main.py에서 OSM로 채움)
    """

    # 0) 입력값 이상하면 즉시 종료 (모델 호출 X)
    if is_invalid_symptom(symptom):
        return {
            "risk": "⚪",
            "risk_desc": "증상 정보가 부족합니다",
            "guide": "증상을 더 구체적으로 입력해 주세요 (예: 위치/증상/기간).",
            "departments": [],
        }

    s = normalize_symptom(symptom)

    # 0-1) 범위 밖(치과/안과/미용 등) 입력이면 진료과는 비움 (폐쇄형 유지)
    if is_out_of_scope(s):
        # 위험도는 질문/키워드로만 판단 가능하니 그대로 계산하고, 진료과만 비움
        out_of_scope = True
    else:
        out_of_scope = False

    # 1) 위험도 분류
    has_danger_keyword = any(k in s for k in DANGER_KEYWORDS)

    if (q1_sudden and q2_over_24h) or has_danger_keyword:
        risk = "🔴"
        risk_desc = "행동이 더 시급할 수 있습니다"
        guide = "응급실 선택지를 포함해 빠른 확인을 고려해볼 수 있습니다"
    elif q2_over_24h:
        risk = "🟡"
        risk_desc = "지속 여부를 고려해볼 수 있습니다"
        guide = "가까운 시간대에 진료 가능 옵션을 우선으로 고려해볼 수 있습니다"
    else:
        risk = "🟢"
        risk_desc = "비교적 급하지 않을 수 있습니다"
        guide = "증상 변화가 있으면 진료 옵션을 고려해볼 수 있습니다"

    # 2) 진료과 추천 (폐쇄형 유지 + 범위밖/기저질환-only 차단)
    if out_of_scope:
        departments = []
    elif is_chronic_only(s):
        departments = []
        # 진단/지시형 표현 금지: "고려해볼 수 있습니다"로 유도
        guide = (
            "기저질환 정보만으로는 현재 증상 판단이 어려울 수 있습니다. "
            "지금 불편한 증상(예: 두통/어지럼/가슴 답답함 등)을 함께 입력해보는 것을 고려해볼 수 있습니다"
        )
    else:
        raw_departments = dept_model.recommend(s, top_k=2)
        # 안전: 고정 범위 밖이 섞일 가능성 낮지만, 혹시 몰라 필터
        raw_departments = [d for d in raw_departments if d in DEPARTMENTS]
        departments = refine_departments(s, raw_departments)

    return {
        "risk": risk,
        "risk_desc": risk_desc,
        "guide": guide,
        "departments": departments,
    }
