import React from 'react';
import { Composition, registerRoot } from 'remotion';
import { Vla, Agentic, Slide, FPS, LOOP } from './Video';

const n = Math.round(FPS * LOOP);
registerRoot(() => <>
  <Composition id="Vla" component={Vla} width={1080} height={1080} fps={FPS} durationInFrames={n} />
  <Composition id="Agentic" component={Agentic} width={1080} height={1080} fps={FPS} durationInFrames={n} />
  <Composition id="Slide" component={Slide} width={1920} height={1080} fps={FPS} durationInFrames={n} />
</>);
