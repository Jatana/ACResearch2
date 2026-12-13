# What datasets were used in the studies?

**Query hash:** `b2d7492c2092d6ad`  
**Date:** 2026-12-12  
**Workers:** 4  
**Papers:** 4  
**RW critic:** 93/100 (`pass=true`, round 2)

## Clusters

### Established classical corpora

These studies center on established classical-piano benchmarks and their metrical or score annotations. Both use ASAP-derived performance–score evidence and control repertoire overlap, but they differ sharply in their use of MAPS and supplementary data.

#### End-to-end Piano Performance-MIDI to Score Conversion with Transformers

2024 · Tim Beyer, Angela Dai · https://arxiv.org/abs/2410.00210

**TLDR.** A sequence-to-sequence Transformer is trained on filtered, beat-aligned ASAP pairs and supplementary unpaired MusicXML scores.

**Ответ на вопрос.** The study used ASAP for training and evaluation: 1,067 expert-performance P-MIDI/MusicXML pairs were available initially, and 967 remained after rejecting 100 poorly aligned or corrupted instances. It also constructed a supplementary unpaired corpus of 58,646 public-domain MusicXML files from Musescore. MAPS was explicitly not used.

**Цитаты.**

> To overcome these limitations, we use the ASAP dataset [41] for training and evaluation. It contains 1067 pieces of P-MIDI recorded from expert piano performances and corresponding high-fidelity MusicXML scores. Performance and scores are aligned with beat-level annotations, which are significantly cheaper to obtain than note-level alignments.
>
> — Identifies ASAP, its role, contents, and alignment.

> To complement this labeled dataset, we also construct an unpaired dataset consisting of 58,646 public domain MusicXML files from Musescore, without corresponding P-MIDI. These scores are filtered for overlap with the labeled dataset to avoid data leakage.
>
> — Identifies the supplementary unpaired corpus, its size, and leakage filtering.

#### PERFORMANCE MIDI-TO-SCORE CONVERSION BY NEURAL BEAT TRACKING

2022 · Lele Liu, Qiuqiang Kong, Veronica Morfi, Emmanouil Benetos · https://www.zotero.org/users/22906702/items/B4YMS9T3

**TLDR.** A CRNN-based PM2S system is trained on a combined classical-piano collection with metrical and score annotations.

**Ответ на вопрос.** The study used MAPS with A-MAPS metrical annotations, the Classical Piano-Midi (CPM) database, and ASAP. ACPAS piece labels were used to create non-overlapping splits, and MAPS EN-STDKcl was the real-recording test subset.

**Цитаты.**

> To better demonstrate the ability of our proposed method on quantifying expressive performance, we use a collection of classical piano music pieces from 1) The MAPS dataset [22] and corresponding metrical annotations from the A-MAPS dataset [27]; 2) The Classical Piano-Midi (CPM) database [28]; and 3) The ASAP dataset [23].
>
> — Identifies the principal performance and annotation datasets.

> In order to avoid piece overlaps between train, validation and test splits, we use the distinct music piece labels for all piano performances given in the ACPAS dataset [29]. We use a real recording subset in MAPS (the EN-STDKcl subset) as the test set as in [5, 20].
>
> — Explains the role of ACPAS metadata and the MAPS test subset.

### Large aligned and curated resources

These studies use large consolidated or newly curated performance–score collections with explicit alignment and leakage controls. They are linked through PianoCoRe-family data, while DuET broadens repertoire coverage with Gangqinpu and (n)ASAP.

#### DuET: Note-Frame Dual Encoding for Piano Performance-to-Score Transcription

2026 · Wei Zeng, Ye Wang · https://arxiv.org/abs/2610.21467

**TLDR.** A dual-encoder Transformer learns from aligned performance–score pairs and joint note/frame supervision across several corpora.

**Ответ на вопрос.** DuET used (n)ASAP and the curated Gangqinpu dataset for training and evaluation, plus PERiScoPe imported through PianoCoRe as additional training data. Gangqinpu contains 18,787 performance–score pairs spanning popular, classical, and other styles; (n)ASAP focuses on Western classical repertoire.

**Цитаты.**

> We use (n)ASAP [Automatic note-level score-to-performance alignments in the ASAP dataset (2023)], the note-aligned extension of ASAP [ASAP: a dataset of aligned scores and performances for piano transcription (2020)], and our curated Gangqinpu dataset for training and evaluation, with additional training data from PERiScoPe [SyMuPe: affective and controllable symbolic music performance (2025)].
>
> — Identifies the datasets and their training or evaluation roles.

> (n)ASAP provides expressive piano performances paired with symbolic scores, note alignments, and beat annotations, focusing on Western classical repertoire. Gangqinpu contains 18,787 performance–score pairs, spanning popular, classical, and other musical styles, with performance MIDI transcribed from audio using Transkun v2.
>
> — Describes the contents, size, and repertoire coverage of the main datasets.

#### Real-Time Hybrid Performance-MIDI-to-Score Transcription with Offline-to-Online Knowledge Distillation

2026 · Lynn Ye, Roger Dannenberg, Chris Donahue · https://arxiv.org/abs/2611.38049

**TLDR.** Online and offline PM2S models are trained on a large note-aligned PianoCoRe collection with score-disjoint splits.

**Ответ на вопрос.** The study used PianoCoRe, which provides note-level score/performance-MIDI alignments. Its train/validation/test splits contain 1,206/77/80 scores and 83,850/8,272/13,064 performances, and no score appears in more than one split.

**Цитаты.**

> We train on PianoCoRe [PianoCoRe: combined and refined piano midi dataset (2026)], which provides note-level alignments between score and performance MIDI.
>
> — Identifies the dataset and its aligned contents.

> The resulting train, validation, and test splits contain 1,206 / 77 / 80 scores and 83,850 / 8,272 / 13,064 performances, respectively.
>
> — Gives the exact split sizes.

## Paper assignments

| Paper | Primary cluster | Additional membership | Score |
|---|---|---|---:|
| End-to-end Piano Performance-MIDI to Score Conversion with Transformers | Established classical corpora | Large aligned and curated resources | 0.95 |
| PERFORMANCE MIDI-TO-SCORE CONVERSION BY NEURAL BEAT TRACKING | Established classical corpora | — | 0.97 |
| DuET: Note-Frame Dual Encoding for Piano Performance-to-Score Transcription | Large aligned and curated resources | Established classical corpora | 0.96 |
| Real-Time Hybrid Performance-MIDI-to-Score Transcription with Offline-to-Online Knowledge Distillation | Large aligned and curated resources | — | 0.98 |

## Related Work

Across the selected studies, dataset design moves from established classical-piano benchmarks toward larger consolidated or newly curated performance–score resources. The earlier studies [1, 2] share an ASAP-centered foundation but use it differently: [2] combines MAPS with A-MAPS metrical annotations, the Classical Piano-Midi database, and ASAP, uses ACPAS piece labels to separate splits, and reserves MAPS EN-STDKcl for testing; [1] instead filters ASAP to 967 paired expert performances for training and evaluation, excludes MAPS, and uses 58,646 public-domain MusicXML scores from Musescore as supplementary unpaired data. In contrast, the newer studies [3, 4] emphasize large aligned collections and leakage-controlled splits. DuET [3] trains and evaluates on (n)ASAP and the 18,787-pair Gangqinpu corpus, with PERiScoPe imported through PianoCoRe as additional training data and piece-level splits organized with cross-dataset work groups; the real-time system [4] trains on PianoCoRe alone, guarantees that no score appears in two splits, and yields 1,206/77/80 scores and 83,850/8,272/13,064 performances in its train/validation/test splits.

References: [1] End-to-end Piano Performance-MIDI to Score Conversion with Transformers — https://arxiv.org/abs/2410.00210; [2] PERFORMANCE MIDI-TO-SCORE CONVERSION BY NEURAL BEAT TRACKING — https://www.zotero.org/users/22906702/items/B4YMS9T3; [3] DuET: Note-Frame Dual Encoding for Piano Performance-to-Score Transcription — https://arxiv.org/abs/2610.21467; [4] Real-Time Hybrid Performance-MIDI-to-Score Transcription with Offline-to-Online Knowledge Distillation — https://arxiv.org/abs/2611.38049

## Similarity evidence

| Papers | Similar votes | Mean confidence | Shared data strategy |
|---|---:|---:|---|
| DuET ↔ Real-Time Hybrid | 2 | 0.930 | Large aligned performance–score data linked to PianoCoRe; leakage-controlled splits |
| End-to-end Transformer ↔ DuET | 2 | 0.895 | ASAP-derived paired data plus supplementary resources |
| End-to-end Transformer ↔ Neural Beat Tracking | 2 | 0.860 | ASAP and score/metrical annotations for classical piano |
| DuET ↔ Neural Beat Tracking | 2 | 0.820 | Multiple annotated datasets, ASAP-derived material, piece-level separation |
| End-to-end Transformer ↔ Real-Time Hybrid | 2 | 0.820 | Filtered aligned performance–score data and split isolation |
| Neural Beat Tracking ↔ Real-Time Hybrid | 2 | 0.795 | Annotated performance/score data with non-overlapping splits |

## RW critique

Final score: **93/100** (`pass=true`). The two minor comments were addressed by explicitly naming the roles of ASAP and the Musescore corpus in [1], then distinguishing DuET's work-grouped piece splits from PianoCoRe's score-disjoint splits.
