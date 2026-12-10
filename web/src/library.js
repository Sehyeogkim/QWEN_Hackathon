let libraryInstance = 0;

/** Browse the supplied experience-card dataset without modifying its evidence. */
export function mountLibrary(
  host,
  {
    cards = [],
    meta = {},
    onClose = () => {},
    onSelectRollout = () => {},
    isRolloutAvailable = () => true,
  } = {},
) {
  if (!(host instanceof HTMLElement))
    throw new TypeError("기억 사서함 호스트가 필요합니다.");

  const pageSize = 30;
  const rows = Array.isArray(cards)
    ? cards.filter((card) => card && typeof card === "object")
    : [];
  const labels = {
    event: "사건",
    recovery: "복구",
    lesson: "교훈",
    pair: "짝 카드",
  };
  const failureLabels = {
    collision: "충돌",
    grasp_miss: "헛손질",
    drop: "떨어뜨림",
    stall: "멈춤",
    timeout: "시간 초과",
    knock_over: "넘어짐",
  };
  const counts = rows.reduce((sum, card) => {
    sum[card.layer] = (sum[card.layer] || 0) + 1;
    return sum;
  }, {});
  const searchable = rows.map((card) =>
    [card.id, card.target, card.ft, card.method, card.key, card.md]
      .map((value) => String(value ?? ""))
      .join(" ")
      .toLocaleLowerCase(),
  );
  const previousFocus = document.activeElement;
  const oldOverflow = document.body.style.overflow;
  const controller = new AbortController();
  const signal = controller.signal;
  const id = `memory-library-${++libraryInstance}`;
  let layer = "all";
  let query = "";
  let page = 0;
  let filtered = rows.map((_, index) => index);
  let selected = filtered[0] ?? null;
  let debounce;
  let destroyed = false;

  const element = (tag, className, text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  };
  const button = (className, text, callback) => {
    const node = element("button", className, text);
    node.type = "button";
    if (callback) node.addEventListener("click", callback, { signal });
    return node;
  };
  const number = (value) => Number(value || 0).toLocaleString("ko-KR");
  const recoveryText = (card) =>
    card.recovered === true
      ? "복구 관측"
      : card.recovered === false
        ? "복구 미관측"
        : "복구 정보 없음";
  const utilityText = (card) =>
    typeof card.utility === "number" && Number.isFinite(card.utility)
      ? `${Math.round(card.utility * 100)}%`
      : "미기재";

  const style = element("style");
  style.textContent = `
.memory-shell{--memory-bg:#0e1420;--memory-panel:#161f2e;--memory-line:#303c50;--memory-ink:#eef2fa;--memory-muted:#aab7cc;--memory-purple:#bba8ff;--memory-teal:#71dfd0;position:fixed;inset:0;z-index:1000;display:flex;flex-direction:column;background:var(--memory-bg);color:var(--memory-ink);font:14px/1.6 system-ui,-apple-system,"Segoe UI",sans-serif;text-align:left;color-scheme:dark}
.memory-shell *{box-sizing:border-box}.memory-shell button,.memory-shell input{font:inherit}.memory-shell button{cursor:pointer}.memory-shell button:focus-visible,.memory-shell input:focus-visible,.memory-shell [tabindex]:focus-visible{outline:3px solid var(--memory-teal);outline-offset:3px}.memory-shell button:disabled{opacity:.45;cursor:default}.memory-head{display:flex;align-items:center;justify-content:space-between;gap:20px;padding:24px 32px;border-bottom:1px solid var(--memory-line)}.memory-heading{margin:2px 0;font-size:24px;letter-spacing:-.03em}.memory-eyebrow{color:var(--memory-purple);font-size:11px;font-weight:750;letter-spacing:.15em}.memory-count{color:var(--memory-muted);margin:0}.memory-close,.memory-page-button,.memory-play{min-height:44px;padding:9px 16px;border:1px solid var(--memory-line);border-radius:9px;background:var(--memory-panel);color:var(--memory-ink)}.memory-close:hover,.memory-page-button:not(:disabled):hover{background:#243147}.memory-controls{padding:20px 32px 16px;border-bottom:1px solid var(--memory-line)}.memory-search-label{display:block;margin-bottom:7px;color:var(--memory-muted);font-size:12px}.memory-search{display:block;width:100%;max-width:720px;min-height:46px;padding:10px 14px;border:1px solid var(--memory-line);border-radius:9px;background:var(--memory-panel);color:var(--memory-ink)}.memory-search::placeholder{color:#9ba9bf}.memory-filters{display:flex;flex-wrap:wrap;gap:8px;margin-top:13px}.memory-filter{min-height:40px;padding:7px 13px;border:1px solid var(--memory-line);border-radius:25px;color:var(--memory-muted);background:transparent}.memory-filter[aria-pressed="true"]{color:#20183d;background:var(--memory-purple);border-color:var(--memory-purple);font-weight:700}.memory-filter:hover{border-color:var(--memory-purple)}.memory-search-status{margin:12px 0 0;color:var(--memory-muted);font-size:12px}.memory-body{flex:1;min-height:0;display:grid;grid-template-columns:minmax(280px,38%) minmax(0,1fr)}.memory-list-panel{display:flex;flex-direction:column;min-height:0;border-right:1px solid var(--memory-line)}.memory-list{margin:0;padding:14px 16px;list-style:none;overflow:auto;flex:1}.memory-list li+li{margin-top:8px}.memory-card{width:100%;display:block;text-align:left;padding:15px;border:1px solid var(--memory-line);border-radius:10px;color:var(--memory-ink);background:var(--memory-panel)}.memory-card:hover{border-color:#7d74a5}.memory-card[aria-current="true"]{border-color:var(--memory-purple);background:#25243b;box-shadow:inset 3px 0 var(--memory-purple)}.memory-card-id{display:block;color:var(--memory-muted);font:11px/1.55 ui-monospace,SFMono-Regular,monospace;overflow-wrap:anywhere}.memory-card-title{display:block;font-weight:650;margin:7px 0 8px;overflow-wrap:anywhere}.memory-badges{display:flex;gap:6px;flex-wrap:wrap}.memory-badge{display:inline-block;padding:2px 7px;border-radius:4px;background:#283347;font-size:11px;color:var(--memory-muted)}.memory-badge-good{background:#163d39;color:var(--memory-teal)}.memory-badge-layer{background:#3b3055;color:#d2c2ff}.memory-pagination{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:13px 16px;border-top:1px solid var(--memory-line)}.memory-page-label{color:var(--memory-muted);font-size:12px}.memory-detail{overflow:auto;min-width:0;padding:28px 32px}.memory-detail-title{margin:0 0 10px;font-size:20px;overflow-wrap:anywhere}.memory-detail-id{margin:0 0 22px;overflow-wrap:anywhere;color:var(--memory-muted);font:12px/1.65 ui-monospace,SFMono-Regular,monospace}.memory-stats{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;margin:20px 0}.memory-stat{padding:12px 14px;border:1px solid var(--memory-line);border-radius:9px;background:var(--memory-panel)}.memory-stat dt{font-size:11px;color:var(--memory-muted)}.memory-stat dd{margin:3px 0 0;overflow-wrap:anywhere}.memory-section-label{color:var(--memory-purple);font-size:12px;font-weight:700;letter-spacing:.05em}.memory-markdown{white-space:pre-wrap;overflow-wrap:anywhere;word-break:break-word;margin:12px 0 20px;padding:20px;border:1px solid var(--memory-line);border-radius:10px;background:#101824;color:#dce5f2;font:12px/1.85 ui-monospace,SFMono-Regular,monospace}.memory-play{background:var(--memory-teal);color:#092b27;border-color:var(--memory-teal);font-weight:750}.memory-play:hover{background:#a1eee4}.memory-footnote{margin-top:12px;color:var(--memory-muted);font-size:12px}.memory-empty{padding:32px 20px;color:var(--memory-muted)}
@media(max-width:760px){.memory-head{padding:18px 20px}.memory-heading{font-size:21px}.memory-controls{padding:16px 20px}.memory-body{display:block;overflow:auto}.memory-list-panel{border-right:0;border-bottom:1px solid var(--memory-line);max-height:43dvh}.memory-list{min-height:100px}.memory-detail{overflow:visible;padding:24px 20px}.memory-stats{gap:8px}.memory-close{padding:8px 12px}.memory-pagination{padding:10px 16px}}@media(prefers-reduced-motion:reduce){.memory-shell *{scroll-behavior:auto!important}}
`;

  const shell = element("section", "memory-shell");
  shell.setAttribute("role", "dialog");
  shell.setAttribute("aria-modal", "true");
  shell.setAttribute("aria-labelledby", `${id}-title`);
  shell.tabIndex = -1;
  shell.append(style);

  const close = () => {
    if (destroyed) return;
    destroy();
    onClose();
  };
  const head = element("header", "memory-head");
  const titleGroup = element("div");
  const heading = element("h1", "memory-heading", "경험 기억 사서함");
  heading.id = `${id}-title`;
  titleGroup.append(
    element("div", "memory-eyebrow", "EXPERIENCE LIBRARY"),
    heading,
    element(
      "p",
      "memory-count",
      `${number(rows.length)}장의 카드 · ${number(meta.n_episodes ?? meta.n_memory_episodes)}개 수집 에피소드`,
    ),
  );
  const closeButton = button("memory-close", "닫기 · Esc", close);
  closeButton.setAttribute("aria-label", "기억 사서함 닫기");
  head.append(titleGroup, closeButton);

  const controls = element("div", "memory-controls");
  const searchLabel = element("label", "memory-search-label", "기억 검색");
  searchLabel.htmlFor = `${id}-search`;
  const search = element("input", "memory-search");
  search.id = `${id}-search`;
  search.type = "search";
  search.placeholder = "물체, 실패 종류, 카드 ID 또는 기록 내용 검색";
  search.autocomplete = "off";
  const filters = element("div", "memory-filters");
  filters.setAttribute("role", "group");
  filters.setAttribute("aria-label", "기억 카드 종류");
  const filterButtons = new Map();
  for (const key of ["all", ...Object.keys(labels)]) {
    const count = key === "all" ? rows.length : counts[key] || 0;
    const filter = button(
      "memory-filter",
      `${key === "all" ? "전체" : labels[key]} ${number(count)}`,
      () => {
        layer = key;
        applyFilters();
      },
    );
    filter.setAttribute("aria-pressed", String(key === layer));
    filterButtons.set(key, filter);
    filters.append(filter);
  }
  const status = element("p", "memory-search-status");
  status.setAttribute("role", "status");
  status.setAttribute("aria-live", "polite");
  controls.append(searchLabel, search, filters, status);

  const body = element("div", "memory-body");
  const listPanel = element("div", "memory-list-panel");
  const list = element("ul", "memory-list");
  list.setAttribute("aria-label", "검색된 기억 카드");
  const pagination = element("nav", "memory-pagination");
  pagination.setAttribute("aria-label", "기억 카드 페이지");
  const previous = button("memory-page-button", "← 이전", () => {
    page--;
    renderList();
  });
  const next = button("memory-page-button", "다음 →", () => {
    page++;
    renderList();
  });
  const pageLabel = element("span", "memory-page-label");
  pagination.append(previous, pageLabel, next);
  listPanel.append(list, pagination);
  const detail = element("article", "memory-detail");
  detail.setAttribute("aria-label", "선택한 기억 카드 상세");
  body.append(listPanel, detail);
  shell.append(head, controls, body);
  host.append(shell);
  document.body.style.overflow = "hidden";

  function applyFilters() {
    clearTimeout(debounce);
    query = search.value.trim().toLocaleLowerCase();
    const terms = query.split(/\s+/).filter(Boolean);
    filtered = rows.reduce((found, card, index) => {
      if (
        (layer === "all" || card.layer === layer) &&
        terms.every((term) => searchable[index].includes(term))
      )
        found.push(index);
      return found;
    }, []);
    page = 0;
    if (!filtered.includes(selected)) selected = filtered[0] ?? null;
    for (const [key, filter] of filterButtons)
      filter.setAttribute("aria-pressed", String(key === layer));
    renderList();
    renderDetail();
  }

  function renderList() {
    const pageCount = Math.max(1, Math.ceil(filtered.length / pageSize));
    page = Math.max(0, Math.min(page, pageCount - 1));
    list.replaceChildren();
    const visible = filtered.slice(page * pageSize, (page + 1) * pageSize);
    for (const index of visible) {
      const card = rows[index];
      const item = element("li");
      const cardButton = button("memory-card", undefined, () => {
        selected = index;
        for (const node of list.querySelectorAll(".memory-card"))
          node.setAttribute("aria-current", String(node === cardButton));
        renderDetail();
      });
      cardButton.setAttribute("aria-current", String(index === selected));
      cardButton.setAttribute(
        "aria-label",
        `${labels[card.layer] || card.layer || "기억"}: ${card.target || "대상 미기재"}, ${failureLabels[card.ft] || card.ft || "상황 기록"}, ${card.id || ""}`,
      );
      cardButton.append(
        element("span", "memory-card-id", String(card.id || "ID 미기재")),
        element(
          "span",
          "memory-card-title",
          `${card.target || "대상 미기재"} · ${failureLabels[card.ft] || card.ft || "경험 기록"}`,
        ),
      );
      const badges = element("span", "memory-badges");
      badges.append(
        element(
          "span",
          "memory-badge memory-badge-layer",
          labels[card.layer] || card.layer || "기억",
        ),
        element(
          "span",
          `memory-badge${card.recovered === true ? " memory-badge-good" : ""}`,
          recoveryText(card),
        ),
        element("span", "memory-badge", `효용 ${utilityText(card)}`),
      );
      cardButton.append(badges);
      item.append(cardButton);
      list.append(item);
    }
    if (!visible.length)
      list.append(
        element(
          "li",
          "memory-empty",
          "일치하는 기억이 없습니다. 검색어나 카드 종류를 바꿔 보세요.",
        ),
      );
    previous.disabled = page === 0;
    next.disabled = page >= pageCount - 1;
    pageLabel.textContent = `${number(page + 1)} / ${number(pageCount)}`;
    status.textContent = `${number(filtered.length)}장 검색됨${query ? ` · “${search.value.trim()}”` : ""} · 페이지당 ${pageSize}장`;
    list.scrollTop = 0;
  }

  function renderDetail() {
    detail.replaceChildren();
    if (selected === null) {
      detail.append(
        element("p", "memory-empty", "검색 결과에서 기억 카드를 선택하세요."),
      );
      return;
    }
    const card = rows[selected];
    detail.append(
      element(
        "div",
        "memory-section-label",
        labels[card.layer] || card.layer || "기억 카드",
      ),
      element(
        "h2",
        "memory-detail-title",
        `${card.target || "경험 기록"} · ${failureLabels[card.ft] || card.ft || "상황 정보"}`,
      ),
      element("p", "memory-detail-id", String(card.id || "ID 미기재")),
    );
    const stats = element("dl", "memory-stats");
    const values = [
      ["복구 상태", recoveryText(card)],
      ["효용 점수", utilityText(card)],
      ["기록된 방법", card.method || "미기재"],
      [
        "기록 시각",
        Number.isFinite(card.t) ? `${card.t.toFixed(1)}초` : "미기재",
      ],
    ];
    for (const [label, value] of values) {
      const cell = element("div", "memory-stat");
      cell.append(element("dt", "", label), element("dd", "", String(value)));
      stats.append(cell);
    }
    detail.append(
      stats,
      element("div", "memory-section-label", "저장된 카드 원문"),
      element(
        "pre",
        "memory-markdown",
        String(card.md || "원문 내용이 제공되지 않았습니다."),
      ),
    );
    if (card.raw) {
      const available = isRolloutAvailable(String(card.raw));
      const play = button(
        "memory-play",
        available ? "이 경험의 기록 재생 →" : "이 기록은 배포 샘플에 없습니다",
        () => {
          const raw = String(card.raw);
          destroy();
          onClose();
          onSelectRollout(raw);
        },
      );
      play.disabled = !available;
      detail.append(
        play,
        element(
          "p",
          "memory-footnote",
          `기록 ID: ${String(card.raw)} · 배포된 기록이 있는 경우 재생합니다.`,
        ),
      );
    } else {
      detail.append(
        element(
          "p",
          "memory-footnote",
          "이 카드는 연결된 단일 재생 기록 ID가 없습니다.",
        ),
      );
    }
    detail.append(
      element(
        "p",
        "memory-footnote",
        "저장된 경험 기록입니다. 카드의 복구 관측은 최종 과제 성공과 별개이며, 실시간 검색·모델 추론 결과를 의미하지 않습니다.",
      ),
    );
    detail.scrollTop = 0;
  }

  search.addEventListener(
    "input",
    () => {
      clearTimeout(debounce);
      debounce = setTimeout(applyFilters, 120);
    },
    { signal },
  );

  shell.addEventListener(
    "keydown",
    (event) => {
      // Background demo shortcuts must not advance the episode behind this dialog.
      event.stopPropagation();
      if (event.key === "Escape") {
        event.preventDefault();
        close();
        return;
      }
      if (event.key !== "Tab") return;
      const candidates = [
        ...shell.querySelectorAll(
          'button:not(:disabled),input:not(:disabled),a[href],[tabindex="0"]',
        ),
      ].filter((node) => node.getClientRects().length > 0);
      if (!candidates.length) {
        event.preventDefault();
        shell.focus();
        return;
      }
      const first = candidates[0];
      const last = candidates[candidates.length - 1];
      if (
        event.shiftKey &&
        (document.activeElement === first || document.activeElement === shell)
      ) {
        event.preventDefault();
        last.focus();
      } else if (
        !event.shiftKey &&
        (document.activeElement === last || document.activeElement === shell)
      ) {
        event.preventDefault();
        first.focus();
      }
    },
    { signal },
  );

  function destroy() {
    if (destroyed) return;
    destroyed = true;
    clearTimeout(debounce);
    controller.abort();
    shell.remove();
    document.body.style.overflow = oldOverflow;
    if (previousFocus instanceof HTMLElement && previousFocus.isConnected)
      previousFocus.focus();
  }

  renderList();
  renderDetail();
  closeButton.focus();
  return { destroy };
}
