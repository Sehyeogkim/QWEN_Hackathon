(() => {
  const slides = [...document.querySelectorAll(".slide")];
  const handle = document.body.dataset.handle || "";
  const NS = "http://www.w3.org/2000/svg";
  const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

  const el = (tag, attrs, text) => {
    const n = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
    if (text != null) n.textContent = text;
    return n;
  };

  const drawChart = (fig) => {
    const W = 1480, H = 640, L = 70, B = 590, T = 30, R = 1440;
    const values = fig.dataset.values.split(",").map(Number);
    const labels = (fig.dataset.labels || "").split(",");
    const kind = fig.dataset.kind || "bars";
    const color = css(`--${fig.dataset.color || "blue"}`);
    const tint = css(`--${fig.dataset.color || "blue"}-t`);
    const ink = css("--ink");
    const max = Math.max(...values) * 1.08;
    const svg = el("svg", { viewBox: `0 0 ${W} ${H}` });
    const y = (v) => B - (v / max) * (B - T);
    svg.append(el("path", { d: `M${L} ${B}H${R}M${L} ${B}V${T}`, stroke: ink, "stroke-width": 2, fill: "none" }));
    svg.append(el("path", { d: `M${R - 12} ${B - 7}L${R} ${B}L${R - 12} ${B + 7}M${L - 7} ${T + 12}L${L} ${T}L${L + 7} ${T + 12}`, stroke: ink, "stroke-width": 2, fill: "none" }));
    const n = values.length, slot = (R - L - 40) / n;
    if (fig.dataset.total) svg.append(el("text", { x: L + 30, y: T + 20, class: "tick" }, fig.dataset.total));
    if (kind === "bars") {
      values.forEach((v, i) => {
        const cx = L + 20 + slot * (i + 0.5), w = Math.min(110, slot * 0.55);
        svg.append(el("rect", { x: cx - w / 2, y: y(v), width: w, height: B - y(v), fill: tint, stroke: color, "stroke-width": 2.5, rx: 3, class: "grow", style: `--i:${i}` }));
        svg.append(el("text", { x: cx, y: y(v) - 14, "text-anchor": "middle", class: "val", style: `--i:${i}` }, v.toLocaleString()));
        svg.append(el("text", { x: cx, y: B + 32, "text-anchor": "middle", class: "tick" }, labels[i] ?? ""));
      });
    } else {
      let d = `M${L} ${B}`;
      values.forEach((v, i) => {
        const x = L + 20 + slot * i;
        d += `H${x}V${y(v)}`;
        svg.append(el("text", { x, y: y(v) - 14, "text-anchor": "middle", class: "val", style: `--i:${i}` }, v.toLocaleString()));
        svg.append(el("text", { x, y: B + 32, "text-anchor": "middle", class: "tick" }, labels[i] ?? ""));
      });
      d += `H${R - 30}`;
      svg.append(el("path", { d, stroke: color, "stroke-width": 3, fill: "none", "stroke-linejoin": "round", class: "draw", pathLength: 1 }));
    }
    fig.replaceChildren(svg);
  };

  slides.forEach((s, i) => {
    if (handle && !s.querySelector(".hand")) s.insertAdjacentHTML("beforeend", `<span class="hand">${handle}</span>`);
    s.insertAdjacentHTML("beforeend", `<span class="bar" style="width:${((i + 1) / slides.length) * 100}%"></span><span class="count">${i + 1} / ${slides.length}</span>`);
  });
  document.querySelectorAll(".chart[data-values]").forEach(drawChart);
  slides.forEach((s) => s.querySelectorAll(".in,.draw").forEach((n, i) => {
    if (!n.style.getPropertyValue("--i")) n.style.setProperty("--i", i);
    if (n.classList.contains("draw") && !n.hasAttribute("pathLength")) n.setAttribute("pathLength", 1);
  }));

  let cur = 0;
  const fit = () => {
    const k = Math.min(innerWidth / 1920, innerHeight / 1080);
    slides.forEach((s) => s.style.setProperty("--k", k));
  };
  const go = (i) => {
    cur = Math.max(0, Math.min(slides.length - 1, i));
    slides.forEach((s, j) => s.classList.toggle("on", j === cur));
    history.replaceState(null, "", `#${cur + 1}`);
  };

  addEventListener("resize", fit);
  addEventListener("keydown", (e) => {
    if (["ArrowRight", "PageDown", " ", "Enter"].includes(e.key)) go(cur + 1);
    else if (["ArrowLeft", "PageUp", "Backspace"].includes(e.key)) go(cur - 1);
    else if (e.key === "Home") go(0);
    else if (e.key === "End") go(slides.length - 1);
    else if (e.key === "f") document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen();
    else return;
    e.preventDefault();
  });
  addEventListener("click", (e) => {
    if (e.target.closest("a")) return;
    go(cur + (e.clientX > innerWidth / 3 ? 1 : -1));
  });
  let x0 = null;
  addEventListener("touchstart", (e) => (x0 = e.touches[0].clientX), { passive: true });
  addEventListener("touchend", (e) => {
    if (x0 == null) return;
    const dx = e.changedTouches[0].clientX - x0;
    if (Math.abs(dx) > 40) go(cur + (dx < 0 ? 1 : -1));
    x0 = null;
  });

  fit();
  go((parseInt(location.hash.slice(1), 10) || 1) - 1);
})();
