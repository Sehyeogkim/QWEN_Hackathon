// Looping panels for one presentation slide: "VLA" (one model, input -> action, closed loop) and "Agentic workflow" (VLM orchestrator calling tools).
// Three compositions from this file: Vla (1080x1080), Agentic (1080x1080), Slide (1920x1080, both panels + title). Every one is LOOP seconds long and
// every animation is a function of (time mod LOOP), so the last frame runs into the first. No audio, no captions.
import React from 'react';
import { AbsoluteFill, useCurrentFrame } from 'remotion';
import { loadFont } from '@remotion/google-fonts/Inter';
import { N, NeonBG } from '../lib/Neon';
import { MONO } from '../lib/brand';

const SANS = loadFont('normal', { weights: ['500', '600', '700', '800'], subsets: ['latin'] }).fontFamily;
export const FPS = 20, LOOP = 10;   // 20 fps so the GIF uses every rendered frame
const K = { img: '#4FC3FF', txt: '#4ADE80', st: '#B79CFF', act: '#FF9E6B', vlm: '#F5D06B', code: '#3DF2FF', panel: 'rgba(10,16,28,0.94)', soft: '#AEB8D0' };
const c01 = (x: number) => Math.min(1, Math.max(0, x));
const ease = (k: number) => { k = c01(k); return k * k * (3 - 2 * k); };
const lerp = (a: number, b: number, k: number) => a + (b - a) * k;
const win = (t: number, a: number, b: number, d = 0.2) => c01((t - a) / d) * (1 - c01((t - b) / d));
type Pt = [number, number];
type An = 'start' | 'middle' | 'end';

const Tx: React.FC<{ x: number; y: number; s: string; size?: number; c?: string; anchor?: An; font?: string; w?: number; op?: number }> = ({ x, y, s, size = 30, c = N.white, anchor = 'middle', font = SANS, w = 700, op = 1 }) => (
  <text x={x} y={y} fontFamily={font} fontWeight={w} fontSize={size} fill={c} textAnchor={anchor} dominantBaseline="central" opacity={op} style={{ whiteSpace: 'pre' }}>{s}</text>
);
const Box: React.FC<{ x: number; y: number; w: number; h: number; c: string; fill?: string; r?: number; g?: number; sw?: number; dash?: string; op?: number }> = ({ x, y, w, h, c, fill = K.panel, r = 18, g = 0, sw = 3, dash, op = 1 }) => (
  <rect x={x} y={y} width={w} height={h} rx={r} fill={fill} stroke={c} strokeWidth={sw + g * 3} strokeDasharray={dash} opacity={op} style={g > 0.01 ? { filter: `drop-shadow(0 0 ${22 * g}px ${c})` } : undefined} />
);
const Chip: React.FC<{ x: number; y: number; s?: string; c: string; op?: number; size?: number; font?: string }> = ({ x, y, s = '', c, op = 1, size = 26, font = SANS }) => {
  const ww = s ? s.length * size * (font === SANS ? 0.56 : 0.62) + 30 : 30, hh = s ? size + 18 : 30;
  return <g opacity={op} transform={`translate(${x} ${y})`} style={{ filter: `drop-shadow(0 0 12px ${c})` }}><rect x={-ww / 2} y={-hh / 2} width={ww} height={hh} rx={s ? hh / 2 : 8} fill={c} />
    {s && <text x={0} y={1} fontFamily={font} fontWeight={font === SANS ? 800 : 700} fontSize={size} fill="#05070C" textAnchor="middle" dominantBaseline="central">{s}</text>}</g>;
};
const along = (p: Pt[], k: number): Pt => {
  const L = p.slice(1).map((v, i) => Math.hypot(v[0] - p[i][0], v[1] - p[i][1])), tot = L.reduce((x, y) => x + y, 0);
  let u = c01(k) * tot, i = 0; while (i < L.length - 1 && u > L[i]) { u -= L[i]; i++; }
  const f = L[i] ? c01(u / L[i]) : 1; return [lerp(p[i][0], p[i + 1][0], f), lerp(p[i][1], p[i + 1][1], f)];
};
/** chip moving along a polyline during [a, b] of the local clock t */
const Fly: React.FC<{ t: number; a: number; b: number; p: Pt[]; s?: string; c: string; size?: number; font?: string }> = ({ t, a, b, p, s, c, size, font }) => {
  if (t < a || t > b) return null;
  const [x, y] = along(p, ease((t - a) / (b - a))), f = Math.min(0.12, (b - a) / 4);
  return <Chip x={x} y={y} s={s} c={c} size={size} font={font} op={c01((t - a) / f) * c01((b - t) / f)} />;
};
/** wire with an arrow head; `lit` 0..1 brightens it, dashes drift toward the head (speed chosen so the drift closes over LOOP) */
const Wire: React.FC<{ p: Pt[]; c: string; t: number; lit?: number; head?: boolean }> = ({ p, c, t, lit = 0, head = true }) => {
  const [ax, ay] = p[p.length - 2], [bx, by] = p[p.length - 1], an = Math.atan2(by - ay, bx - ax), hs = 15;
  const pts = p.map((v) => v.join(',')).join(' ');
  return <g opacity={0.45 + 0.55 * lit} style={lit > 0.05 ? { filter: `drop-shadow(0 0 ${10 * lit}px ${c})` } : undefined}>
    <polyline points={pts} fill="none" stroke={c} strokeWidth={3.5} strokeDasharray="12 12" strokeDashoffset={-((t * 48) % 24)} strokeLinejoin="round" />
    {head && <path d={`M ${bx} ${by} L ${bx - hs * Math.cos(an - 0.45)} ${by - hs * Math.sin(an - 0.45)} L ${bx - hs * Math.cos(an + 0.45)} ${by - hs * Math.sin(an + 0.45)} Z`} fill={c} />}
  </g>;
};

// ---------- the robot (side view, our drawing): two-link arm on a pedestal, a cup on a table. Unit square, drawn at size S. ----------
type Pose = { e: Pt; g: number; held: boolean };          // wrist position, gripper opening 0..1, cup in the gripper
const HOME: Pt = [0.46, 0.30], GRASP: Pt = [0.70, 0.56], LIFT: Pt = [0.62, 0.30], SH: Pt = [0.22, 0.64], LK = 0.33, CUP: Pt = [0.70, 0.64];
const mix = (a: Pt, b: Pt, k: number): Pt => [lerp(a[0], b[0], k), lerp(a[1], b[1], k)];
const ik = (e: Pt) => { const dx = e[0] - SH[0], dy = e[1] - SH[1], d = Math.min(2 * LK - 1e-3, Math.hypot(dx, dy)), a = Math.atan2(dy, dx), b = Math.acos(d / (2 * LK)); return { a1: a - b, b }; };
/** joint read-out for the "State" card, in degrees: shoulder above horizontal, elbow bend, gripper opening */
const joints = (p: Pose) => { const { a1, b } = ik(p.e); return [Math.round((-a1 * 180) / Math.PI), Math.round((2 * b * 180) / Math.PI), Math.round(p.g * 100)]; };
const Robot: React.FC<{ x: number; y: number; S: number; p: Pose; wide?: number }> = ({ x, y, S, p, wide = 0 }) => {
  const { a1 } = ik(p.e), el: Pt = [SH[0] + LK * Math.cos(a1), SH[1] + LK * Math.sin(a1)], u = (v: number) => v * S, cx = p.held ? p.e[0] : CUP[0], cy = p.held ? p.e[1] + 0.08 : CUP[1], fo = 0.045 + 0.035 * p.g;
  return <g transform={`translate(${x} ${y})`}>
    <rect x={-wide} y={u(0.8)} width={S + 2 * wide} height={u(0.035)} rx={4} fill="#6B513A" />
    <path d={`M ${u(cx - 0.062)} ${u(cy)} L ${u(cx + 0.062)} ${u(cy)} L ${u(cx + 0.048)} ${u(cy + 0.16)} L ${u(cx - 0.048)} ${u(cy + 0.16)} Z`} fill={N.red} stroke="#A3202E" strokeWidth={u(0.008)} />
    <rect x={u(SH[0] - 0.07)} y={u(SH[1])} width={u(0.14)} height={u(0.16)} rx={u(0.015)} fill="#55627F" />
    <polyline points={`${u(SH[0])},${u(SH[1])} ${u(el[0])},${u(el[1])} ${u(p.e[0])},${u(p.e[1])}`} fill="none" stroke="#C9D2E6" strokeWidth={u(0.05)} strokeLinecap="round" strokeLinejoin="round" />
    {[SH, el].map((j, i) => <circle key={i} cx={u(j[0])} cy={u(j[1])} r={u(0.034)} fill="#8FA0C2" stroke="#05070C" strokeWidth={u(0.008)} />)}
    <rect x={u(p.e[0] - 0.1)} y={u(p.e[1] - 0.018)} width={u(0.2)} height={u(0.04)} rx={u(0.012)} fill="#8FA0C2" />
    {[-1, 1].map((sg) => <rect key={sg} x={u(p.e[0] + sg * fo - 0.012)} y={u(p.e[1])} width={u(0.024)} height={u(0.13)} rx={u(0.008)} fill="#8FA0C2" />)}
  </g>;
};

// ================= LEFT PANEL: VLA =================
// 4 cycles of CY seconds. In each: image + prompt + state fly into the VLA, it thinks, action tokens fly out, the arm moves one step, the new frame + state fly back.
const CY = LOOP / 4;
const WAY: Pt[] = [HOME, GRASP, LIFT, GRASP, HOME];
const poseVla = (k: number, f: number): Pose => {
  const m = ease((f - 0.62) / 0.24);
  if (k === 0) return { e: mix(WAY[0], WAY[1], m), g: 1 - c01((f - 0.86) / 0.07), held: false };
  if (k === 1) return { e: mix(WAY[1], WAY[2], m), g: 0, held: true };
  if (k === 2) return { e: mix(WAY[2], WAY[3], m), g: 0, held: true };
  return { e: mix(WAY[3], WAY[4], ease((f - 0.68) / 0.24)), g: c01((f - 0.6) / 0.07), held: false };
};
const IN = { x: 50, w: 290 }, VB = { x: 425, y: 300, w: 240, h: 440 }, RC = { x: 750, w: 290 };
export const VlaPanel: React.FC<{ t: number }> = ({ t }) => {
  const k = Math.floor(t / CY) % 4, f = (t % CY) / CY, now = poseVla(k, f), seen = poseVla(k, 0), q = joints(seen);
  const flash = 1 - c01(f / 0.12), think = win(f, 0.22, 0.5, 0.06), out = win(f, 0.44, 0.66, 0.05), moving = win(f, 0.6, 0.9, 0.05), back = win(f, 0.8, 1.0, 0.04);
  const pin: Pt[][] = [[[340, 270], [VB.x, 430]], [[340, 540], [VB.x, 520]], [[340, 790], [VB.x, 610]]];
  const pout: Pt[] = [[VB.x + VB.w, 520], [708, 520], [708, 250], [RC.x, 250]], pact: Pt[] = [[895, 370], [895, 470]];
  const pobs: Pt[] = [[895, 830], [895, 990], [22, 990], [22, 270], [IN.x, 270]], pst: Pt[] = [[22, 790], [IN.x, 790]];
  const filled = Math.floor(c01((f - 0.5) / 0.16) * 4.001) * (f < 0.97 ? 1 : 0);
  return <g>
    {/* wires */}
    {pin.map((p, i) => <Wire key={i} p={p} c={[K.img, K.txt, K.st][i]} t={t} lit={win(f, 0.0, 0.28, 0.05)} />)}
    <Wire p={pout} c={K.act} t={t} lit={out} /><Wire p={pact} c={K.act} t={t} lit={win(f, 0.56, 0.7, 0.05)} />
    <Wire p={pobs} c={K.img} t={t} lit={back} /><Wire p={pst} c={K.st} t={t} lit={back} />
    <Tx x={460} y={1030} s="new frame + state" size={32} c={K.soft} w={600} />
    {/* inputs */}
    <Box x={IN.x} y={130} w={IN.w} h={280} c={K.img} g={flash * 0.8} />
    <Tx x={IN.x + 20} y={164} s="Image" size={34} c={K.img} anchor="start" w={800} />
    <g><rect x={IN.x + 45} y={192} width={200} height={200} rx={10} fill="#16233A" /><Robot x={IN.x + 45} y={192} S={200} p={seen} /></g>
    <Box x={IN.x} y={470} w={IN.w} h={140} c={K.txt} />
    <Tx x={IN.x + 20} y={504} s="Prompt" size={34} c={K.txt} anchor="start" w={800} />
    <Tx x={IN.x + IN.w / 2} y={566} s={'"pick up the cup"'} size={30} c={N.white} w={600} />
    <Box x={IN.x} y={670} w={IN.w} h={240} c={K.st} g={flash * 0.8} />
    <Tx x={IN.x + 20} y={704} s="State" size={34} c={K.st} anchor="start" w={800} />
    {['q1', 'q2', 'grip'].map((nm, i) => { const v = q[i], mx = [90, 180, 100][i], yy = 758 + i * 50;
      return <g key={nm}><Tx x={IN.x + 22} y={yy} s={nm} size={26} c={K.soft} anchor="start" font={MONO} w={600} />
        <rect x={IN.x + 100} y={yy - 9} width={92} height={18} rx={9} fill="#1B2436" /><rect x={IN.x + 100} y={yy - 9} width={Math.max(10, 92 * c01(v / mx))} height={18} rx={9} fill={K.st} />
        <Tx x={IN.x + IN.w - 16} y={yy} s={i < 2 ? `${v}°` : `${v}%`} size={24} c={N.white} anchor="end" font={MONO} w={600} /></g>; })}
    {/* the model */}
    <Box x={VB.x} y={VB.y} w={VB.w} h={VB.h} c={N.white} g={0.25 + 0.75 * think} r={26} sw={4} />
    <Tx x={VB.x + VB.w / 2} y={VB.y + 92} s="VLA" size={84} w={800} />
    {Array.from({ length: 20 }, (_, i) => { const r = Math.floor(i / 4), cix = i % 4, ph = c01((f - 0.22) / 0.26) * 6 - r - cix * 0.25, on = think * c01(1 - Math.abs(ph - 0.5));
      return <rect key={i} x={VB.x + 40 + cix * 43} y={VB.y + 178 + r * 46} width={31} height={31} rx={7} fill={[K.img, K.txt, K.st, K.act][(r + cix) % 4]} opacity={0.16 + 0.84 * on} />; })}
    {/* action */}
    <Box x={RC.x} y={130} w={RC.w} h={240} c={K.act} g={out * 0.7} />
    <Tx x={RC.x + 20} y={164} s="Action" size={34} c={K.act} anchor="start" w={800} />
    {[0, 1, 2, 3].map((i) => <g key={i}><rect x={RC.x + 26 + i * 62} y={206} width={52} height={76} rx={10} fill={i < filled ? K.act : '#1B2436'} opacity={i < filled ? 1 : 0.9} />
      <Tx x={RC.x + 52 + i * 62} y={244} s={`a${i + 1}`} size={24} c={i < filled ? '#05070C' : N.dim} font={MONO} w={700} /></g>)}
    <Tx x={RC.x + RC.w / 2} y={328} s="joint targets" size={26} c={K.soft} w={600} />
    {/* robot */}
    <Box x={RC.x} y={470} w={RC.w} h={360} c={K.soft} g={moving * 0.6} />
    <Tx x={RC.x + 20} y={504} s="Robot" size={34} c={K.soft} anchor="start" w={800} />
    <Robot x={RC.x + 15} y={548} S={260} p={now} />
    {/* moving chips */}
    <Fly t={f} a={0.02} b={0.24} p={pin[0]} s="img" c={K.img} /><Fly t={f} a={0.05} b={0.26} p={pin[1]} s="text" c={K.txt} /><Fly t={f} a={0.08} b={0.28} p={pin[2]} s="q" c={K.st} font={MONO} />
    {[0, 1, 2, 3].map((i) => <Fly key={i} t={f} a={0.44 + i * 0.04} b={0.56 + i * 0.04} p={pout} c={K.act} />)}
    {[0, 1].map((i) => <Fly key={i} t={f} a={0.57 + i * 0.04} b={0.64 + i * 0.04} p={pact} c={K.act} />)}
    <Fly t={f} a={0.8} b={1.0} p={pobs} c={K.img} /><Fly t={f} a={0.83} b={1.0} p={[pobs[0], pobs[1], pobs[2], pst[0], pst[1]]} c={K.st} />
  </g>;
};

// ================= RIGHT PANEL: agentic workflow =================
// One pass in LOOP seconds: task in -> the VLM plans -> calls Code (skill) -> result back -> calls VLA -> robot acts -> observation back -> verify -> reset.
const A = { task: 0.3, plan: 1.0, callC: 2.2, run: 3.0, ret: 3.9, callV: 4.7, act: 5.5, obs: 7.3, check: 8.3, reset: 9.1 };
const poseAg = (t: number): Pose => {
  if (t < 5.7) return { e: HOME, g: 1, held: false };
  if (t < 6.6) return { e: mix(HOME, GRASP, ease((t - 5.7) / 0.7)), g: 1 - c01((t - 6.4) / 0.2), held: false };
  if (t < 9.1) return { e: mix(GRASP, LIFT, ease((t - 6.6) / 0.6)), g: 0, held: true };
  if (t < 9.45) return { e: mix(LIFT, GRASP, ease((t - 9.1) / 0.35)), g: 0, held: true };
  return { e: mix(GRASP, HOME, ease((t - 9.55) / 0.4)), g: c01((t - 9.45) / 0.1), held: false };
};
const VM = { x: 180, y: 150, w: 720, h: 270 }, CB = { x: 80, y: 600, w: 420, h: 260 }, VA = { x: 590, y: 600, w: 400, h: 130 }, RB = { x: 590, y: 800, w: 400, h: 250 };
const STEPS = ['1  locate cup', '2  pick up cup', '3  verify'];
export const AgenticPanel: React.FC<{ t: number }> = ({ t }) => {
  const live = 1 - c01((t - A.reset) / 0.6);                                                  // plan + ticks fade out before the loop closes
  const pTask: Pt[] = [[540, 96], [540, VM.y]], pCall: Pt[] = [[250, VM.y + VM.h], [250, CB.y]], pRet: Pt[] = [[390, CB.y], [390, VM.y + VM.h]];
  const pV: Pt[] = [[750, VM.y + VM.h], [750, VA.y]], pAct: Pt[] = [[750, VA.y + VA.h], [750, RB.y]], pObs: Pt[] = [[RB.x + RB.w, 925], [1034, 925], [1034, 285], [VM.x + VM.w, 285]];
  const think = Math.max(win(t, A.plan, A.callC, 0.15), win(t, A.ret + 0.7, A.callV + 0.1, 0.12), win(t, A.check, A.reset, 0.15));
  const stepOn = [win(t, A.callC - 0.2, A.ret + 0.8, 0.15), win(t, A.callV - 0.2, A.check, 0.15), win(t, A.check, A.reset, 0.15)];
  const stepDone = [c01((t - A.ret - 0.75) / 0.2), c01((t - A.check + 0.05) / 0.2), c01((t - A.check - 0.5) / 0.2)];
  const codeRun = win(t, A.run - 0.05, A.ret + 0.1, 0.12), vlaRun = win(t, A.act - 0.05, A.obs, 0.15);
  const CODE = ['def locate(obj):', '  box = detect(obj)', '  return pose(box)'];
  return <g>
    {/* wires */}
    <Wire p={pTask} c={K.vlm} t={t} lit={win(t, A.task, A.plan, 0.1)} />
    <Wire p={pCall} c={K.code} t={t} lit={win(t, A.callC, A.run, 0.1)} /><Wire p={pRet} c={K.code} t={t} lit={win(t, A.ret, A.ret + 0.8, 0.1)} />
    <Wire p={pV} c={K.act} t={t} lit={win(t, A.callV, A.act, 0.1)} /><Wire p={pAct} c={K.act} t={t} lit={vlaRun} />
    <Wire p={pObs} c={K.img} t={t} lit={win(t, A.obs, A.check, 0.1)} />
    <Tx x={128} y={510} s="call" size={30} c={K.soft} anchor="end" w={600} /><Tx x={522} y={510} s="result" size={30} c={K.soft} anchor="start" w={600} />
    <Tx x={856} y={545} s="call" size={30} c={K.soft} anchor="start" w={600} /><Tx x={1014} y={468} s="observation" size={30} c={K.soft} anchor="end" w={600} />
    {/* task */}
    <Tx x={540} y={56} s={'Task: "clear the table"'} size={36} c={K.vlm} w={700} />
    {/* orchestrator */}
    <Box x={VM.x} y={VM.y} w={VM.w} h={VM.h} c={K.vlm} g={0.25 + 0.75 * think} r={26} sw={4} />
    <Tx x={VM.x + 170} y={VM.y + 108} s="VLM" size={84} w={800} /><Tx x={VM.x + 170} y={VM.y + 186} s="Orchestrator" size={34} c={K.vlm} w={700} />
    {STEPS.map((st, i) => { const ap = c01((t - A.plan - 0.2 - i * 0.3) / 0.25) * live, yy = VM.y + 30 + i * 74, on = stepOn[i] * live, dn = stepDone[i] * live;
      return <g key={i} opacity={ap}><Box x={VM.x + 350} y={yy} w={340} h={60} c={on > 0.05 ? K.vlm : '#33405C'} g={on * 0.6} r={14} sw={2.5} fill={on > 0.05 ? 'rgba(245,208,107,0.14)' : 'rgba(27,36,54,0.7)'} />
        <Tx x={VM.x + 370} y={yy + 31} s={st} size={30} c={dn > 0.5 ? K.soft : N.white} anchor="start" w={600} />
        <path d={`M ${VM.x + 642} ${yy + 31} l 10 11 l 20 -24`} fill="none" stroke={K.txt} strokeWidth={6} strokeLinecap="round" strokeLinejoin="round" opacity={dn} /></g>; })}
    {/* tools */}
    <Tx x={CB.x} y={566} s="TOOLS" size={26} c={N.dim} anchor="start" w={700} />
    <Box x={CB.x} y={CB.y} w={CB.w} h={CB.h} c={K.code} g={codeRun * 0.9} />
    <Tx x={CB.x + 24} y={CB.y + 46} s="Code (Skill)" size={40} c={K.code} anchor="start" w={800} />
    {CODE.map((ln, i) => { const on = win(t, A.run + i * 0.28, A.run + i * 0.28 + 0.4, 0.1);
      return <g key={i}><rect x={CB.x + 16} y={CB.y + 92 + i * 50} width={CB.w - 32} height={42} rx={8} fill={K.code} opacity={0.22 * on} />
        <Tx x={CB.x + 28} y={CB.y + 114 + i * 50} s={ln} size={27} c={on > 0.3 ? N.white : K.soft} anchor="start" font={MONO} w={600} /></g>; })}
    <Box x={VA.x} y={VA.y} w={VA.w} h={VA.h} c={N.white} g={vlaRun * 0.9} r={22} sw={4} />
    <Tx x={VA.x + VA.w / 2} y={VA.y + VA.h / 2 + 2} s="VLA" size={68} w={800} />
    <Box x={RB.x} y={RB.y} w={RB.w} h={RB.h} c={K.soft} g={vlaRun * 0.5} />
    <Tx x={RB.x + 20} y={RB.y + 34} s="Robot" size={32} c={K.soft} anchor="start" w={800} />
    <Robot x={RB.x + 110} y={RB.y + 12} S={230} p={poseAg(t)} wide={60} />
    {/* moving chips */}
    <Fly t={t} a={A.task} b={A.plan} p={pTask} s="task" c={K.vlm} />
    <Fly t={t} a={A.callC} b={A.run} p={pCall} s={'locate("cup")'} c={K.code} font={MONO} size={22} />
    <Fly t={t} a={A.ret} b={A.ret + 0.8} p={pRet} s="x 0.42  y 0.18" c={K.code} font={MONO} size={22} />
    <Fly t={t} a={A.callV} b={A.act} p={pV} s={'"pick up cup"'} c={K.act} size={24} />
    {Array.from({ length: 7 }, (_, i) => <Fly key={i} t={t} a={A.act + i * 0.24} b={A.act + i * 0.24 + 0.3} p={pAct} c={K.act} />)}
    <Fly t={t} a={A.obs} b={A.check} p={pObs} s="img" c={K.img} />
  </g>;
};

// ================= compositions =================
const useT = () => (useCurrentFrame() / FPS) % LOOP;
const Sq: React.FC<{ children: React.ReactNode }> = ({ children }) => <AbsoluteFill><NeonBG /><svg viewBox="0 0 1080 1080" width={1080} height={1080} style={{ position: 'absolute' }}>{children}</svg></AbsoluteFill>;
export const Vla: React.FC = () => <Sq><VlaPanel t={useT()} /></Sq>;
export const Agentic: React.FC = () => <Sq><AgenticPanel t={useT()} /></Sq>;
export const Slide: React.FC = () => {
  const t = useT(), S = 0.75, PW = 1080 * S, py = 236, xs = [100, 1920 - 100 - PW];
  return <AbsoluteFill><NeonBG /><svg viewBox="0 0 1920 1080" width={1920} height={1080} style={{ position: 'absolute' }}>
    <Tx x={100} y={62} s="Model → Agentic workflow" size={54} anchor="start" w={800} /><Tx x={100} y={126} s="VLA → Agentic robot" size={40} c={K.soft} anchor="start" w={600} />
    {['VLA', 'Agentic workflow'].map((nm, i) => <g key={nm}><Tx x={xs[i] + PW / 2} y={202} s={nm} size={38} c={K.soft} w={700} />
      <rect x={xs[i]} y={py} width={PW} height={PW} rx={30} fill="rgba(5,7,12,0.55)" stroke="#55627F" strokeWidth={3} strokeDasharray="14 12" /></g>)}
    <g transform={`translate(${xs[0]} ${py}) scale(${S})`}><VlaPanel t={t} /></g>
    <g transform={`translate(${xs[1]} ${py}) scale(${S})`}><AgenticPanel t={t} /></g>
    <g opacity={0.9}><line x1={xs[0] + PW + 30} y1={py + PW / 2} x2={xs[1] - 34} y2={py + PW / 2} stroke={N.white} strokeWidth={6} /><path d={`M ${xs[1] - 22} ${py + PW / 2} l -22 -15 l 0 30 Z`} fill={N.white} /></g>
  </svg></AbsoluteFill>;
};
