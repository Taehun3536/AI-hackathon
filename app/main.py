# app/main.py
import math
from typing import List, Optional

import httpx
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from app.service.triage import triage

app = FastAPI(
    title="AI Health Triage MVP",
    description="사용자 증상 1줄 + 고정 질문 2개를 받아 행동 시급성 판단 결과를 반환합니다.",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


# =========================
# Triage
# =========================
class TriageRequest(BaseModel):
    symptom: str
    q1_sudden: bool
    q2_over_24h: bool


class TriageResponse(BaseModel):
    risk: str
    risk_desc: str
    guide: str
    departments: List[str]


@app.post("/triage", response_model=TriageResponse)
def triage_api(req: TriageRequest):
    return triage(req.symptom, req.q1_sudden, req.q2_over_24h)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/favicon.ico")
def favicon():
    return {"ok": True}


# =========================
# OSM Nearby Hospitals
# =========================
OVERPASS_URL = "https://overpass-api.de/api/interpreter"

DEPT_KEYWORDS = {
    "내과": ["내과"],
    "이비인후과": ["이비인후과", "ENT"],
    "피부과": ["피부과"],
    "정형외과": ["정형외과", "관절", "척추"],
    "신경과": ["신경과", "신경", "두통", "어지럼"],
}
GENERAL_HINTS = ["병원", "의료원", "종합", "대학", "센터", "클리닉"]
OUT_OF_SCOPE_HOSPITAL_NAME_HINTS = [
    "안과",
    "치과",
    "성형",
    "한의원",
    "산부인과",
    "비뇨기과",
]


class NearbyHospitalItem(BaseModel):
    name: str
    distance_km: float
    address: str = ""
    lat: float
    lng: float
    type: str = ""  # hospital/clinic/doctors
    has_er: bool = False
    match_score: int = 0


class NearbyHospitalsResponse(BaseModel):
    source: str
    radius_m: int
    items: List[NearbyHospitalItem]


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    R = 6371.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = math.sin(dlat / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlon / 2) ** 2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return R * c


def _is_er(tags: dict) -> bool:
    name = tags.get("name") or ""
    if tags.get("emergency") == "yes":
        return True
    if ("응급" in name) or ("ER" in name.upper()):
        return True
    return False


def _match_score(name: str, departments: List[str]) -> int:
    score = 0
    if any(h in name for h in GENERAL_HINTS):
        score += 1

    if any(x in name for x in OUT_OF_SCOPE_HOSPITAL_NAME_HINTS):
        score -= 5

    for dept in (departments or [])[:2]:
        kws = DEPT_KEYWORDS.get(dept, [dept])
        if any(k in name for k in kws):
            score += 3

    return score


@app.get("/nearby-hospitals", response_model=NearbyHospitalsResponse)
async def nearby_hospitals(
    lat: float = Query(...),
    lng: float = Query(...),
    radius_m: int = Query(1500, ge=300, le=5000),
    limit: int = Query(3, ge=1, le=10),
    departments: Optional[str] = Query(
        None, description="comma separated, e.g. 정형외과,신경과"
    ),
    risk: Optional[str] = Query(None, description="🟢/🟡/🔴"),
):
    dept_list: List[str] = []
    if departments:
        dept_list = [d.strip() for d in departments.split(",") if d.strip()]

    query = f"""
    [out:json][timeout:12];
    (
      node(around:{radius_m},{lat},{lng})["amenity"="hospital"];
      way(around:{radius_m},{lat},{lng})["amenity"="hospital"];
      node(around:{radius_m},{lat},{lng})["amenity"="clinic"];
      way(around:{radius_m},{lat},{lng})["amenity"="clinic"];
      node(around:{radius_m},{lat},{lng})["amenity"="doctors"];
      way(around:{radius_m},{lat},{lng})["amenity"="doctors"];
    );
    out center tags;
    """

    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            r = await client.post(
                OVERPASS_URL,
                content=query,
                headers={"Content-Type": "text/plain; charset=utf-8"},
            )
            r.raise_for_status()
            data = r.json()
    except Exception:
        raise HTTPException(status_code=502, detail="OSM(Overpass) 조회에 실패했습니다")

    items: List[NearbyHospitalItem] = []

    for el in data.get("elements", []):
        tags = el.get("tags") or {}
        name = tags.get("name") or "이름 없음"

        if el.get("type") == "node":
            el_lat = el.get("lat")
            el_lng = el.get("lon")
        else:
            center = el.get("center") or {}
            el_lat = center.get("lat")
            el_lng = center.get("lon")

        if el_lat is None or el_lng is None:
            continue

        dist_km = haversine_km(lat, lng, float(el_lat), float(el_lng))
        has_er = _is_er(tags)
        score = _match_score(name, dept_list)

        address = (
            tags.get("addr:full")
            or " ".join(
                filter(
                    None,
                    [
                        tags.get("addr:city"),
                        tags.get("addr:district"),
                        tags.get("addr:street"),
                        tags.get("addr:housenumber"),
                    ],
                )
            ).strip()
        )

        items.append(
            NearbyHospitalItem(
                name=name,
                distance_km=round(dist_km, 2),
                address=address,
                lat=float(el_lat),
                lng=float(el_lng),
                type=tags.get("amenity", "") or "",
                has_er=has_er,
                match_score=score,
            )
        )

    # ✅ 진료과 힌트 점수 우선 → 거리
    items.sort(key=lambda x: (-x.match_score, x.distance_km))

    picked = items[: max(limit, 3)]
    if (risk or "") == "🔴":
        er_item = next((x for x in picked if x.has_er), None)
        if er_item:
            picked = [x for x in picked if x is not er_item]
            picked = picked[: (limit - 1)] + [er_item]

    return NearbyHospitalsResponse(
        source="OpenStreetMap", radius_m=radius_m, items=picked[:limit]
    )
