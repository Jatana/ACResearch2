# What conversion method can you propose based on these articles?

**Query hash:** `18a705963f87250b`  
**Date:** 2026-12-12  
**Workers:** 4  
**Papers:** 4  
**RW critic:** 97/100 (pass)

## Proposed conversion method

I propose a **hybrid metric-aware teacher–student performance-MIDI-to-score converter**. Its offline teacher is a dual note/frame Transformer: one encoder represents MIDI note events, the other tracks beat and downbeat context, bidirectional cross-attention fuses them, and a shared temporal–pitch positional representation preserves performance-time and pitch relations. An autoregressive decoder emits quantised compound score tokens, including score timing and supported notation attributes such as key/time signature and staff or hand assignment.

For live use, train a strictly causal event-synchronous student by note-aligned distillation from that offline teacher. The student emits a score update after every note with no lookahead; the offline teacher periodically reprocesses the accumulated performance and corrects the score through the same token representation. This combines the metric modeling and structured decoding of the first three articles with the low-latency online/offline arrangement of the fourth. It is a proposed synthesis, not a configuration already evaluated in any one article.

Suggested evaluation should report MUSTER and MV2H for notation accuracy, latency for the online path, and the improvement obtained by periodic offline refinement. Because the supplied evidence contains abstracts rather than full papers, implementation details and interoperability of the components still require experimental validation.

## Clusters

### Metric-aware offline score reconstruction

These methods learn to recover structured notation from expressive performance timing through beat-aware quantisation, compact score-token generation, or joint note/frame modeling. Their shared role in the proposal is the high-quality offline teacher.

#### DuET: Note-Frame Dual Encoding for Piano Performance-to-Score Transcription

2026 · Wei Zeng, Ye Wang · https://arxiv.org/abs/2610.21467

**TLDR.** Jointly encode notes and frame-level metric context, then decode score attributes with cross-attention and time–pitch positional encoding.

**Answer to the question.** Use a dual-encoder Transformer with note and beat/downbeat streams, bidirectional cross-attention, alternating autoregressive decoding, and TimeRoPE/TPRoPE.

**Quotes.**

> We introduce DuET, aDual-EncoderTransformer that jointly learns note-level performance MIDI-to-score (PM2S) transcription and frame-level beat and downbeat tracking.
>
> — Supports joint note-level transcription and frame-level metric tracking.

> Bidirectional cross-attention connects note and frame encoders, while an autoregressive decoder alternates between their representations to predict structured score attributes.
>
> — Supports the fusion and decoding mechanism.

#### End-to-end Piano Performance-MIDI to Score Conversion with Transformers

2024 · Tim Beyer, Angela Dai · https://arxiv.org/abs/2410.00210

**TLDR.** Translate performance MIDI directly to notation as a Transformer sequence-to-sequence task over quantised compound tokens.

**Answer to the question.** Use an end-to-end Transformer with compound-token serialization to reduce alignment requirements while predicting detailed notation.

**Quotes.**

> Framing the task as sequence-tosequence translation rather than note-wise classification reduces alignment requirements and annotation costs, while allowing the prediction of more concise and accurate notation.
>
> — Supports the sequence-to-sequence formulation.

> To serialize symbolic music data, we design a custom tokenization stage based on compound tokens that carefully quantizes continuous values.
>
> — Supports compound-token quantisation.

#### PERFORMANCE MIDI-TO-SCORE CONVERSION BY NEURAL BEAT TRACKING

2022 · Lele Liu, Qiuqiang Kong, Veronica Morfi, Emmanouil Benetos · https://www.zotero.org/users/22906702/items/B4YMS9T3

**TLDR.** Use a CRNN to detect beat placement, quantise all note times, and infer signatures and hand parts.

**Answer to the question.** Use learned beat-aware rhythm quantisation as the timing front end, then predict quantised times and score-level attributes.

**Quotes.**

> In this paper, we propose a MIDI-to-score quantisation method using a convolutional-recurrent neural network (CRNN) trained on MIDI note sequences to predict whether notes are on beats.
>
> — Supports beat-aware CRNN quantisation.

> Furthermore, we enable the model to predict the key signatures, time signatures, and hand parts of all notes.
>
> — Supports joint prediction of notation attributes.

### Causal online conversion with offline refinement

This line supplies the deployment layer: immediate score updates from a causal student, improved through note-aligned distillation and periodic predictions from an offline teacher.

#### Real-Time Hybrid Performance-MIDI-to-Score Transcription with Offline-to-Online Knowledge Distillation

2026 · Lynn Ye, Roger Dannenberg, Chris Donahue · https://arxiv.org/abs/2611.38049

**TLDR.** Distil an offline teacher into a causal per-note model and periodically refine its immediate predictions offline.

**Answer to the question.** Use a strictly causal event-synchronous student for live conversion, trained by note-aligned distillation from an offline teacher and coupled to periodic offline refinement.

**Quotes.**

> We formulate strictly causal, event-synchronous PM2S and introduce an online model that updates the score after every note with zero lookahead and 1.75 ms average latency on consumer hardware.
>
> — Supports live zero-lookahead conversion.

> We further propose note-aligned knowledge distillation from an offline teacher, reducing the online model’s average transcription error from 13.49% to 12.65% under standard PM2S evaluation, approaching the teacher’s 11.39%.
>
> — Supports note-aligned teacher–student training.

> Their shared score representation enables a hybrid system that combines immediate online predictions with periodic offline refinement, achieving the best of both worlds1.
>
> — Supports the hybrid online/offline mechanism.

## Paper assignments

| Paper | Primary cluster | Score | Rationale |
|---|---|---:|---|
| DuET | `offline-structured` | 0.96 | Joint note/frame metric modeling links beat-aware quantisation to structured Transformer decoding. |
| End-to-end Transformer | `offline-structured` | 0.90 | Supplies the sequence-to-sequence and compound-token mechanism. |
| Neural Beat Tracking | `offline-structured` | 0.90 | Supplies explicit beat-aware timing quantisation and notation-attribute prediction. |
| Real-Time Hybrid | `realtime-hybrid` | 0.99 | Supplies causal online inference, distillation, and periodic offline refinement. |

## Related Work

Works [1–3] support a learned offline conversion path that maps expressive MIDI timing to structured notation, but they expose complementary mechanisms: explicit beat-aware quantisation [1, 3], Transformer sequence generation over compact compound tokens [2], and joint note/frame modeling with cross-attention and a shared temporal–pitch reference [1]. In contrast, [4] targets the deployment constraint omitted by the offline approaches: zero-lookahead note-by-note output learned from an offline teacher and periodically replaced or corrected by offline predictions.

Taken together, these articles motivate a hybrid conversion method: use a dual note/frame Transformer as the offline teacher, represent output as quantised compound score tokens, and decode score timing and notation attributes autoregressively; distil this teacher into a causal event-synchronous student that emits an immediate score update after each note, then run periodic offline refinement through the same score representation. This synthesis uses the metric modeling shared by [1, 3], the concise end-to-end representation of [2], and the low-latency teacher–student operating mode of [4]; it is a proposed combination, not a configuration directly evaluated in any one article.

[1] DuET: Note-Frame Dual Encoding for Piano Performance-to-Score Transcription — https://arxiv.org/abs/2610.21467  
[2] End-to-end Piano Performance-MIDI to Score Conversion with Transformers — https://arxiv.org/abs/2410.00210  
[3] PERFORMANCE MIDI-TO-SCORE CONVERSION BY NEURAL BEAT TRACKING — https://www.zotero.org/users/22906702/items/B4YMS9T3  
[4] Real-Time Hybrid Performance-MIDI-to-Score Transcription with Offline-to-Online Knowledge Distillation — https://arxiv.org/abs/2611.38049

## Similarity evidence

- Neural Beat Tracking ↔ DuET: 2 similar votes, mean confidence 0.925. Shared mechanism: explicit learned metric/beat structure drives note timing and notation.
- End-to-end Transformer ↔ DuET: 2 similar votes, mean confidence 0.805. Shared mechanism: Transformer-based structured autoregressive performance-to-score conversion.
- The real-time hybrid paper received no similarity votes against the offline mechanisms; its causal teacher–student deployment design therefore forms a separate primary cluster.

## RW critique

**97/100 — pass.** The independent critic found that the text directly proposes a coherent hybrid conversion method, distinguishes offline modeling from real-time deployment, covers the supported design facets, and clearly labels the synthesis as unevaluated.
