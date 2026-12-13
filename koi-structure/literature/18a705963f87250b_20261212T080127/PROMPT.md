Use the skill `literature-cluster-orchestrator` (.cursor/skills/literature-cluster-orchestrator/SKILL.md).

Run the full multi-agent protocol (partition → worker findings → cross-judgments → orchestrator clusters + Related Work) for this staged literature job.

## Research question
What conversion method can you propose based on these articles?

## Staged inputs (already selected by the user)
- Papers JSON: `/Users/jatana/Documents/tree/ACResearch2/koi-structure/literature/18a705963f87250b_20261212T080127/input.json`
- Output directory: `/Users/jatana/Documents/tree/ACResearch2/koi-structure/literature/18a705963f87250b_20261212T080127/`
- run_id: `18a705963f87250b_20261212T080127`
- query_hash: `18a705963f87250b` (question fingerprint only — not the directory name)

## Selected papers (4)
1. PERFORMANCE MIDI-TO-SCORE CONVERSION BY NEURAL BEAT TRACKING
   2022 · Lele Liu, Qiuqiang Kong, Veronica Morfi, Emmanouil Benetos
   https://www.zotero.org/users/22906702/items/B4YMS9T3
2. End-to-end Piano Performance-MIDI to Score Conversion with Transformers
   2024 · Tim Beyer, Angela Dai
   https://arxiv.org/abs/2410.00210
3. DuET: Note-Frame Dual Encoding for Piano Performance-to-Score Transcription
   2026 · Wei Zeng, Ye Wang
   https://arxiv.org/abs/2610.21467
4. Real-Time Hybrid Performance-MIDI-to-Score Transcription with Offline-to-Online Knowledge Distillation
   2026 · Lynn Ye, Roger Dannenberg, Chris Donahue
   https://arxiv.org/abs/2611.38049

## Required outputs (write under the output directory)
Follow the skill storage contract exactly:
- `input.json` is already written — read papers + abstracts from it (fetch PDF/HTML text when useful)
- `workers/wXX_findings.json`, `workers/wXX_judgments.json`
- `findings.json`, `similarity.json`
- `related_work.draft.md`, then critic→revise → `related_work.md`, `rw_critique.json`, `report.md`
- In `report.md` / cluster UI: each paper under a cluster must show **TLDR**, **answer to the question**, and **quotes** (from findings)
- `index.json` (machine-readable manifest for the UI; include both `run_id` and `query_hash`)
- Upsert this run into `../index.json` keyed by **`run_id` only** (never replace other history rows that share the same question / query_hash)

Do not invent paper titles. Every selected paper must land in a primary cluster.
Related Work must be continuous survey prose with contrast across groups
(`[1, 2, 3]` vs `[4, 5]`), never one paragraph/heading per cluster.
After the draft Related Work, run the RW Critic (does it answer the research question?)
and revise from the comments (up to 2 rounds) before finalizing `report.md`.
When finished, leave `report.md` ready for the Literature page to poll and render.
