import "./style.css";
import { createReplayScene } from "./scene.js";
import { mountLibrary } from "./library.js";

const $ = (s) => document.querySelector(s);
const escape = (s) =>
  String(s ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const percent = (n) => `${Math.round(Number(n || 0) * 100)}%`;
const stamp = (s) =>
  `${Math.floor(s / 60)}:${(s % 60).toFixed(1).padStart(4, "0")}`;
const names = { B: "기억 없음", C: "memory.md", D: "AutoRAG" };
const stepNames = ["Library", "Recover", "Generalize"];
const descriptions = [
  "실패도, 다음 시도의 기억이 됩니다.",
  "같은 실패 상황, 서로 다른 세 가지 기억.",
  "캔의 경험이 처음 보는 생수병에도 도움이 될까요?",
];
let data,
  scene,
  libraryPromise,
  modal,
  step = 0,
  condition = "D",
  caseIndex = 0,
  rollout = null,
  time = 0,
  playing = false,
  ready = false,
  speed = 1,
  phase = "idle",
  phaseProgress = 0,
  loadId = 0,
  last = performance.now(),
  evidenceIndex = -1;
const cache = new Map();
$("#app").innerHTML = `
<header class="topbar"><a class="wordmark" href="#">WEMINE<span> / </span>MEMORY LAB</a><div class="top-meta"><span class="record-dot"></span><span>정답 좌표 · gpt-6-luna 기록</span><a href="https://github.com/Sehyeogkim/QWEN_Hackathon" target="_blank" rel="noreferrer" class="repo-link">GitHub ↗</a><button id="library-open" class="button quiet">기억 사서함 <span id="card-count">—</span></button></div></header>
<main><section class="intro"><div><p class="eyebrow">BUILD WITH QWEN · AUTORAG HACKATHON</p><h1>Robots fail. <span>They don't have to forget.</span></h1><p class="subtitle">실패·복구 경험을 검색하는 로봇 기억 층</p></div><div class="intro-note">실제 LIBERO 기록 재생<br><strong>Library → Recover → Generalize</strong></div></section>
<nav class="steps" aria-label="데모 단계">${stepNames.map((s, i) => `<button class="step ${i === 0 ? "active" : ""}" data-step="${i}" aria-current="${i === 0 ? "step" : "false"}"><span class="step-number">0${i + 1}</span><span>${s}<small>${["경험을 모으다", "실패에서 회복하다", "새로운 물체를 만나다"][i]}</small></span><span class="step-arrow">↗</span></button>`).join("")}</nav>
<div class="section-heading"><div><span class="eyebrow" id="chapter">01 / LIBRARY</span><h2 id="step-description">${descriptions[0]}</h2></div><div class="step-switch"><button id="previous" aria-label="이전 단계">←</button><button id="next" aria-label="다음 단계">→</button></div></div>
<div class="workspace"><section class="viewer-panel" aria-label="로봇 기록 재생"><div class="viewer-toolbar"><div class="viewer-title"><span class="record-dot"></span><span id="task-title">LIBERO · task 0</span></div><button id="camera-reset" class="button quiet small">⌖ 기본 시점</button></div><div id="scene"><div class="scene-loading" id="scene-loading"><div class="spinner"></div><span>기록과 장면 준비 중</span></div></div><div class="viewer-overlay"><span class="badge" id="phase-label">기록 준비</span><span class="badge outcome" id="outcome">기록 로딩 중</span></div><div class="transport"><button id="play" class="button primary" disabled>한 묶음 공급</button><button id="reset" class="button quiet" aria-label="처음으로">↺</button><div class="timeline"><input id="seek" type="range" min="0" max="1" step="0.05" value="0" aria-label="기록 시간"><div><span id="time">0:00.0</span><span id="duration">0:00.0</span></div></div><label class="speed-label"><span class="sr-only">재생 속도</span><select id="speed">${[0.5, 1, 2, 4].map((s) => `<option value="${s}" ${s === 1 ? "selected" : ""}>${s}×</option>`).join("")}</select></label></div><div class="viewer-foot"><span id="record-id">기록을 불러오는 중</span><span>A · 목표 수거 / B · 나머지 수거</span></div><div id="error" role="alert" hidden></div></section>
<aside class="evidence-panel"><div class="panel-heading"><span class="eyebrow">EXPERIMENT NOTEBOOK</span><span class="tag">실측 기록</span></div><div id="selection"></div><div id="evidence" aria-live="polite"></div></aside></div>
<section class="metrics-strip" id="metrics" aria-label="기억 데이터 구성"></section>
<details class="results" id="results-panel"><summary><span>비교 실험 결과 <small>조건과 표본 수를 함께 확인하세요</small></span><span>＋</span></summary><div id="results"></div></details>
<section class="provenance"><div><span class="eyebrow">ABOUT THIS DEMO</span><h2>기억은 남기고, 근거는 구분합니다.</h2></div><div><p>이 화면은 맥미니에서 생성한 원본 qpos·실패·검색 기록을 재생합니다. 공급·배출 표시는 시연용이며 실제 로봇 제어가 아닙니다.</p><p>여기에 포함된 비교 실험은 <strong>gpt-6-luna · 시뮬레이터 정답 좌표</strong> 조건입니다. 진행 중인 Qwen·지각 기반 실험의 결과로 해석하지 않습니다. 기억 증가에 따른 개선과 새로운 물체로의 전이는 제한된 실험 범위에서 비교합니다.</p><p class="muted">UI 코드는 2026.12.10 13:00 KST 이후 새로 작성했습니다. 기존 장면·모델·기록 데이터를 재사용했습니다.</p></div></section><footer><span>WEMINE × Qwen / Robot Episodic Memory</span><span>Space 재생 · ← → 단계 이동</span></footer></main>`;

function showError(e) {
  $("#error").hidden = false;
  $("#error").textContent = `불러오지 못했습니다: ${e.message || e}`;
  $("#scene-loading").hidden = true;
}
function onStatus(message) {
  $("#scene-loading span").textContent = message;
}
async function json(url) {
  const r = await fetch(url);
  if (!r.ok) throw Error(`${url}: HTTP ${r.status}`);
  return r.json();
}
function chooseDefaultCase() {
  const i = data.compare.cases.findIndex((c) => c.success?.D && !c.success?.B);
  caseIndex = Math.max(0, i);
}
function selectedCase() {
  return data.compare.cases[caseIndex];
}
function currentRid() {
  if (step === 0)
    return data.index.find((x) => x.success)?.rid || data.index[0]?.rid;
  if (step === 1) return selectedCase()?.rollouts?.[condition];
  const v = data.generalize.rollouts?.[condition];
  return typeof v === "string" ? v : v?.file;
}
function resultRows() {
  return step === 2 ? data.generalize.results.rows : data.compare.results.rows;
}
function setStep(i) {
  if (!data) return;
  step = (i + 3) % 3;
  playing = false;
  $("#chapter").textContent = `0${step + 1} / ${stepNames[step].toUpperCase()}`;
  $("#step-description").textContent = descriptions[step];
  document.querySelectorAll("[data-step]").forEach((b) => {
    b.classList.toggle("active", +b.dataset.step === step);
    b.setAttribute("aria-current", +b.dataset.step === step ? "step" : "false");
  });
  renderSelection();
  renderMetrics();
  renderResults();
  loadRollout(currentRid());
  history.replaceState(null, "", `#${stepNames[step].toLowerCase()}`);
}
function renderSelection() {
  const cases = data.compare.cases;
  $("#selection").innerHTML =
    step === 0
      ? `<div class="selection-title">경험 카드, ${data.library.cards.length.toLocaleString()}장</div><p class="muted compact">1,000판의 캔 과제에서 모은 사건·복구·교훈·짝 카드입니다.</p><button class="button full" id="browse-cards">전체 기억 탐색 ↗</button>`
      : `<label class="field-label">${step === 1 ? "실패 사례" : "전이 과제"}</label>${step === 1 ? `<select id="case-select" class="full">${cases.map((c, i) => `<option value="${i}" ${i === caseIndex ? "selected" : ""}>${escape(c.rid)} · ${escape(c.label || c.event?.failure_type || "failure")}</option>`).join("")}</select>` : `<p class="case-task">캔 → 생수병</p>`}<div class="conditions" aria-label="기억 조건">${Object.entries(
          names,
        )
          .map(
            ([c, n]) =>
              `<button data-cond="${c}" class="${condition === c ? "selected" : ""}" aria-pressed="${condition === c}"><strong>${c}</strong>${n}</button>`,
          )
          .join("")}</div>`;
  $("#browse-cards")?.addEventListener("click", openLibrary);
  $("#case-select")?.addEventListener("change", (e) => {
    caseIndex = +e.target.value;
    loadRollout(currentRid());
  });
  document.querySelectorAll("[data-cond]").forEach((b) =>
    b.addEventListener("click", () => {
      condition = b.dataset.cond;
      renderSelection();
      loadRollout(currentRid());
    }),
  );
}
function renderMetrics() {
  const counts = data.library.meta.cards;
  $("#metrics").innerHTML = Object.entries(counts)
    .map(
      ([k, v]) =>
        `<div><span>${{ event: "사건 / EVENT", recovery: "복구 / RECOVERY", lesson: "교훈 / LESSON", pair: "짝 / CONTRAST" }[k] || escape(k)}</span><strong>${v.toLocaleString()}</strong></div>`,
    )
    .join("");
  $("#card-count").textContent = data.library.cards.length.toLocaleString();
}
function renderResults() {
  const rows = resultRows();
  const p = data.snapshots.e2.points;
  $("#results").innerHTML =
    `<div class="results-grid"><div><h3>${step === 2 ? "처음 보는 생수병 · 각 50판" : "실패 상태에서 다시 시작 · 각 20판"}</h3><p class="muted compact">과제 최종 성공 수 / 시도 수 · 정답 좌표·gpt-6-luna 조건</p><table><thead><tr><th scope="col">기억 조건</th><th scope="col">과제 성공</th><th scope="col">성공률</th></tr></thead><tbody>${rows.map((r) => `<tr class="${r.cond === "D" ? "highlight" : ""}"><th scope="row">${escape(r.arm)}</th><td>${r.success} / ${r.n}</td><td>${percent(r.success_rate)}</td></tr>`).join("")}</tbody></table>${step === 2 ? '<p class="muted compact">Fisher 검정: D vs C p=0.023 · D vs B p=0.241. 모든 비교에서 차이가 입증된 것은 아닙니다.</p>' : ""}</div><div><h3>기억 규모에 따른 비교</h3><p class="muted compact">각 지점 30판 · 변화가 단조롭지는 않습니다.</p><svg class="growth-chart" viewBox="0 0 440 180" role="img" aria-label="기억 판수 0,100,300,500,1000에서 AutoRAG 성공 수 8,15,15,15,15; memory.md 성공 수 8,13,15,14,13, 각30판"><line x1="35" y1="140" x2="415" y2="140" stroke="#526078"/><line x1="35" y1="40" x2="415" y2="40" stroke="#263344" stroke-dasharray="4 4"/><text x="3" y="44">60%</text><text x="10" y="143">0%</text>${["C", "D"].map((c, k) => `<polyline fill="none" stroke="${k ? "#a99bff" : "#8794ab"}" stroke-width="3" points="${p.map((v, i) => `${35 + i * 95},${140 - v[c] * 166}`).join(" ")}"/>${p.map((v, i) => `<circle cx="${35 + i * 95}" cy="${140 - v[c] * 166}" r="4" fill="${k ? "#a99bff" : "#8794ab"}"/>`).join("")}`).join("")}${p.map((v, i) => `<text x="${35 + i * 95}" y="163" text-anchor="middle">${v.n}</text>`).join("")}</svg><div class="legend"><span><i style="background:#a99bff"></i>AutoRAG</span><span><i style="background:#8794ab"></i>memory.md</span></div></div></div>`;
}
function evidenceAt() {
  if (!rollout) return null;
  const a = rollout.retrieval || [];
  let best = null;
  for (const r of a) if (r.t <= time + 0.05) best = r;
  return best;
}
function renderEvidence(force = false) {
  if (!rollout) return;
  const calls = rollout.orch || [];
  let idx = -1;
  calls.forEach((c, i) => {
    if (c.t <= time + 0.05) idx = i;
  });
  if (!force && idx === evidenceIndex) return;
  evidenceIndex = idx;
  const c = calls[idx] || calls[0];
  const retrieved = evidenceAt();
  const context = step === 2 ? data.generalize.start : selectedCase()?.autorag;
  const bundle =
    retrieved?.bundle || (step !== 0 && condition === "D" ? context : null);
  const items = bundle?.items || [];
  const failure = rollout.events
    ?.filter((e) => e.type === "failure" && e.t <= time)
    .at(-1);
  const status =
    phase === "finished"
      ? rollout.result?.success
        ? "기록상 과제 성공"
        : "기록상 과제 실패"
      : "기록된 판단과 검색 근거";
  let html = `<div class="evidence-status"><span class="eyebrow">${step === 0 ? "EXPERIENCE → MEMORY" : condition === "D" ? "RETRIEVED EXPERIENCE" : names[condition].toUpperCase()}</span><h3>${escape(status)}</h3></div>`;
  if (step === 0) {
    html += `<p class="compact muted">기억 없이 수집한 원본 기록을 재생합니다. 실패를 포함한 경험을 사건·복구 카드로 남깁니다.</p><div class="evidence-box"><span class="field-label">기억 수집 조건</span><p>시뮬레이터 정답 좌표 · gpt-6-luna</p><span class="field-label">데이터</span><p>${data.library.meta.n_episodes.toLocaleString()}판 · 성공 ${percent(data.library.meta.final_success_rate)}</p></div>`;
  }
  if (failure)
    html += `<div class="failure-note"><span class="field-label">실패 이벤트 · ${stamp(failure.t)}</span><p>${escape(failure.label)}</p></div>`;
  if (c)
    html += `<div class="evidence-box"><span class="field-label">오케스트레이터 #${idx < 0 ? "0 · 예정" : idx} · ${escape(c.when || "recorded")}</span><p>${escape(c.reason || c.seen || "기록된 계획")}</p>${c.code ? `<pre>${escape(c.code)}</pre>` : ""}</div>`;
  if (step !== 0 && condition === "B")
    html +=
      '<div class="empty-state">이 조건은 경험 기억을 제공하지 않습니다.</div>';
  if (step !== 0 && condition === "C")
    html += `<div class="evidence-box"><span class="field-label">한 장의 memory.md</span><pre class="memory-note">${escape((step === 2 ? data.generalize.memory_md : data.compare.memory_md) || "같은 수집 경험의 요약 기억")}</pre></div>`;
  if (step !== 0 && condition === "D") {
    html += `<div class="evidence-box"><span class="field-label">${retrieved ? "기록된 검색" : "선택 사례의 검색 근거"} · 상위 카드</span><p class="query">${escape(bundle?.query || "검색 이벤트에 도착하면 기록된 경험을 표시합니다.")}</p></div>`;
    html += items
      .slice(0, 5)
      .map(
        (v, i) =>
          `<button class="retrieval-card" data-memory="${escape(v.memory_id)}"><span><b>0${i + 1}</b><em>효용 ${Number(v.utility || 0).toFixed(2)}</em></span><p>${escape(v.text || "")}</p><small>${escape(v.memory_id)}</small></button>`,
      )
      .join("");
    if (bundle?.advisor)
      html += `<details class="advisor"><summary>기억 사서의 조언</summary><p>${escape(bundle.advisor)}</p></details>`;
    if (bundle?.lesson?.text)
      html += `<div class="lesson"><span class="field-label">교훈 카드</span><p>${escape(bundle.lesson.text)}</p></div>`;
  }
  $("#evidence").innerHTML = html;
  document
    .querySelectorAll("[data-memory]")
    .forEach((b) =>
      b.addEventListener("click", () => openLibrary(b.dataset.memory)),
    );
}
async function loadRollout(rid) {
  const ticket = ++loadId;
  ready = false;
  playing = false;
  phase = "idle";
  time = 0;
  phaseProgress = 0;
  evidenceIndex = -1;
  $("#play").disabled = true;
  syncTransport();
  $("#error").hidden = true;
  $("#scene-loading").hidden = false;
  onStatus("원본 기록 불러오는 중");
  try {
    if (!rid || !/^[-\w]+$/.test(rid))
      throw Error("유효한 기록 ID가 없습니다.");
    let r = cache.get(rid);
    if (!r) {
      r = await json(`/demo/rollouts/${rid}.rollout.json`);
      cache.set(rid, r);
    }
    if (ticket !== loadId) return;
    rollout = r;
    if (!Array.isArray(r.frames) || !r.frames.length)
      throw Error("기록 프레임이 없습니다.");
    $("#task-title").textContent =
      step === 2 ? "새로운 물체 · 생수병" : "LIBERO-10 · 두 캔 옮기기";
    $("#record-id").textContent = `${rid} · ${r.frames.length} frames`;
    $("#outcome").textContent = r.result?.success
      ? "기록 결과: 성공"
      : "기록 결과: 실패";
    $("#outcome").classList.toggle("success", !!r.result?.success);
    $("#duration").textContent = stamp(duration());
    $("#seek").max = String(duration());
    renderEvidence(true);
    await scene.load(r);
    if (ticket !== loadId) return;
    ready = true;
    $("#scene-loading").hidden = true;
    $("#play").disabled = false;
    syncTransport();
  } catch (e) {
    if (ticket === loadId) showError(e);
  }
}
function duration() {
  return rollout?.frames.at(-1)?.t || 0;
}
function syncTransport() {
  const words = {
    idle: "공급 대기",
    feeding: "공급 연출",
    working: "원본 기록 재생",
    discharging: "B 배출 연출",
    awaiting_discharge: "배출 대기",
    finished: "작업 종료",
  };
  $("#phase-label").textContent = words[phase];
  $("#play").textContent =
    phase === "awaiting_discharge"
      ? "배출 확인"
      : phase === "idle" || phase === "finished"
        ? "한 묶음 공급"
        : playing
          ? "일시정지"
          : phase === "working"
            ? "기록 재생"
            : "계속 진행";
  $("#time").textContent = stamp(time);
  $("#seek").value = String(time);
  $("#seek").disabled =
    !ready || phase === "feeding" || phase === "discharging";
  scene?.setStage?.({ phase, progress: phaseProgress });
}
function toggle() {
  if (!ready) return;
  if (phase === "awaiting_discharge") {
    const clearance = scene.prepareDischarge();
    if (!clearance.clear) {
      $("#record-id").textContent = `배출 대기 · ${clearance.reason}`;
      return;
    }
    phase = "discharging";
    phaseProgress = 0;
    playing = true;
    syncTransport();
    return;
  }
  if (phase === "idle" || phase === "finished") {
    phase = "feeding";
    phaseProgress = 0;
    time = 0;
    scene.seek(0);
  }
  playing = !playing;
  syncTransport();
}
function reset() {
  playing = false;
  phase = "idle";
  phaseProgress = 0;
  time = 0;
  scene?.seek(0);
  syncTransport();
  renderEvidence(true);
}
function animate(now) {
  const dt = Math.min((now - last) / 1000, 0.1) * speed;
  last = now;
  if (playing && ready) {
    if (phase === "feeding" || phase === "discharging") {
      phaseProgress = Math.min(1, phaseProgress + dt / 3);
      if (phaseProgress >= 1) {
        if (phase === "feeding") {
          phase = "working";
          phaseProgress = 0;
        } else {
          phase = "finished";
          playing = false;
        }
      }
    } else if (phase === "working") {
      time = Math.min(duration(), time + dt);
      scene.seek(time);
      renderEvidence();
      if (time >= duration()) {
        if (rollout.result?.success) {
          const clearance = scene.prepareDischarge();
          phase = clearance.clear ? "discharging" : "awaiting_discharge";
          phaseProgress = 0;
          if (!clearance.clear) {
            playing = false;
            $("#record-id").textContent = `배출 대기 · ${clearance.reason}`;
          }
        } else {
          phase = "finished";
          playing = false;
        }
        renderEvidence(true);
      }
    }
    syncTransport();
  }
  requestAnimationFrame(animate);
}
async function openLibrary(id) {
  if (!data) return;
  modal?.destroy();
  modal = mountLibrary($("#memory-host"), {
    cards: data.library.cards,
    isRolloutAvailable: (rid) => data.index.some((v) => v.rid === rid),
    meta: data.library.meta,
    onClose: () => {
      modal = null;
    },
    onSelectRollout: (rid) => {
      if (data.index.some((x) => x.rid === rid)) {
        modal?.destroy();
        modal = null;
        step = 0;
        setStep(0);
        loadRollout(rid);
      } else {
        const msg =
          "이 카드의 원본 기록은 전체 사서함에 보관되어 있으며 현재 배포 샘플에는 포함되지 않았습니다.";
        window.alert(msg);
      }
    },
  });
  if (id) {
    const input = $("#memory-host input");
    if (input) {
      input.value = id;
      input.dispatchEvent(new Event("input", { bubbles: true }));
    }
  }
}
$("#library-open").addEventListener("click", () => openLibrary());
$("#play").addEventListener("click", toggle);
$("#reset").addEventListener("click", reset);
$("#previous").addEventListener("click", () => setStep(step - 1));
$("#next").addEventListener("click", () => setStep(step + 1));
$("#speed").addEventListener("change", (e) => (speed = +e.target.value));
$("#camera-reset").addEventListener("click", () => scene?.resetView?.());
$("#seek").addEventListener("input", (e) => {
  playing = false;
  phase = "working";
  time = +e.target.value;
  scene?.seek(time);
  syncTransport();
  renderEvidence(true);
});
document
  .querySelectorAll("[data-step]")
  .forEach((b) => b.addEventListener("click", () => setStep(+b.dataset.step)));
document.addEventListener("keydown", (e) => {
  if (modal || e.target.closest("input,select,textarea,button")) return;
  if (e.code === "Space") {
    e.preventDefault();
    toggle();
  }
  if (e.code === "ArrowRight") setStep(step + 1);
  if (e.code === "ArrowLeft") setStep(step - 1);
});
async function start() {
  try {
    const [compare, generalize, snapshots, index, library] = await Promise.all(
      ["compare", "generalize", "snapshots", "rollouts/index", "library"].map(
        (n) => json(`/demo/${n}.json`),
      ),
    );
    data = { compare, generalize, snapshots, index, library };
    chooseDefaultCase();
    scene = await createReplayScene($("#scene"), { onStatus });
    const fromHash = stepNames.findIndex(
      (s) => `#${s.toLowerCase()}` === location.hash,
    );
    setStep(Math.max(0, fromHash));
    requestAnimationFrame(animate);
  } catch (e) {
    showError(e);
  }
}
start();
