"""
Builds src/dictation/latin_data, which src/dictation/latin.py uses to write Indian
languages in Latin letters. Only needed to change that data.

    pip install pyarrow numpy
    python tools/build_latin_data.py FOLDER [LANGUAGE ...]

Name languages, such as "bn", to rebuild only theirs and leave the English data as it is.

FOLDER holds these downloads. Their licences are in src/dictation/latin_data/README.md.

    dakshina_dataset_v1.0/  https://github.com/google-research-datasets/dakshina, unpacked
    soda.parquet            https://huggingface.co/datasets/allenai/soda, train.parquet
    fineweb.parquet         https://huggingface.co/datasets/HuggingFaceFW/fineweb, the first
                            60 row groups of sample/10BT/000_00000.parquet, "text" column
    cmudict.dict            https://github.com/cmusphinx/cmudict
    aksharantar/ori.zip     https://huggingface.co/datasets/ai4bharat/Aksharantar, also asm,
                            kok, nep, mai and san
    wikipedia/or.parquet    https://huggingface.co/datasets/wikimedia/wikipedia, 20231101.or,
                            also as, ne, mai, sa, and gom as kok
"""

from __future__ import annotations

import collections
import difflib
import gzip
import json
import math
import multiprocessing
import re
import sys
import unicodedata
import zipfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.dictation.latin import DATA, encode, skeleton, spell  # noqa: E402

VOCABULARY = 40_000
MIN_PAIR = 6  # times two words must follow each other to be kept
TOKEN = re.compile(r"[A-Za-z]+(?:'[A-Za-z]+)?|[.!?;:,\n]")
WORDS = {  # what a word is written with
    "hi": re.compile("[\u0900-\u0963\u0970-\u097f\u200d]+"),
    "mr": re.compile("[\u0900-\u0963\u0970-\u097f\u200d]+"),
    "gu": re.compile("[\u0a81-\u0ae3]+"),
    "kn": re.compile("[\u0c81-\u0ce3]+"),
    "ta": re.compile("[\u0b82-\u0bd7]+"),
    "bn": re.compile("[\u0981-\u09e3\u200d]+"),
    "te": re.compile("[\u0c01-\u0c63]+"),
    "ml": re.compile("[\u0d02-\u0d63\u0d7a-\u0d7f\u200d]+"),
    "pa": re.compile("[\u0a01-\u0a5e\u0a70-\u0a75]+"),
    "or": re.compile("[\u0b01-\u0b63\u0b71]+"),
    "as": re.compile("[\u0981-\u09e3\u09f0\u09f1]+"),
    **dict.fromkeys(("kok", "ne", "mai", "sa"), re.compile("[\u0900-\u0963\u0970-\u097f]+")),
}

# Dakshina does not cover these. Aksharantar's name for each.
AKSHARANTAR = {"or": "ori", "as": "asm", "kok": "kok", "ne": "nep", "mai": "mai", "sa": "san"}

# English sounds as Indian speakers usually say them, in the letters of latin.SOUNDS.
ARPABET = {
    "AA": "O", "AE": "E", "AH": "a", "AO": "O", "AW": "Au", "AY": "Ai", "EH": "e", "ER": "ar",
    "EY": "e", "IH": "i", "IY": "i", "OW": "o", "OY": "Oi", "UH": "u", "UW": "u", "B": "b",
    "CH": "c", "D": "D", "DH": "d", "F": "f", "G": "g", "HH": "h", "JH": "j", "K": "k",
    "L": "l", "M": "m", "N": "n", "NG": "ng", "P": "p", "R": "r", "S": "s", "SH": "S",
    "T": "T", "TH": "H", "V": "v", "W": "v", "Y": "y", "Z": "z", "ZH": "S",
}  # fmt: skip
ALSO_HEARD = {"what": "veT", "of": "Of"}  # often written "व्हेट" and "ऑफ"


def as_spelled(word: str) -> str:
    """
    A word read letter by letter. The speech models often write English this way:
    "have always been" comes out as "हवे अल्वएसे बेन".
    """
    word = re.sub("^([^aeiouy]+)y$", r"\1Ai", word)  # "my", "try"
    for pattern, sounds in (
        ("'", ""), ("tch", "c"), ("ch", "c"), ("ck", "k"), ("sh", "S"), ("ph", "f"), ("th", "H"),
        ("wh", "v"), ("ee", "i"), ("oo", "u"), ("c(?=[eiy])", "s"), ("[cq]", "k"), ("x", "ks"),
        ("w", "v"), ("y(?=[aeiou])", "y"), ("(?<=.)y", "i"), (r"([bdfgklmnprstz])\1", r"\1"),
        ("t", "T"), ("d", "D"), ("(?<=[^aeiouAiu])e$", "e"),
    ):  # fmt: skip
        word = re.sub(pattern, sounds, word)
    return word


def count(job):
    import pyarrow.parquet as pq

    file, column, start, rows = job
    texts = pq.ParquetFile(file).read(columns=[column]).column(0).slice(start, rows).to_pylist()
    words, pairs, forms = (collections.Counter() for _ in range(3))
    for text in texts:
        previous = ""
        text = text if isinstance(text, str) else "\n".join(text)
        for token in TOKEN.findall(text.replace("’", "'")):
            if not token[0].isalpha():
                previous = previous if token == "," else ""
                continue
            word = token.lower()
            words[word] += 1
            if previous:  # the first word of a sentence is always capitalised
                pairs[previous, word] += 1
                forms[token] += 1
            previous = word
    return file, words, pairs, forms


def english(folder: Path) -> None:
    soda, web = str(folder / "soda.parquet"), str(folder / "fineweb.parquet")
    jobs = [(soda, "dialogue", i * 70_000, 70_000) for i in range(6)]
    jobs += [(web, "text", i * 7_500, 7_500) for i in range(8)]
    words = {soda: collections.Counter(), web: collections.Counter()}
    pairs, forms = collections.Counter(), collections.Counter()
    with multiprocessing.Pool(4) as pool:
        for file, some_words, some_pairs, some_forms in pool.imap_unordered(count, jobs):
            words[file].update(some_words)
            pairs.update({k: v for k, v in some_pairs.items() if v > 1})
            if file == web:
                forms.update(some_forms)

    says = collections.defaultdict(set)
    for line in (folder / "cmudict.dict").read_text(encoding="utf-8").splitlines():
        word, *sounds = line.split("#")[0].split()
        says[word.split("(")[0]].add("".join(ARPABET[s.rstrip("012")] for s in sounds))
    for word, sounds in ALSO_HEARD.items():
        says[word].add(sounds)

    totals = {file: sum(c.values()) for file, c in words.items()}
    # Dictation is closer to conversation than to web pages, which add the rarer words.
    share = {
        w: 0.6 * words[soda][w] / totals[soda] + 0.4 * words[web][w] / totals[web]
        for w in {*words[soda], *words[web]}
        if (len(w) > 1 or w in "ai")
        and (words[soda][w] + words[web][w] >= (5 if w in says else 40))
        and (w in says or re.search("[aeiouy]", w))
    }
    vocabulary = sorted(share, key=lambda w: (-share[w], w))[:VOCABULARY]
    number = {w: i for i, w in enumerate(vocabulary)}

    def usual_form(word: str) -> str:
        options = {word, word.capitalize(), word.upper()}
        best = max(sorted(options), key=lambda form: forms[form])
        return best if forms[best] > 0.75 * sum(forms[o] for o in options) else word

    entries = sorted(
        (skeleton(sounds), number[w], sounds)
        for w in vocabulary
        for sounds in {*says[w], as_spelled(w)}
        if sounds
    )
    codes, lengths = encode([sounds for _, _, sounds in entries])
    skeletons = [s for s, _, _ in entries]
    starts = [i for i, s in enumerate(skeletons) if i == 0 or s != skeletons[i - 1]]

    kept = sorted(
        (number[a] * len(vocabulary) + number[b], a, n)
        for (a, b), n in pairs.items()
        if n >= MIN_PAIR and a in number and b in number
    )
    seen = {w: words[soda][w] + words[web][w] for w in vocabulary}
    np.savez_compressed(
        DATA / "english.npz",
        words=np.frombuffer("\n".join(map(usual_form, vocabulary)).encode(), np.uint8),
        share=np.array([math.log(share[w]) for w in vocabulary], np.float32),
        codes=codes,
        lengths=lengths.astype(np.int8),
        word_of=np.array([n for _, n, _ in entries], np.uint16),
        skeletons=np.frombuffer("\n".join(skeletons[i] for i in starts).encode(), np.uint8),
        starts=np.array([*starts, len(entries)], np.int32),
        pairs=np.array([k for k, _, _ in kept], np.uint32),
        follows=np.array([n / seen[a] for _, a, n in kept], np.float16),
    )
    print(len(vocabulary), "English words,", len(kept), "pairs")


def plain(latin: str, language: str) -> str:
    """Without the choices that differ from person to person: "aapanaa" is "apana"."""
    latin = re.sub("aa+|ee+|oo+", lambda m: {"a": "a", "e": "i", "o": "u"}[m[0][0]], latin)
    if language == "bn":
        return re.sub("ey$", "e", latin.replace("chh", "ch"))
    if language == "ne":  # "chha" is typed "cha"
        latin = latin.replace("chh", "ch")
    if language in ("pa", "ne", "mai", "kok"):
        return re.sub("w", "v", re.sub("(?<=.)a$", "", latin)) or latin
    if language == "gu":
        return re.sub("a$", "", latin.replace("oae", "oe")) or latin
    if language == "ta":
        latin = latin.replace("ae", "e").replace("oa", "o")
    return latin.replace("thth", "th").replace("chch", "cch")


def alike(latin: str, guess: str) -> bool:
    """False for the few spellings that belong to another word of the sentence."""
    forms = []
    for word in (latin, guess):
        for pattern, sound in (("ph", "f"), ("x", "ks"), ("[cq]", "k"), ("w", "v"), ("ee|y", "i")):
            word = re.sub(pattern, sound, word)
        forms.append(re.sub(r"(.)\1+", r"\1", word))
    return difflib.SequenceMatcher(None, *forms).ratio() >= 0.5


def usual(options: collections.Counter, guess: str, language: str) -> str:
    """
    What most people type, in the style that `spell` uses. A few formal typists wrote much of
    this data and doubled every long vowel, so spellings are compared without that.
    """
    options = {o: n for o, n in options.items() if alike(o, guess)}
    if not options:
        return guess
    # A borrowed word keeps its own spelling: "કોફી" is "coffee", not "kofi".
    borrowed = max(sorted(options), key=lambda o: (o in ENGLISH, options[o]))
    common = options[borrowed] >= 0.3 * sum(options.values())
    if borrowed in ENGLISH and len(borrowed) > 3 and common:
        return borrowed
    groups = collections.Counter()
    for latin, times in options.items():
        groups[plain(latin, language)] += times
    if groups[plain(guess, language)] >= 0.4 * max(groups.values()):
        return guess
    group = max(sorted(groups), key=groups.get)
    if groups[group] < 2:
        return guess
    if language in AKSHARANTAR and group.replace("a", "") == plain(guess, language).replace(
        "a", ""
    ):
        return guess  # it writes many an "a" that nobody says: "asata" for "asta"
    best = max(sorted(o for o in options if plain(o, language) == group), key=options.get)
    ending = "a" if best.endswith("a") and guess.endswith("a") else ""
    best = best if best in ("ee", "oo") else plain(best, language) or best
    best += ending if not best.endswith("a") else ""
    best = best.replace("chchh", "chh")
    return "a" + best if guess.startswith("aa") and re.match("a(?!a)", best) else best


def composed(text: str) -> str:
    """Bengali can write "য়" as one character or as two."""
    return unicodedata.normalize("NFC", text)


def english_words() -> frozenset:
    with np.load(DATA / "english.npz") as data:
        return frozenset(data["words"].tobytes().decode().lower().split("\n"))


ENGLISH: frozenset = frozenset()


def from_dakshina(folder: Path, language: str):
    dakshina = folder / "dakshina_dataset_v1.0" / language
    spellings = collections.defaultdict(collections.Counter)
    for part in ("train", "dev", "test"):
        file = dakshina / "lexicons" / f"{language}.translit.sampled.{part}.tsv"
        for line in file.read_text(encoding="utf-8").splitlines():
            word, latin, times = composed(line).split("\t")
            spellings[word][latin] += int(times)
    # People also spelled whole sentences, which shows how they write common words.
    file = dakshina / "romanized" / f"{language}.romanized.rejoined.aligned.cased_nopunct.tsv"
    for line in file.read_text(encoding="utf-8").splitlines():
        word, _, latin = composed(line).partition("\t")
        if WORDS[language].fullmatch(word) and re.fullmatch("[A-Za-z]+", latin):
            spellings[word][latin.lower()] += 1

    seen = collections.Counter()
    file = f"{language}.wiki-filt.train.text.shuf.txt.gz"
    with gzip.open(dakshina / "native_script_wikipedia" / file, "rt", encoding="utf-8") as lines:
        for line in lines:
            seen.update(WORDS[language].findall(composed(line)))
    return spellings, seen


def from_aksharantar(folder: Path, language: str):
    """Fewer people wrote these by hand. The rest was matched up by a program."""
    import pyarrow.parquet as pq

    spellings = collections.defaultdict(collections.Counter)
    name = AKSHARANTAR[language]
    with zipfile.ZipFile(folder / "aksharantar" / f"{name}.zip") as files:
        for file in files.namelist():
            for line in files.open(file) if file.endswith(".json") else ():
                row = json.loads(line)
                word, latin = composed(row["native word"]), row["english word"].lower()
                if WORDS[language].fullmatch(word) and re.fullmatch("[a-z]+", latin):
                    by_hand = row["source"] in ("AK-Freq", "AK-Uni", "Existing")
                    spellings[word][latin] += 2 if by_hand else 1
    seen = collections.Counter()
    for batch in pq.ParquetFile(folder / "wikipedia" / f"{language}.parquet").iter_batches(
        1000, columns=["text"]
    ):
        for text in batch.column(0).to_pylist():
            seen.update(WORDS[language].findall(composed(text)))
    # Most of its words are never said. Those are spelled by rule.
    return {w: o for w, o in spellings.items() if seen[w] > 1}, seen


def native(folder: Path, language: str) -> None:
    source = from_aksharantar if language in AKSHARANTAR else from_dakshina
    spellings, seen = source(folder, language)
    total = sum(seen.values())

    rows = []
    for word in sorted({*spellings, *(w for w, n in seen.items() if n >= 5)}):
        guess = spell(word, language)
        options = spellings.get(word)
        if options and language not in ("hi", "mr"):
            best = usual(options, guess, language)
            rows.append(f"{word}\t{'' if best == guess else best}\t{seen[word]}")
            continue
        # Among equally common spellings, prefer the plainest.
        best = max(options, key=lambda o: (options[o], o == guess, -len(o), o)) if options else ""
        if language == "mr" and word.endswith("ं"):
            best = re.sub("[nm]$", "", best)  # "असं" is "asa": the dot only marks a vowel
        best = re.sub("aa$", "a", best)
        rows.append(f"{word}\t{'' if best == guess else best}\t{seen[word]}")
    data = "\n".join([str(total), *rows]).encode()
    (DATA / f"{language}.tsv.gz").write_bytes(gzip.compress(data, 9, mtime=0))
    print(len(rows), language, "words,", len(spellings), "with known spellings")


if __name__ == "__main__":
    DATA.mkdir(exist_ok=True)
    source = Path(sys.argv[1])
    if not sys.argv[2:]:
        english(source)
    ENGLISH = english_words()
    for code in sys.argv[2:] or WORDS:
        native(source, code)
