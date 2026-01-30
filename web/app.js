// web/app.js
const API_BASE = "http://127.0.0.1:8000";

const state = {
  step: 1, // 1: 입력, 2: Q1, 3: Q2, 4: 결과
  symptom: "",
  q1_sudden: null,
  q2_over_24h: null,
  result: null,
  loading: false, // triage 로딩
  error: null,

  // OSM nearby hospitals
  nearby: {
    loading: false,
    error: null,
    data: null, // { source, radius_m, items: [...] }
  },
};

const $app = document.getElementById("app");

function escapeHtml(s) {
  return String(s || "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function resetFlowKeepSymptom() {
  state.step = 2;
  state.q1_sudden = null;
  state.q2_over_24h = null;
  state.result = null;
  state.loading = false;
  state.error = null;
  state.nearby = { loading: false, error: null, data: null };
}

function resetAll() {
  state.step = 1;
  state.symptom = "";
  state.q1_sudden = null;
  state.q2_over_24h = null;
  state.result = null;
  state.loading = false;
  state.error = null;
  state.nearby = { loading: false, error: null, data: null };
}

async function postTriage() {
  const payload = {
    symptom: state.symptom,
    q1_sudden: state.q1_sudden,
    q2_over_24h: state.q2_over_24h,
  };

  const res = await fetch(`${API_BASE}/triage`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });

  if (!res.ok) {
    const msg = await res.text();
    throw new Error(msg || "요청에 실패했습니다.");
  }
  return await res.json();
}

// -----------------------------
// Time helper (18시 기준)
// -----------------------------
function isAfter18Local() {
  return new Date().getHours() >= 18;
}

// -----------------------------
// Geolocation + OSM Nearby
// -----------------------------
function getCurrentPosition() {
  return new Promise((resolve, reject) => {
    if (!navigator.geolocation) {
      reject(new Error("이 브라우저는 위치 기능을 지원하지 않습니다."));
      return;
    }
    navigator.geolocation.getCurrentPosition(resolve, reject, {
      enableHighAccuracy: true,
      timeout: 8000,
      maximumAge: 0,
    });
  });
}

async function fetchNearbyHospitalsOSM({
  limit = 3,
  radius_m = 2000,
  departments = [],
  risk = "",
} = {}) {
  const pos = await getCurrentPosition();
  const lat = pos.coords.latitude;
  const lng = pos.coords.longitude;

  const deptParam = (departments || []).join(",");

  const url =
    `${API_BASE}/nearby-hospitals` +
    `?lat=${encodeURIComponent(lat)}` +
    `&lng=${encodeURIComponent(lng)}` +
    `&radius_m=${encodeURIComponent(radius_m)}` +
    `&limit=${encodeURIComponent(limit)}` +
    `&departments=${encodeURIComponent(deptParam)}` +
    `&risk=${encodeURIComponent(risk)}`;

  const res = await fetch(url);
  if (!res.ok) {
    const msg = await res.text();
    throw new Error(msg || "내 주변 병원 조회에 실패했습니다.");
  }
  return await res.json();
}

/**
 * ✅ 자동 로딩: 결과 화면 렌더 "후"에만 실행
 * ✅ triage UX를 막지 않기 위해 절대 await로 묶지 않는다
 */
function loadNearbyHospitalsAutoIfPossible() {
  if (!state.result || state.result.risk === "⚪") return;
  if (state.nearby.data || state.nearby.loading) return;

  state.nearby = { loading: true, error: null, data: null };
  render();

  fetchNearbyHospitalsOSM({
    limit: 3,
    radius_m: 2000,
    departments: state.result.departments || [],
    risk: state.result.risk || "",
  })
    .then((data) => {
      state.nearby = { loading: false, error: null, data };
      render();
    })
    .catch((e) => {
      state.nearby = {
        loading: false,
        error: e?.message || "오류가 발생했습니다.",
        data: null,
      };
      render();
    });
}

function onClickNearbyHospitals() {
  if (!state.result || state.result.risk === "⚪") return;
  if (state.nearby.loading) return;

  state.nearby = { loading: true, error: null, data: null };
  render();

  fetchNearbyHospitalsOSM({
    limit: 3,
    radius_m: 2000,
    departments: state.result.departments || [],
    risk: state.result.risk || "",
  })
    .then((data) => {
      state.nearby = { loading: false, error: null, data };
      render();
    })
    .catch((e) => {
      state.nearby = {
        loading: false,
        error: e?.message || "오류가 발생했습니다.",
        data: null,
      };
      render();
    });
}

// -----------------------------
// View helpers
// -----------------------------
function riskKey(risk) {
  if (risk === "🟢") return "ok";
  if (risk === "🟡") return "warn";
  if (risk === "🔴") return "danger";
  return "neutral"; // ⚪ 포함
}

function riskBadge(risk) {
  const map = {
    "🟢": { cls: "badge ok", label: "낮음" },
    "🟡": { cls: "badge warn", label: "중간" },
    "🔴": { cls: "badge danger", label: "높음" },
    "⚪": { cls: "badge neutral", label: "입력 부족" },
  };
  const x = map[risk] || { cls: "badge neutral", label: "안내" };
  return `<span class="${x.cls}">${escapeHtml(risk)} ${escapeHtml(x.label)}</span>`;
}

function renderDepartments(depts) {
  if (!depts || !depts.length) return `<span class="muted">-</span>`;
  return depts.map((d) => `<span class="pill">${escapeHtml(d)}</span>`).join("");
}

/**
 * ✅ OSM "내 주변 병원" 섹션
 * - 18시 이후: ER(has_er=true)만 "현재 방문 가능" 그룹으로, 나머지는 "다음날"로 표시
 * - OSM은 open_now를 알기 어렵기 때문에 MVP 기준으로 ER만 사용
 */
function renderNearbyHospitalsSection() {
  if (!state.result || state.result.risk === "⚪") return "";

  const n = state.nearby;
  const after18 = isAfter18Local();

  const head = `
    <div class="section">
      <div class="label">4) 내 주변 병원 (참고용, OSM)</div>
      <p class="hint">
        현재 위치 기준으로 가까운 병원 목록입니다. 병원 선택은 사용자 판단에 따릅니다.
      </p>
  `;

  if (n.loading) {
    return (
      head +
      `
      <div class="box">
        <div class="muted">불러오는 중...</div>
      </div>
    </div>`
    );
  }

  if (n.error) {
    return (
      head +
      `
      <div class="box">
        <div class="warn">${escapeHtml(n.error)}</div>
        <div class="row">
          <button class="btn secondary" id="btn-nearby-retry">다시 조회</button>
        </div>
      </div>
    </div>`
    );
  }

  if (!n.data) {
    return (
      head +
      `
      <div class="box">
        <div class="muted">위치 권한 허용 후, 목록을 확인할 수 있습니다.</div>
        <div class="row">
          <button class="btn" id="btn-nearby">내 주변 병원 불러오기</button>
        </div>
      </div>
    </div>`
    );
  }

  const items = n.data.items || [];
  if (items.length === 0) {
    return (
      head +
      `
      <div class="box">
        <div class="muted">근처에 검색된 병원이 없을 수 있습니다.</div>
        <div class="row">
          <button class="btn secondary" id="btn-nearby-retry">다시 조회</button>
        </div>
      </div>
    </div>`
    );
  }

  const renderItem = (it) => {
    const addr = it.address
      ? `<div class="meta">${escapeHtml(it.address)}</div>`
      : `<div class="meta muted">주소 정보 없음</div>`;

    const er = it.has_er ? `<span class="badge mini">ER</span>` : "";
    const dist = `<span class="badge mini">${escapeHtml(it.distance_km)}km</span>`;

    return `
      <div class="item">
        <div class="title">
          ${escapeHtml(it.name)}
          <span class="right">
            ${dist}
            ${er}
          </span>
        </div>
        ${addr}
      </div>
    `;
  };

  if (after18) {
    const now = items.filter((x) => !!x.has_er);
    const tomorrow = items.filter((x) => !x.has_er);

    return (
      head +
      `
      <div class="box">
        <div class="hint">18시 이후일 수 있어, ER 표시 병원은 “현재 방문 가능” 참고로 분리했습니다.</div>
      </div>

      <div class="subhead">현재 방문 가능 (ER)</div>
      <div class="kv">
        ${
          now.length
            ? now.map(renderItem).join("")
            : `<div class="muted">ER로 표시된 병원이 없을 수 있습니다.</div>`
        }
      </div>

      <div class="subhead">다음날 방문 선택지</div>
      <div class="kv">
        ${
          tomorrow.length
            ? tomorrow.map(renderItem).join("")
            : `<div class="muted">표시할 항목이 없을 수 있습니다.</div>`
        }
      </div>

      <div class="row">
        <button class="btn secondary" id="btn-nearby-retry">다시 조회</button>
      </div>
    </div>`
    );
  }

  const list = items.map(renderItem).join("");
  return (
    head +
    `
      <div class="kv">
        ${list}
      </div>
      <div class="row">
        <button class="btn secondary" id="btn-nearby-retry">다시 조회</button>
      </div>
    </div>`
  );
}

// -----------------------------
// UI (Step-based)
// -----------------------------
function render() {
  let html = "";

  // STEP 1: 입력
  if (state.step === 1) {
    html = `
      <div class="card">
        <div class="section">
          <div class="label">증상 입력</div>
          <div class="hint">예: 발목 부음, 허리 통증, 두통 등</div>
          <textarea id="symptom" placeholder="지금 느끼는 증상을 입력해 주세요">${escapeHtml(
            state.symptom
          )}</textarea>
          ${
            state.error
              ? `<div class="warn" style="margin-top:8px;">${escapeHtml(state.error)}</div>`
              : ""
          }
          <div class="row">
            <button id="btn-next" class="btn">다음</button>
          </div>
        </div>
      </div>
    `;
  }

  // STEP 2: Q1
  if (state.step === 2) {
    html = `
      <div class="card">
        <div class="section">
          <div class="label">추가 질문 1/2</div>
          <div class="pill">입력한 증상: ${escapeHtml(state.symptom)}</div>

          <hr class="sep" />

          <div class="hint">증상이 갑자기 시작했나요? (O/X)</div>
          <div class="row choice">
            <button id="btn-q1-o" class="btn">O</button>
            <button id="btn-q1-x" class="btn secondary">X</button>
          </div>

          <div class="row">
            <button id="btn-back" class="btn secondary">이전</button>
          </div>
        </div>
      </div>
    `;
  }

  // STEP 3: Q2
  if (state.step === 3) {
    const isBusy = state.loading;
    html = `
      <div class="card">
        <div class="section">
          <div class="label">추가 질문 2/2</div>
          <div class="pill">입력한 증상: ${escapeHtml(state.symptom)}</div>
          <div class="pill">Q1: ${state.q1_sudden ? "O" : "X"}</div>

          <hr class="sep" />

          <div class="hint">24시간 이상 지속되거나 점점 심해지고 있나요? (O/X)</div>
          <div class="row choice">
            <button id="btn-q2-o" class="btn" ${isBusy ? "disabled" : ""}>O</button>
            <button id="btn-q2-x" class="btn secondary" ${isBusy ? "disabled" : ""}>X</button>
          </div>

          ${
            isBusy
              ? `<div class="box" style="margin-top:10px;"><div class="muted">결과 계산 중...</div></div>`
              : ""
          }

          <div class="row">
            <button id="btn-back" class="btn secondary" ${isBusy ? "disabled" : ""}>이전</button>
          </div>
        </div>
      </div>
    `;
  }

  // STEP 4: 결과
  if (state.step === 4) {
    const r = state.result;
    const key = riskKey(r?.risk);
    const riskTextCls = `risk-text ${key}`;

    const riskLine = r
      ? `${riskBadge(r.risk)} <span class="${riskTextCls}">${escapeHtml(r.risk_desc)}</span>`
      : "-";

    const guideLine = r ? `<span class="${riskTextCls}">${escapeHtml(r.guide)}</span>` : "-";
    const depts = r?.departments || [];

    const chooseLine =
      r && r.risk === "⚪"
        ? "증상을 조금 더 구체적으로 입력하면, 다음 단계(질문/결과)를 확인할 수 있습니다."
        : "시간대, 거리, 진료과를 기준으로 접근하기 쉬운 선택지부터 비교해볼 수 있습니다.";

    const caution =
      "이 결과는 의료 진단이 아니며, 의사결정 보조를 위한 참고 정보입니다. 증상이 악화되거나 새로운 증상이 나타나면 의료 전문가의 확인을 고려해 주세요.";

    html = `
      <div class="card">
        <div class="section">
          <div class="label">결과</div>

          <div class="pill">입력한 증상: ${escapeHtml(state.symptom)}</div>

          <hr class="sep" />

          <div class="label">1) 현재 상태 (참고)</div>
          <div class="risk">${riskLine}</div>

          <hr class="sep" />

          <div class="label">2) 지금 참고할 수 있는 안내</div>
          <p class="riskline">${guideLine}</p>

          <hr class="sep" />

          <div class="label">3) 고려해볼 수 있는 진료과</div>
          <div>${renderDepartments(depts)}</div>

          ${renderNearbyHospitalsSection()}

          <hr class="sep" />

          <div class="label">5) 안내</div>
          <p class="riskline">${escapeHtml(chooseLine)}</p>

          <hr class="sep" />

          <div class="label">6) 주의사항</div>
          <p class="riskline">${escapeHtml(caution)}</p>

          <div class="row" style="margin-top:12px;">
            <button id="btn-restart" class="btn secondary">처음으로</button>
          </div>
        </div>
      </div>
    `;
  }

  $app.innerHTML = html;

  // bind events
  if (state.step === 1) {
    document.getElementById("symptom")?.addEventListener("input", (e) => {
      state.symptom = e.target.value;
    });

    document.getElementById("btn-next")?.addEventListener("click", () => {
      state.error = null;
      const s = (state.symptom || "").trim();
      if (s.length < 1) {
        state.error = "증상을 입력해 주세요.";
        render();
        return;
      }
      resetFlowKeepSymptom();
      render();
    });
  }

  if (state.step === 2) {
    document.getElementById("btn-q1-o")?.addEventListener("click", () => {
      state.q1_sudden = true;
      state.step = 3;
      render();
    });
    document.getElementById("btn-q1-x")?.addEventListener("click", () => {
      state.q1_sudden = false;
      state.step = 3;
      render();
    });
    document.getElementById("btn-back")?.addEventListener("click", () => {
      state.step = 1;
      render();
    });
  }

  if (state.step === 3) {
    document.getElementById("btn-q2-o")?.addEventListener("click", () => {
      state.q2_over_24h = true;
      runTriage();
    });
    document.getElementById("btn-q2-x")?.addEventListener("click", () => {
      state.q2_over_24h = false;
      runTriage();
    });
    document.getElementById("btn-back")?.addEventListener("click", () => {
      state.step = 2;
      render();
    });
  }

  if (state.step === 4) {
    document.getElementById("btn-restart")?.addEventListener("click", () => {
      resetAll();
      render();
    });

    document.getElementById("btn-nearby")?.addEventListener("click", onClickNearbyHospitals);
    document.getElementById("btn-nearby-retry")?.addEventListener("click", onClickNearbyHospitals);
  }
}

async function runTriage() {
  try {
    state.loading = true;
    state.error = null;
    render();

    const data = await postTriage();

    state.result = data;
    state.step = 4;
    state.loading = false;
    render();

    // ✅ 여기서 await 제거: 결과 화면은 즉시, OSM은 별도 로딩
    loadNearbyHospitalsAutoIfPossible();
  } catch (e) {
    state.loading = false;
    state.error = e?.message || "오류가 발생했습니다.";
    state.step = 1;
    render();
  }
}

render();
