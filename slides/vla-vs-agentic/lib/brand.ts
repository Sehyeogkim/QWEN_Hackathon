import { loadFont as loadInter } from '@remotion/google-fonts/Inter';
import { loadFont as loadMono } from '@remotion/google-fonts/JetBrainsMono';

export const SANS = loadInter('normal', { weights: ['500', '700', '800'], subsets: ['latin'] }).fontFamily;
export const MONO = loadMono('normal', { weights: ['400', '600', '700'], subsets: ['latin'] }).fontFamily;

export const C = {
  ink: '#070B16', ink2: '#121A33', navy: '#0E1530',
  cyan: '#5EE7DF', violet: '#8B7CF6', text: '#E8ECF5', mute: '#8A93AD',
  good: '#5EE7DF', bad: '#FF6B8A',
};
export const GRAD = `linear-gradient(90deg, ${C.cyan}, ${C.violet})`;
export const W = 1080, H = 1920, FPS = 30;
