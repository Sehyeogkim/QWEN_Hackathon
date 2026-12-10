import { useEffect, useState } from 'react';
import { continueRender, delayRender, staticFile } from 'remotion';

export type Geom = { name: string; body: number; type: string; size: number[]; pos: number[]; quat: number[]; rgba: number[]; group?: number; mesh?: string; material?: string; matRgba?: number[] };
export type Bake = { fps: number; duration: number; bodies: string[]; geoms: Geom[]; frames: number[][]; meta: Record<string, any> };
export type Word = { text: string; start: number; end: number; segment: string; key: boolean };
export type Words = { duration: number; segments: { id: string; start: number; end: number }[]; words: Word[] };

const cache = new Map<string, Promise<any>>();
export const fetchJson = (path: string) => {
  if (!cache.has(path)) cache.set(path, fetch(staticFile(path)).then((r) => r.json()));
  return cache.get(path)!;
};

/** load several JSON files from the public dir (the video folder) before rendering */
export function useJsons<T = any>(paths: string[]): Record<string, T> | null {
  const [data, setData] = useState<Record<string, T> | null>(null);
  const [handle] = useState(() => delayRender('load ' + paths.join(',')));
  useEffect(() => {
    Promise.all(paths.map(fetchJson)).then((vals) => {
      setData(Object.fromEntries(paths.map((p, i) => [p, vals[i]])));
      continueRender(handle);
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  return data;
}

export const frameAt = (b: Bake, t: number) => b.frames[Math.min(b.frames.length - 1, Math.max(0, Math.round(t * b.fps)))];
export const bodyPos = (b: Bake, name: string, t: number): [number, number, number] => {
  const i = b.bodies.indexOf(name), f = frameAt(b, t);
  return [f[7 * i], f[7 * i + 1], f[7 * i + 2]];
};
