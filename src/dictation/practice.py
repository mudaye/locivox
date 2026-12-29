"""
"Listen, repeat, compare": phrases to say, and which of their words a speech model recognised.

This is not a judge of pronunciation. The model was made to write down what people mean, so it
forgives slips, and now and then it mishears someone who spoke perfectly. The texts shown to the
person therefore say what was heard, never that something was said wrongly.
"""

from __future__ import annotations

import csv
import json
import math
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, Dict, List, Sequence, Set, Tuple

import numpy as np

from src.dictation.audio import RATE, has_speech, level_out
from src.dictation.catalog import LANGUAGES, SPEAKERS
from src.dictation.latin import in_latin, mend
from src.dictation.voice import SLOWLY

DATA = Path(__file__).with_name("practice_data")
PUZZLING = 3  # tries of one phrase that miss the same word, before the model is doubted

HEARD, CLOSE, MISSED = "heard", "close", "missed"


@dataclass(frozen=True)
class Phrase:
    topic: str
    text: str
    latin: str  # as it is said, so "sh" where Bengali writes "s", and "dh" where Tamil writes "t"
    english: str
    sounds: str  # for the voice, in the phonetic alphabet
    note: str = ""


def phrases(language: str) -> List[Phrase]:
    with open(DATA / f"{language}.tsv", encoding="utf-8", newline="") as lines:
        return [Phrase(**row) for row in csv.DictReader(lines, delimiter="\t", quoting=csv.QUOTE_NONE)]


# For each language: its letters, and those that are told apart in writing but not in speech.
_LETTERS = {"bn": "\u0980-\u09ff", "mr": "\u0900-\u097f", "ta": "\u0b80-\u0bff"}
_SAME = {
    "bn": str.maketrans(
        {"ী": "ি", "ূ": "ু", "ঈ": "ই", "ঊ": "উ", "ণ": "ন", "ষ": "শ", "স": "শ", "ঙ": "ং",
         "য": "জ", "ঁ": None, "\u200c": None, "\u200d": None}
    ),
    "mr": str.maketrans(
        {"ी": "ि", "ू": "ु", "ई": "इ", "ऊ": "उ", "ष": "श", "ॲ": "ऍ", "ँ": "ं"}
    ),
    "ta": str.maketrans({"ந": "ன", "ற": "ர"}),
}  # fmt: skip
# Marathi writes the "n" of "रंग" as a dot, or as the letter that belongs to the next one.
_NASALS = re.compile("ङ्(?=[क-घ])|ञ्(?=[च-झ])|ण्(?=[ट-ढ])|न्(?=[त-ध])|म्(?=[प-भ])")


def spoken(word: str, code: str) -> str:
    """A word with letters that sound the same written the same."""
    word = unicodedata.normalize("NFC", mend(unicodedata.normalize("NFC", word)))
    if code == "bn":
        word = word.replace("ৎ", "ত").replace("য\u09bc", "\u09df")  # keeps "y" apart from "j"
    word = re.sub(f"[^{_LETTERS[code]}]", "", word)
    if code == "mr":
        word = _NASALS.sub("ं", word)
    word = word.translate(_SAME[code])
    if code == "bn":
        return re.sub("(?<=.)ো$", "", word)  # "ভালো" is also written "ভাল"
    if code == "ta":
        return re.sub("(?<=.)[கசதப]்$", "", word)  # "எனக்குத் தெரியும்": only a link to what follows
    return word


def compare(phrase: str, heard: str, code: str) -> List[str]:
    """
    For each word of the phrase, whether it was in what the model heard. What was heard is cut
    into one piece for each word without regard to its spaces, because the model joins and
    splits words as it likes. The best cut leaves the fewest words and letters wrong.
    """
    words = [spoken(w, code) for w in phrase.split()]
    pieces = [spoken(w, code) for w in heard.split()]
    said = "".join(pieces)
    skips = {}  # where each word that was heard begins, and where it ends
    for piece in filter(None, pieces):
        begins = max(skips.values(), default=0)
        skips[begins] = begins + len(piece)

    # best[j]: the least cost of reaching letter j of what was heard, and the errors in each word
    best: Dict[int, Tuple[float, Tuple[int, ...]]] = {0: (0, ())}
    for word in [*words, None]:
        for begins, ends in skips.items():  # an extra word is no mistake in the others
            if begins in best:
                cost, errors = best[begins]
                best[ends] = min(best.get(ends, (math.inf, ())), (cost + 1, errors))
        if word is None:
            break
        after: Dict[int, Tuple[float, Tuple[int, ...]]] = {}
        for begins, (cost, errors) in best.items():
            for length, wrong in enumerate(_distances(word, said[begins:])):
                option = (cost + wrong + (wrong > 0), (*errors, wrong))
                ends = begins + length
                after[ends] = min(after.get(ends, (math.inf, ())), option)
        best = after
    return [
        HEARD if not wrong else CLOSE if wrong <= max(1, len(word) // 3) else MISSED
        for word, wrong in zip(words, best[len(said)][1])
    ]


def _distances(word: str, text: str) -> List[int]:
    """Changes needed to turn `word` into each beginning of `text`, from none of it to all."""
    row = list(range(len(text) + 1))
    for i, letter in enumerate(word, 1):
        above, row = row, [i]
        for j, other in enumerate(text, 1):
            row.append(min(above[j - 1] + (letter != other), above[j] + 1, row[-1] + 1))
    return row


def verdict(phrase: Phrase, results: Sequence[str], misses: Sequence[int]) -> str:
    """What to tell the person. `misses` counts how often each word went unheard so far."""
    names = [w.strip(".,?!") for w in phrase.latin.split()]
    unheard = [name for name, result in zip(names, results) if result != HEARD]
    if not unheard:
        return "Every word was recognised. Now play both, and compare the sounds yourself."
    if len(unheard) == len(names) and MISSED in results:
        return "Locivox could not make this out. Listen once more, then try again."
    listed = " and ".join([", ".join(unheard[:-1]), unheard[-1]] if unheard[1:] else unheard)
    stuck = [n for n, m, r in zip(names, misses, results) if r != HEARD and m >= PUZZLING]
    if stuck:
        return (
            f"Still not recognised: {listed}. If it sounds the same to you when you play both, "
            "go on: the mistake may be Locivox's."
        )
    return f"Not recognised for certain: {listed}. Play both to compare, then try again."


@dataclass(frozen=True)
class Attempt:
    results: List[str]  # for each word of the phrase
    heard: str  # in Latin letters
    message: str


class Marks:
    """
    What was recognised in each attempt, and which of those marks the person says are wrong.
    Only text is kept, one line of JSON for each attempt, in `file`.
    """

    def __init__(self, file: Path, language: str):
        self._file, self._name = file, LANGUAGES[language].name
        self._saved: List[dict] = []
        if file.exists():
            for line in file.read_text(encoding="utf-8").splitlines():
                try:
                    self._saved.append(json.loads(line))
                except ValueError:  # half a line, from a computer that was switched off
                    continue

    def add(self, phrase: Phrase, attempt: Attempt) -> None:
        self._saved.append(
            {
                "when": datetime.now().isoformat(" ", "minutes"),
                "phrase": phrase.latin,
                "heard": attempt.heard,
                "results": attempt.results,
                "wrong": [],
            }
        )
        self._save()

    def dispute(self, words: Set[int]) -> None:
        """Set which marks of the last attempt are wrong."""
        self._saved[-1]["wrong"] = sorted(words)
        self._save()

    def _save(self) -> None:
        self._file.parent.mkdir(parents=True, exist_ok=True)
        lines = (json.dumps(entry, ensure_ascii=False) + "\n" for entry in self._saved)
        part = self._file.with_suffix(".part")
        part.write_text("".join(lines), encoding="utf-8")
        part.replace(self._file)

    def report(self) -> str:
        """For pasting into a message: how often the marks were wrong, and where."""
        tries = self._saved
        lines = [f"{self._name}: {len(tries)} tries"]
        for result, label in ((HEARD, "recognised"), (CLOSE, "nearly"), (MISSED, "not recognised")):
            marks = sum(e["results"].count(result) for e in tries)
            wrong = sum(e["results"][i] == result for e in tries for i in e["wrong"])
            lines.append(f"{label}: {marks} marks, {wrong} of them wrong")
        for entry in tries:
            if entry["wrong"]:
                words = entry["phrase"].split()
                listed = ", ".join(f"{words[i]} ({entry['results'][i]})" for i in entry["wrong"])
                heard = entry["heard"] or "nothing"
                lines.append(f"{entry['when']}  {entry['phrase']}  wrong: {listed}; heard: {heard}")
        return "\n".join(lines)


class Coach:
    """Everything the practice window does that is not drawing."""

    def __init__(
        self,
        language: str,
        engine,
        voice,
        microphone,
        play: Callable[[np.ndarray, int], None],
        marks: Marks,
    ):
        """`play` stops what is playing, then plays the audio without waiting for its end."""
        self._language = LANGUAGES[language]
        self.phrases = phrases(language)
        self.marks = marks
        self._engine, self._voice, self._microphone, self._play = engine, voice, microphone, play
        self._misses: Dict[str, List[int]] = {}
        self._blocks: List[np.ndarray] = []
        self._mine: Dict[str, np.ndarray] = {}

    def listen(self, phrase: Phrase, speaker: int = 0, slowly: bool = False) -> None:
        self._play(*self._say(phrase, speaker, SLOWLY if slowly else 1.0))

    def _say(self, phrase: Phrase, speaker: int, speed: float = 1.0):
        return self._voice.say(phrase.sounds, SPEAKERS[self._language.code][speaker], speed)

    def recorded(self, phrase: Phrase) -> bool:
        return phrase.text in self._mine

    def play_both(self, phrase: Phrase, speaker: int = 0) -> None:
        """The voice, a short pause, then the person, about equally loud."""
        voice, rate = self._say(phrase, speaker)
        mine = self._mine[phrase.text]
        at = np.arange(0, len(mine) - 1, RATE / rate)
        mine = np.interp(at, np.arange(len(mine)), mine).astype(np.float32)
        self._play(np.concatenate([voice, np.zeros(rate // 2, np.float32), mine]), rate)

    def start(self) -> None:
        self._play(np.zeros(0, np.float32), RATE)  # or it would be recorded too
        self._blocks = []
        self._microphone.start(self._blocks.append)

    def finish(self, phrase: Phrase) -> Attempt:
        self._microphone.finish()
        audio = np.concatenate(self._blocks) if self._blocks else np.zeros(0, np.float32)
        if not has_speech(audio):
            return Attempt([], "", "Nothing was heard. Speak a little louder or closer.")
        audio = self._mine[phrase.text] = level_out(audio)
        text = mend(self._engine.transcribe(audio, self._language))
        results = compare(phrase.text, text, self._language.code)
        misses = self._misses.setdefault(phrase.text, [0] * len(results))
        for i, result in enumerate(results):
            misses[i] += result != HEARD
        heard = in_latin(text, self._language.code)
        attempt = Attempt(results, heard, verdict(phrase, results, misses))
        self.marks.add(phrase, attempt)
        return attempt
