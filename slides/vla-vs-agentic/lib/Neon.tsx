// "Neon diagram" look for the learn-to-X series (Jeff's reference reel, 2026-11-21): dark background with a faint grid,
// red / white / cyan line diagrams, a fixed question title, a yellow fact chip under it, big title cards, and
// bold ALL-CAPS captions (2-3 words at a time, revealed word by word with the voice, keyword in yellow).
import React from 'react';
import { AbsoluteFill } from 'remotion';
import { loadFont } from '@remotion/google-fonts/Montserrat';
import { MONO, W } from './brand';
import { Word } from './data';

export const HEAVY = loadFont('normal', { weights: ['800', '900'], subsets: ['latin'] }).fontFamily;
export const N = { bg: '#05070C', red: '#FF3B4E', cyan: '#3DF2FF', white: '#F4F7FF', yellow: '#FFE14A', dim: '#6C7690', line: '#1B2436' };
export const glow = (c: string, r = 18) => `0 0 ${r}px ${c}99, 0 0 ${r * 2.4}px ${c}44`;
const c01 = (x: number) => Math.min(1, Math.max(0, x));
/** overshoot pop: 0 -> 1.12 -> 1 */
export const pop = (k: number) => { k = c01(k); return k < 0.6 ? 1.12 * (k / 0.6) : 1.12 - 0.12 * ((k - 0.6) / 0.4); };

export const NeonBG: React.FC<{ cell?: number }> = ({ cell = 54 }) => (
  <AbsoluteFill style={{ backgroundColor: N.bg, backgroundImage: `linear-gradient(${N.line} 1.5px, transparent 1.5px), linear-gradient(90deg, ${N.line} 1.5px, transparent 1.5px)`, backgroundSize: `${cell}px ${cell}px` }}>
    <AbsoluteFill style={{ background: 'radial-gradient(ellipse at 50% 45%, rgba(5,7,12,0) 30%, rgba(5,7,12,0.92) 100%)' }} />
  </AbsoluteFill>
);

/** the question, fixed at the top for the whole video. text uses explicit \n */
export const TitleBar: React.FC<{ text: string; y?: number; size?: number }> = ({ text, y = 172, size = 68 }) => (
  <div style={{ position: 'absolute', top: y, width: '100%', textAlign: 'center', whiteSpace: 'pre', fontFamily: HEAVY, fontWeight: 900, fontSize: size, lineHeight: 1.08, color: N.white, letterSpacing: 0.5,
    textShadow: '0 4px 18px rgba(0,0,0,0.95), 0 0 3px #000' }}>{text}</div>
);

/** small yellow fact line under the title. k = 0..1 appear */
export const FactChip: React.FC<{ text: string; k: number; y?: number }> = ({ text, k, y = 338 }) => k <= 0 ? null : (
  <div style={{ position: 'absolute', top: y, width: '100%', display: 'flex', justifyContent: 'center', opacity: c01(k), transform: `translateY(${(1 - c01(k)) * 10}px)` }}>
    <div style={{ fontFamily: MONO, fontWeight: 700, fontSize: 34, color: N.yellow, letterSpacing: 2, padding: '6px 18px', borderTop: `2px solid ${N.yellow}88`, borderBottom: `2px solid ${N.yellow}88`, whiteSpace: 'pre', textShadow: '0 2px 10px #000' }}>{text}</div>
  </div>
);

/** big centred card line(s). k = seconds since it appeared / 0.25 */
export const Card: React.FC<{ text: string; y: number; k: number; size?: number; color?: string }> = ({ text, y, k, size = 150, color = N.white }) => {
  if (k <= 0) return null;
  const n = Math.max(...text.split('\n').map((l) => l.length)), fs = Math.min(size, 960 / (0.7 * n));
  return <div style={{ position: 'absolute', top: y, width: '100%', textAlign: 'center', whiteSpace: 'pre', fontFamily: HEAVY, fontWeight: 900, fontSize: fs, lineHeight: 1.05, color, opacity: c01(k * 2),
    transform: `scale(${pop(k)})`, textShadow: `${glow(color, 22)}, 0 6px 26px #000` }}>{text}</div>;
};

export function capGroups(words: Word[], maxWords = 3, maxChars = 17) {
  const out: Word[][] = []; let cur: Word[] = [], n = 0;
  words.forEach((w, i) => {
    cur.push(w); n += w.text.length + 1; const nx = words[i + 1];
    if (!nx || /[.,!?:;]$/.test(w.text) || cur.length >= maxWords || nx.segment !== w.segment || n + nx.text.length > maxChars) { out.push(cur); cur = []; n = 0; }
  });
  return out;
}
/** ALL-CAPS captions: 2-3 words on screen, each word appears as it is spoken, keywords yellow */
export const CapsCaptions: React.FC<{ words: Word[]; t: number; top?: number; size?: number }> = ({ words, t, top = 1345, size = 88 }) => {
  const gs = React.useMemo(() => capGroups(words), [words]);
  const i = gs.findIndex((g, k) => t >= g[0].start - 0.06 && (k + 1 >= gs.length || t < gs[k + 1][0].start - 0.06));
  const g = gs[i]; if (!g || t > g[g.length - 1].end + 0.7) return null;
  const clean = (s: string) => s.replace(/[.,:;]+$/, '').toUpperCase();
  const chars = g.reduce((a, w) => a + clean(w.text).length + 1, 0), fs = Math.min(size, 980 / (0.74 * chars));
  return (
    <div style={{ position: 'absolute', top, width: W, textAlign: 'center', whiteSpace: 'nowrap', fontFamily: HEAVY, fontWeight: 900, fontSize: fs, lineHeight: 1.1, letterSpacing: 0.5 }}>
      {g.map((w, k) => {
        const a = c01((t - w.start + 0.04) / 0.1);
        return <span key={k} style={{ display: 'inline-block', margin: '0 0.14em', opacity: a > 0 ? 1 : 0, transform: `scale(${0.85 + 0.15 * pop(a)})`, color: w.key ? N.yellow : N.white,
          WebkitTextStroke: '10px #000', paintOrder: 'stroke fill', textShadow: w.key ? `0 0 26px ${N.yellow}66, 0 6px 14px #000` : '0 6px 14px #000' } as React.CSSProperties}>{clean(w.text)}</span>;
      })}
    </div>
  );
};

/** a number that pops in (scores): k = (t - at) / 0.2, fades after `hold` seconds if given */
export const Pop: React.FC<{ text: string; x: number; y: number; t: number; at: number; hold?: number; color?: string; size?: number; rise?: number }> = ({ text, x, y, t, at, hold = 1e9, color = N.white, size = 110, rise = 0 }) => {
  if (t < at || t > at + hold + 0.25) return null;
  const k = (t - at) / 0.2, out = c01((t - at - hold) / 0.25);
  return <div style={{ position: 'absolute', left: x, top: y - rise * c01((t - at) / Math.min(hold, 1.2)), transform: `translate(-50%, -50%) scale(${pop(k)})`, opacity: (1 - out) * c01(k * 2), fontFamily: HEAVY, fontWeight: 900, fontSize: size, color,
    textShadow: `${glow(color, 20)}, 0 4px 16px #000`, whiteSpace: 'pre' }}>{text}</div>;
};
