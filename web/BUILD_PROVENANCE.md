# Implementation provenance

- New UI work started after the scheduled trigger at 2026-12-10 13:00:03 KST.
- All application code in src/, tools/unpack-assets.mjs, index.html and styling was authored for this run after that time.
- Previous replay_ui source was not copied, ported or adapted. MuJoCo/Three.js/Spark are third-party runtime dependencies.
- Only assets and recorded data were transferred from the Mac mini. The asset archive includes a per-file SHA-256 manifest.
- Protected Mac mini source files and running Qwen experiments were not modified.
- Comparison results retain condition labels: gpt-6-luna and simulator ground-truth coordinates.
