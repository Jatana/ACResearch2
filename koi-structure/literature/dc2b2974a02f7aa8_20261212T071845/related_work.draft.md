# Related Work

Across the selected work, performance-MIDI-to-score conversion is treated as recovery of discrete score time and structural notation from expressive note timing. The main methods differ in how they represent meter, serialize score attributes, and use future context.

Metrically guided methods [1, 2] explicitly estimate beat structure to anchor rhythmic quantization. They range from a CRNN that decides whether notes fall on beats and predicts quantized onset times, key and time signatures, and hand parts [2] to a Dual-Encoder Transformer that jointly models notes and beat/downbeat frames, exchanges context through bidirectional cross-attention, and autoregressively decodes structured score attributes [1]. By contrast, [3] casts the entire mapping as Transformer sequence-to-sequence translation rather than note-wise classification and uses compound tokens to quantize continuous performance values and serialize detailed notation. This shares autoregressive Transformer decoding with [1], but it does not make a separate frame-level metrical stream the organizing mechanism.

A separate real-time method [4] makes transcription strictly causal and event-synchronous: it updates the score after each note with no lookahead, transfers knowledge from an offline teacher through note-aligned distillation, and combines immediate output with periodic offline refinement. The selected methods therefore comprise explicit beat-aware neural quantization, tokenized end-to-end sequence transduction, dual note/frame metrical decoding, and a causal teacher-student hybrid for live notation; earlier probabilistic, statistical, and HMM-based pipelines appear mainly as the approaches these learned systems replace or outperform.

[1] DuET: Note-Frame Dual Encoding for Piano Performance-to-Score Transcription — https://arxiv.org/abs/2610.21467  
[2] PERFORMANCE MIDI-TO-SCORE CONVERSION BY NEURAL BEAT TRACKING — https://www.zotero.org/users/22906702/items/B4YMS9T3  
[3] End-to-end Piano Performance-MIDI to Score Conversion with Transformers — https://arxiv.org/abs/2410.00210  
[4] Real-Time Hybrid Performance-MIDI-to-Score Transcription with Offline-to-Online Knowledge Distillation — https://arxiv.org/abs/2611.38049
