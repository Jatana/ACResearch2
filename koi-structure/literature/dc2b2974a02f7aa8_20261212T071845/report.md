# What methods are used to convert MIDI into musical notation?

**Query hash:** `dc2b2974a02f7aa8`  
**Date:** 2026-12-12  
**Workers:** 4  
**Papers:** 4  
**RW critic:** 90/100 (pass)  
**Backend:** multi-agent

## Clusters

### Metrically guided neural transcription

These methods explicitly recover beat or downbeat structure and use it to regularize expressive MIDI timing into score timing and attributes.

#### DuET: Note-Frame Dual Encoding for Piano Performance-to-Score Transcription

2026 · Wei Zeng, Ye Wang · https://arxiv.org/abs/2610.21467

**TLDR.** A dual-encoder Transformer fuses note events with beat/downbeat frames before autoregressively decoding score attributes.

**Answer to the question.** It converts performance MIDI by jointly learning note-level transcription and frame-level metrical tracking, connecting the streams with bidirectional cross-attention and predicting structured score attributes autoregressively.

**Quotes.**

> jointly learns note-level performance MIDI-to-score (PM2S) transcription and frame-level beat and downbeat tracking.
>
> — Shows that score conversion is learned together with metric tracking.

> Bidirectional cross-attention connects note and frame encoders
>
> — Identifies how the two representations are fused.

#### PERFORMANCE MIDI-TO-SCORE CONVERSION BY NEURAL BEAT TRACKING

2022 · Lele Liu, Qiuqiang Kong, Veronica Morfi, Emmanouil Benetos · https://www.zotero.org/users/22906702/items/B4YMS9T3

**TLDR.** A CRNN performs neural beat tracking and quantizes note times while predicting key, meter, and hand parts.

**Answer to the question.** It uses a CRNN to decide whether notes fall on beats, predict quantized times for beat and non-beat notes, and estimate key signatures, time signatures, and hand parts.

**Quotes.**

> we propose a MIDI-to-score quantisation method using a convolutional-recurrent neural network (CRNN) trained on MIDI note sequences to predict whether notes are on beats.
>
> — Identifies CRNN beat tracking as the core conversion method.

> Then, we expand the CRNN model to predict the quantised times for all beat and non-beat notes.
>
> — Shows how expressive note timing is converted to score time.

### Tokenized Transformer score transduction

This method formulates the complete mapping as sequence-to-sequence translation over a compact symbolic representation.

#### End-to-end Piano Performance-MIDI to Score Conversion with Transformers

2024 · Tim Beyer, Angela Dai · https://arxiv.org/abs/2410.00210

**TLDR.** A Transformer translates performance MIDI directly into tokenized score sequences using compound-token quantization.

**Answer to the question.** It frames conversion as sequence-to-sequence translation rather than note-wise classification and uses compound tokens to quantize continuous values while preserving detailed notation.

**Quotes.**

> sequence-tosequence translation rather than note-wise classification
>
> — Identifies the task formulation.

> custom tokenization stage based on compound tokens
>
> — Identifies the score serialization method.

### Causal hybrid real-time transcription

This method uses a note-synchronous online model for immediate notation, improved by an offline teacher and periodic offline revisions.

#### Real-Time Hybrid Performance-MIDI-to-Score Transcription with Offline-to-Online Knowledge Distillation

2026 · Lynn Ye, Roger Dannenberg, Chris Donahue · https://arxiv.org/abs/2611.38049

**TLDR.** A zero-lookahead online model is trained from an offline teacher and periodically refined offline.

**Answer to the question.** It performs strictly causal event-synchronous conversion after every MIDI note, uses note-aligned knowledge distillation from an offline teacher, and combines immediate predictions with offline refinement.

**Quotes.**

> updates the score after every note with zero lookahead
>
> — Establishes causal real-time conversion.

> note-aligned knowledge distillation from an offline teacher
>
> — Identifies the teacher-student training method.

> immediate online predictions with periodic offline refinement
>
> — Identifies the hybrid deployment method.

## Paper assignments

| Paper | Primary cluster | Other membership | Score |
|---|---|---|---:|
| DuET | Metrically guided neural transcription | Tokenized Transformer score transduction | 0.94 |
| Neural Beat Tracking | Metrically guided neural transcription | — | 0.97 |
| End-to-end Transformer | Tokenized Transformer score transduction | — | 0.96 |
| Real-Time Hybrid | Causal hybrid real-time transcription | — | 0.99 |

## Related Work

Across the selected work, performance-MIDI-to-score conversion is treated as recovery of discrete score time and structural notation from expressive note timing. The main methods differ in how they represent meter, serialize score attributes, and use future context.

Metrically guided methods [1, 2] explicitly estimate beat structure to anchor rhythmic quantization. They range from a CRNN that decides whether notes fall on beats and predicts quantized onset times, key and time signatures, and hand parts [2] to a Dual-Encoder Transformer that jointly models notes and beat/downbeat frames, exchanges context through bidirectional cross-attention, and autoregressively decodes structured score attributes [1]. By contrast, [3] casts the entire mapping as Transformer sequence-to-sequence translation rather than note-wise classification and uses compound tokens to quantize continuous performance values and serialize detailed notation. This shares autoregressive Transformer decoding with [1], but it does not make a separate frame-level metrical stream the organizing mechanism.

A separate real-time method [4] makes transcription strictly causal and event-synchronous: it updates the score after each note with no lookahead, transfers knowledge from an offline teacher through note-aligned distillation, and combines immediate output with periodic offline refinement. The selected methods therefore comprise explicit beat-aware neural quantization, tokenized end-to-end sequence transduction, dual note/frame metrical decoding, and a causal teacher-student hybrid for live notation; earlier probabilistic, statistical, and HMM-based pipelines appear mainly as the approaches these learned systems replace or outperform.

[1] DuET: Note-Frame Dual Encoding for Piano Performance-to-Score Transcription — https://arxiv.org/abs/2610.21467  
[2] PERFORMANCE MIDI-TO-SCORE CONVERSION BY NEURAL BEAT TRACKING — https://www.zotero.org/users/22906702/items/B4YMS9T3  
[3] End-to-end Piano Performance-MIDI to Score Conversion with Transformers — https://arxiv.org/abs/2410.00210  
[4] Real-Time Hybrid Performance-MIDI-to-Score Transcription with Offline-to-Online Knowledge Distillation — https://arxiv.org/abs/2611.38049

## Similarity evidence

- DuET ↔ End-to-end Transformer: 2 similar votes, mean confidence 0.885. Both use Transformer-based autoregressive score prediction; DuET adds explicit note/frame metrical modeling.
- DuET ↔ Neural Beat Tracking: 2 similar votes, mean confidence 0.900. Both couple learned beat structure to note-level transcription, despite using different neural architectures.
- The real-time hybrid method received two high-confidence dissimilar votes against each offline method because causality, knowledge distillation, and periodic refinement define a distinct solution mechanism.

## RW critique

**Score:** 90/100 · **Pass:** yes

The critic found that the overview directly identifies and contrasts the four method families and remains continuous, cited survey prose. Minor follow-ups are to compare output attributes more systematically and to separate the historical probabilistic/statistical and HMM comparisons.
