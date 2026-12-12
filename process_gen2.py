#!/usr/bin/env python3
# snap2lily.py  –  snapshot.json  →  LilyPond
# usage:  python snap2lily.py snapshot.json > music.ly

import json
import logging
import sys
from fractions import Fraction as F
from pathlib import Path

from branding import TELEGRAM_BOT_HANDLE
from tonality import KEYS, name_pitch_by_context

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

MAX_RANGE = 15        # максимум охват одной руки (полутонов)
EPS       = 15        # допуск принадлежности ноты такту (ticks)
DUR_LIST  = [F(1,2), 1, F(3, 2), 2, 3, 4]   # 1/16, 1/8, 1/4, 1/2, 1
MEASURE_Q = 4                      # 4 четверти

###############################################################################
# helpers
###############################################################################

# ------------------------------------------------------------------
# Duration helpers: grid-ticks  →  Lily-string(s)
# ------------------------------------------------------------------
POW2_TICKS  = [16, 8, 4, 2, 1]                     # whole…sixteenth
DOTTED_TICKS = [3, 6, 12, 24]                      # dotted values

def ticks2lily(ticks: int) -> list[str]:
    """
    Convert an integer number of 1/16-grid ticks into *one or more* Lily
    duration strings so that their sum equals `ticks`.

    Examples:
        5  → ['4', '16']      (quarter + sixteenth rest)
        6  → ['4.']           (dotted quarter)
        3  → ['8.']           (dotted eighth)
        1  → ['16']
    """
    if ticks <= 0:
        logger.warning("ticks2lily called with ticks=%d, using minimum duration", ticks)
        return ["16"]  # minimum 1/16 note
    out: list[str] = []
    rest = ticks
    while rest:
        # ----- choose best single chunk ----------------------------
        pos = [t for t in (POW2_TICKS + DOTTED_TICKS) if t <= rest]
        if not pos:
            logger.warning("ticks2lily: no fitting duration for rest=%d (original ticks=%d)", rest, ticks)
            break
        pos.sort(reverse=True)
        chunk = pos[0]
        out.append(_lily_duration(chunk))
        rest -= chunk
    return out


def _lily_duration(ticks: int) -> str:
    """Map 1,2,3,4,6,8,12,16,24 → '16','8','8.','4',…"""
    if ticks in POW2_TICKS:                # pure power-of-two
        denom = 16 // ticks
        return str(denom)
    if ticks in DOTTED_TICKS:              # dotted
        base = ticks * 2 // 3              # e.g. 3 → 2 (eighth)
        denom = 16 // base
        return f"{denom}."
    raise ValueError(f"Unsupported duration {ticks}")


def pow2_divisor(n: int) -> int:
    """Return the greatest power-of-two (1,2,4,8,16) that divides n."""
    for p in (16, 8, 4, 2, 1):
        if n % p == 0:
            return p
    return 1                     # fallback (should never hit)


def load_snap(path):
    data = json.loads(Path(path).read_text())
    notes = [x for x in data["notes"] if x['enabled']]              # list {p,start,dur,vel}
    bars  = data["barsTicks"]
    breaks= data.get("breaks", [])
    tonic = next(k for k in KEYS if k['name'] == data['tonic']['name'] and k['mode'] == data['tonic']['mode'])
    time_signature = data.get("timeSignature", {"numerator": 4, "denominator": 4})
    return notes, bars, breaks, data["ppq"], tonic, time_signature

def best_one(ppq, notes, bars):
    """ brute-force search 1..4*ppq """
    candidates = range(100, 700)#range(1, 4*ppq+1)
    tick_meas  = [b2-b1 for b1,b2 in zip(bars,bars[1:])]
    best, bestL = None, 1e18
    for ONE in candidates:
        loss=0
        # ноты
        for n in notes:
            bestd=min(DUR_LIST, key=lambda d:abs(ONE*d-n["dur"]))
            loss += abs(ONE*bestd - n["dur"])
        # такты
        for m in tick_meas:
            k=round(m/ONE)
            loss += abs(ONE*k - m)
        if loss<bestL:
            best,bestL=ONE,loss
    return best

def best_oneS(notes, bars, by_bar, new_phrase):
    # ---------------------------------------------------------------
    # 0.  parameters
    # ---------------------------------------------------------------
    ONES            = list(range(50, 700, 1))     # e.g. 280…320 ticks
    CHANGE_PENALTY  = 300                        # tune to taste
    INF             = 10**18

    # new_phrase[] must already be computed, same length as by_bar
    # e.g. new_phrase[0] = True, new_phrase[3] = True, …

    # ---------------------------------------------------------------
    # 1.  loss for every (measure, ONE) pair
    # ---------------------------------------------------------------
    measure_cost = [[0]*len(ONES) for _ in by_bar]       # M × K

    # -------------------------------------------------------------------
    # ❶  PRE-COMPUTE notes-per-bar in a single pass  (linear time)
    # -------------------------------------------------------------------
    bar_notes = [[] for _ in range(len(bars) - 1)]     # one bucket per *full* bar

    notes_sorted = sorted(notes, key=lambda n: n["start"])
    bar_idx      = 0                                   # pointer into bars[]

    for n in notes_sorted:
        # advance bar pointer until n falls into the current span
        while (
            bar_idx + 1 < len(bars) and
            n["start"] >= bars[bar_idx + 1] + EPS
        ):
            bar_idx += 1

        # ignore pick-up after the last bar-line
        if bar_idx >= len(bars) - 1:
            break

        # store (start, pitch, hand, dur) or whatever you need later
        bar_notes[bar_idx].append(n)

    for m, bar_ev in enumerate(by_bar):
        bar_ticks = bars[m+1] - bars[m]                # actual tick-length

        # collect notes *of this bar* with their true durations
        local_notes = bar_notes[m]
        
        if m == 36:
            local_notes.sort(key=lambda x: x['start'])
            logger.debug(
                "local notes: %s",
                [
                    (n['start'] - (42094 - 223), n['dur'], pitch2name(n['p']))
                    for n in local_notes
                ],
            )
        for k, ONE in enumerate(ONES):
            loss = 0
            # ---- 1) note-duration rounding loss  --------------------
            for n in local_notes:
                # def penalty(d):
                #     if d == F(3, 2):
                #         return 30
                #     return 0
                bestd = min(DUR_LIST,
                            key=lambda d: abs(ONE*d - n["dur"]))
                loss += abs(ONE*bestd - n["dur"])

            # ---- 2) bar-length rounding loss  -----------------------
            qb  = round(bar_ticks / ONE)
            loss += abs(ONE*qb - bar_ticks)

            measure_cost[m][k] = loss

    # ---------------------------------------------------------------
    # 2.  dynamic programming over bars
    # ---------------------------------------------------------------
    M, K = len(by_bar), len(ONES)
    dp   = [[INF]*K for _ in range(M)]        # minimal total loss up to bar m
    prev = [[None]*K for _ in range(M)]       # back-pointer

    # initialise first bar
    dp[0] = measure_cost[0][:]                # no penalty yet

    for m in range(1, M):
        for k in range(K):                    # ONE choice for bar m
            base = measure_cost[m][k]
            best, best_prev = INF, None
            for p in range(K):                # ONE choice for bar m-1
                pen = 0
                if k != p:                    # we want to switch
                    if not new_phrase[m]:     # forbidden place
                        continue              # illegal transition
                    pen = CHANGE_PENALTY      # allowed but costly
                v = dp[m-1][p] + pen + base
                if v < best:
                    best, best_prev = v, p
            dp[m][k], prev[m][k] = best, best_prev

    # ---------------------------------------------------------------
    # 3.  retrieve optimal ONE per bar
    # ---------------------------------------------------------------
    last_k = min(range(K), key=lambda k: dp[M-1][k])
    opt_ONE = [None]*M
    for m in range(M-1, -1, -1):
        opt_ONE[m] = ONES[last_k]
        last_k = prev[m][last_k]

    return opt_ONE
    # ---------------------------------------------------------------
    # 4.  use opt_ONE[m] inside the bar loop
    # ---------------------------------------------------------------
    for m, bar_ev in enumerate(by_bar):
        ONE  = opt_ONE[m]
        step = ONE
        ...


###############################################################################
# per-measure DP
###############################################################################
def quantize(val, step):        # step = ONE/2
    return int(round(val/step))

###############################################################################
# per-measure DP   (allows any leap, penalises big ones)
###############################################################################
OUT_OF_RANGE_PENALTY = 100          # «very bad but still legal»

def dp_for_measure(ev, step):
    """
    ev : list [(gridPos, pitch), …] already quantised & sorted
    Returns : list ['L'|'R', …]  - same length as ev
    """
    N   = len(ev)
    INF = 10**18

    # memoisation key = (i, lastL, lastR) with “empty” = None
    from functools import lru_cache

    @lru_cache(None)
    def go(i, lp, rp):
        if i == N:
            return 0, []

        gp, pitch, must, _ = ev[i]
        best = (INF, None)

        # ---- 1. Try LEFT -----------------------------------------------------
        if must in (None, 'L'):                    # allowed on left
            dist  = 0 if lp is None else abs(pitch - lp)
            extra = 0 if dist <= MAX_RANGE else OUT_OF_RANGE_PENALTY
            c, path = go(i + 1, pitch, rp)
            cost = dist + extra + c + max(0, pitch - 63)
            best = (cost, ['L'] + path)

        # ---- 2. Try RIGHT ----------------------------------------------------
        if must in (None, 'R'):                    # allowed on right
            dist  = 0 if rp is None else abs(pitch - rp)
            extra = 0 if dist <= MAX_RANGE else OUT_OF_RANGE_PENALTY
            c, path = go(i + 1, lp, pitch)
            cost = dist + extra + c + max(0, 63 - pitch)
            if cost < best[0]:
                best = (cost, ['R'] + path)

        return best

    # start with “no previous note” in either hand (None)
    return go(0, None, None)[1]


###############################################################################
# lily helpers
###############################################################################
name_table=['c','cis','d','ees','e','f','fis','g','aes','a','bes','b']
def pitch2name(p, context=None):
    pc=p%12; octv=p//12-1
    if context:
        name = name_pitch_by_context(p, context)
        # print(name)
        # exit(0)
        # assert len(name) <= 2
        if len(name) == 1:
            name = name.lower()
        elif name[1] == '#':
            name = name[0].lower() + 'is'
        else:
            name = name[0].lower() + 'es'
    else:
        name=name_table[pc]
    if octv>3: name += "'"*(octv-3)
    if octv<3: name += ","*(3-octv)
    return name

def duration2ly(ticks: int) -> str:
    """Wrapper kept for old name compatibility (if needed)."""
    result = ticks2lily(ticks)
    return result[0] if result else "16"

###############################################################################

def _trim_lyrics_to_voice(lyrics_lily: str, max_notes: int) -> str:
    from lilypond_lyrics import trim_lyrics
    inner = lyrics_lily.strip()
    if inner.startswith("\\addlyrics"):
        inner = inner[inner.index("{") + 1:inner.rindex("}")].strip()
    content = trim_lyrics(inner, max_notes)
    return f"\\addlyrics {{\n    {content}\n}}" if content else ""


def process(js, lyrics_lily=None, title=None, method=None):
    """
    Convert MIDI data to LilyPond format.
    
    Args:
        js: MIDI data dict or path to snapshot file
        lyrics_lily: Optional LilyPond lyrics block
        title: Song title for the header (displayed at the top center)
        method: Conversion method name for the footer (e.g., "PiCoGen", "Piano Cover")
    """
    if isinstance(js, dict):
        notes, bars, breaks, ppq, tonic = js['notes'], js['barsTicks'], js['breaks'], js['ppq'], js['tonic']
        time_signature = js.get("timeSignature", {"numerator": 4, "denominator": 4})
        notes = [x for x in notes if x['enabled']]
    else:
        notes,bars,breaks,ppq,tonic,time_signature = load_snap(js)
    # print(tonic)
    # print(bars)
    # print(breaks)
    # print(notes[:50])
    notes.sort(key=lambda x : x["start"])
    for i in range(len(notes) - 1):
        assert notes[i]["start"] <= notes[i + 1]["start"]

    for i in range(len(notes)):
        context = [n['p'] for n in notes[max(i - 25, 0) : min(i + 25, len(notes) - 1)]]
        notes[i]['rname'] = pitch2name(notes[i]['p'], context=context)

    # группируем по тактам
    bar_idx=[(bars[i]-EPS, bars[i+1]-EPS)           # each span ends at next bar
             for i in range(len(bars)-1)]

    by_bar=[[] for _ in bar_idx]                    # one bucket per *complete* bar
    for n in notes:
        for i,(L,R) in enumerate(bar_idx):
            if L<=n["start"]<R:
                by_bar[i].append((n["start"],n["p"],n.get("hand"),n.get('rname')))
                break

    new_phrase = []
    bit = 0
    for i in range(len(by_bar)):
        br = False
        while bit < len(breaks) and breaks[bit] <= bars[i]:
            bit += 1
            br = True
        new_phrase.append(br)

    numerator = int(time_signature.get("numerator", 4))
    denominator = int(time_signature.get("denominator", 4))
    if numerator <= 0 or denominator not in {1, 2, 4, 8, 16, 32}:
        numerator, denominator = 4, 4
    # The renderer uses one grid unit per sixteenth note.  Quantising against
    # the actual MIDI measure length keeps both voices on exact bar lines and
    # prevents a near-boundary onset from making the whole remainder of the
    # score one unbreakable LilyPond system.
    default_grid = max(1, round(numerator * 16 / denominator))
    default_time = f"\\time {numerator}/{denominator}"

    # how many grid-units equals *one beat* in the default metre

    current_time  = ''        # <-- LilyPond’s active metre

    lily_L=[]; lily_R=[]
    total_rh_note_groups = 0

    for bidx, bar_ev in enumerate(by_bar):
        if bidx == 0 and not bar_ev:           # обычно pickup-такта нет, но оставляем вашу логику
            continue
        
        if new_phrase[bidx]:
            lily_L.append('\\break \\bar "||"')
            lily_R.append('\\break \\bar "||"')

        measure_start = bars[bidx]
        measure_end = bars[bidx + 1]

        ticks_this_bar = measure_end - measure_start
        measure_grid = default_grid
        step = ticks_this_bar / measure_grid

        # --- квантизация относительно начала такта --------------------------
        bar_ev = [
            (
                min(measure_grid - 1, max(0, quantize(t - measure_start, step))),
                p,
                h,
                rn,
            )
            for t, p, h, rn in bar_ev
        ]
        bar_ev.sort()           # обязательно после сдвига!
        # --------------------------------------------------------------------
        if bidx == 36:
            logger.debug("bar_ev: %s", bar_ev)

        assign = dp_for_measure(bar_ev, step)

        GRID_FACTOR = 1             # 2 when grid is “double”

        needed_time = default_time
        
        # ---- emit \time only if it *actually* changes -----------------------------
        if needed_time != current_time:
            lily_L.append(needed_time)
            lily_R.append(needed_time)
            current_time = needed_time      # keep track of the new metre
        
        # восстановление длительностей
        seq_L, seq_R = [], []
        for (gp, p, h, rn), a in zip(bar_ev, assign):
            (seq_L if a == 'L' else seq_R).append((gp, p, rn))

        # Count note groups (chords = 1 group) in R hand for lyrics alignment
        total_rh_note_groups += len(set(gp for gp, _, _ in seq_R))

        # measure_grid = quantize(measure_end - measure_start, step)   # 16 шестнадцатых в 4/4
        # print(measure_grid)
        # ------------------------------------------------------------------
        #  replace the old  make_voice(seq)  with this version
        # ------------------------------------------------------------------
        def make_voice(seq):
            """
            seq  - list of (gridPos, pitch) *already sorted*
            Uses the outer-scope variables:
                • step          - one sixteenth in ticks / 2
                • measure_grid  - grid position of the next bar line
            """
            if not seq:
                # пустой голос  → целый такт паузы
                out = []
                for d in ticks2lily(measure_grid * GRID_FACTOR):
                    out.append(f"r{d}")
                return out

            # ----- 1. сгруппируем ноты, которые атакуют одновременно ----------
            groups = {}                             # gp → [p1, p2, …]
            for gp, p, rn in seq:
                groups.setdefault(gp, []).append((p, rn))

            sorted_groups = sorted(groups.items())  # [(gp, [pitches]), …]
            out, now = [], 0

            for idx, (gp, P) in enumerate(sorted_groups):
                # ----- 2. возможная пауза перед группой ----------------------
                if gp > now:                        # «дыра» до новой атаки
                    rest_ticks = (gp - now)
                    for d in ticks2lily(rest_ticks * GRID_FACTOR):
                        out.append(f"r{d}")
                    # d = min(DUR_LIST,
                    #         key=lambda x: abs(x * step - rest_ticks * step))
                    # out.append(f"r{duration2ly(d)}")
                    now = gp

                # ----- 3. сама нота / аккорд -------------------------------
                pitches = sorted(P)                 # поря́док снизу вверх
                chord   = (pitches[0][1]            # одиночная нота
                        if len(pitches) == 1 else
                        "<" + " ".join(p[1] for p in pitches) + ">")

                next_gp = (sorted_groups[idx + 1][0]
                        if idx + 1 < len(sorted_groups) else measure_grid)
                dur_ticks = max(next_gp - gp, 1)
                # if bidx == 10:
                #     print('!!', now, dur_ticks)
                fst = True
                for d in ticks2lily(dur_ticks * GRID_FACTOR):
                    out.append(f"{chord if fst else 'r'}{d}")
                    fst = False
                now = gp + dur_ticks
            # ----- 4. на случай, если голос закончился раньше такта ----------
            
            if now < measure_grid:
                rest_ticks = measure_grid - now
                for d in ticks2lily(rest_ticks * GRID_FACTOR):
                    out.append(f"r{d}")
            return out


        lily_L += make_voice(seq_L) + ['|']
        lily_R += make_voice(seq_R) + ['|']

    # for i in range(len(opt_ONE)):
    #     if i == 0 or opt_ONE[i] != opt_ONE[i - 1]:
    #         print(opt_ONE[i], i)
    # ======  LilyPond вывод  ====================================
    lily_file = ''
    # with open('file.lily', 'w') as f:
    key_note = name_table[tonic['pc']]           # 'c', 'gis', 'bes' …
    key_mode = 'major' if tonic['mode']=='M' else 'minor'
    key_cmd  = f"\\key {key_note} \\{key_mode}"

    # print("\\version \"2.20.0\"", file=f)
    lily_file += "\\version \"2.20.0\"" + "\n"

    # Generate header with title and footer info
    # Escape special LilyPond characters in title
    def escape_lily_text(text):
        if not text:
            return ""
        # Escape backslashes, quotes, and other special chars
        return text.replace('\\', '\\\\').replace('"', '\\"').replace('#', '\\#')
    
    # Skip generic/meaningless titles
    _skip_titles = {"audio", "voice", "untitled", "file", "document", "audiomessage", ""}
    _clean_title = (title or "").strip()
    if _clean_title.lower().replace("_", "").replace("-", "").replace(" ", "") in _skip_titles:
        _clean_title = ""
    header_title = escape_lily_text(_clean_title) if _clean_title else ""
    # method is already a localized label (e.g. "Фортепиано — ")
    header_method = escape_lily_text(method or "")
    
    # LilyPond header layout:
    # poet = top-left, title = top-center, composer = top-right
    # tagline = bottom of last page
    
    _title_line = f'  title = "{header_title}"' if header_title else ""
    _composer_line = f'  composer = "{header_method}"' if header_method else ""
    _poet_line = f'  poet = "Generated by {TELEGRAM_BOT_HANDLE}"'
    header_block = f'''\\header {{
{_title_line}
{_composer_line}
{_poet_line}
  tagline = ##f
}}

'''
    lily_file += header_block

    # print("upper = { \\clef treble", key_cmd,
        # ' '.join(lily_R), "}", file=f)
    lily_file += "upper = { \\clef treble" + " " + key_cmd + " " + ' '.join(lily_R) + " }\n"

    # print("lower = { \\clef bass",  key_cmd,
        # ' '.join(lily_L), "}", file=f)
    lily_file += "lower = { \\clef bass " + key_cmd + " " + ' '.join(lily_L) + " }\n"

    # print("\\score { << \\new Staff = RH \\upper"
        # " \\new Staff = LH \\lower >> \\layout{} }", file=f)
    if lyrics_lily:
        lyrics_lily = _trim_lyrics_to_voice(lyrics_lily, total_rh_note_groups)
    lyrics_section = f"\n{lyrics_lily}" if lyrics_lily else ""
    lily_file += "\\score { << \\new Staff = RH \\upper" + lyrics_section + " \n \\new Staff = LH \\lower >> \\layout{} }" + "\n"

    # print("saved to file.lily")
    return lily_file

if __name__ == "__main__":
    if len(sys.argv) < 2:
        logger.error("usage: python snap2lily.py snapshot.json")
        sys.exit(1)
    process(sys.argv[1])