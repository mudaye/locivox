"""
From key press to pasted text. Nothing here knows about trays or hotkeys, so it
can be tested without a screen, keyboard or microphone.
"""

from __future__ import annotations

import logging
import queue
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Callable, Deque, Dict, List, Optional, Tuple

import numpy as np

from src.dictation import ahead, engines
from src.dictation.audio import CONNECTING, RATE, Segmenter, has_speech, level_out, loudness
from src.dictation.catalog import LANGUAGES, MODELS, ModelSpec
from src.dictation.commands import HINTS, LONGEST, may_become_one, switch_starts
from src.dictation.ladder import Ladder
from src.dictation.latin import go_on, in_latin, tidy
from src.dictation.recordings import Recording, Recordings
from src.dictation.store import ModelStore
from src.dictation.text import Vocabulary, clean

logger = logging.getLogger("locivox.dictation")

LONGEST_SWITCH = 4.0  # seconds for an instruction at the end of a phrase
MOST_GAPS = 3  # places to look for it
SHORTEST = 0.3  # seconds; anything less is an accidental tap
MUTED = 0.0005  # a working microphone always picks up more than this


@dataclass
class Result:
    language: str
    text: str
    audio: np.ndarray
    took: float  # seconds from the key release to the text being pasted
    pasted: bool = True


def opening_volume(audio: List[np.ndarray]) -> str:
    """Shows whether a microphone fades in, which swallows the first word."""
    start = np.concatenate(audio)[: 3 * RATE // 2] if audio else np.zeros(0)
    pieces = [start[i : i + RATE // 10] for i in range(0, len(start), RATE // 10)]
    return " ".join(f"{20 * np.log10(max(1e-5, np.sqrt(np.mean(p * p)))):.0f}" for p in pieces)


def already_speaking(audio: np.ndarray) -> bool:
    """Whether speech fills most of the first 0.3 s, so that a word was probably cut."""
    levels = loudness(audio)
    # Several frames, because a key that is pressed clicks.
    loud = levels[:10] > 0.25 * np.percentile(levels, 80) if len(levels) > 20 else []
    return int(np.sum(loud)) >= 5


class _Take:
    """One recording, from key press to release."""

    def __init__(self, language: str):
        self.language = language
        self.segmenter = Segmenter()
        self.audio: List[np.ndarray] = []
        self.unread: List[np.ndarray] = []  # quiet parts, before any speech was found
        self.heard = False
        self.texts: List[str] = []
        self.released_at = 0.0
        self.sound_at: Optional[float] = None  # when sound started to arrive
        self.live = False  # the person has been told to speak
        self.cancelled = False
        self.closed_at = 0.0  # when the microphone stopped listening
        self.typed: List[str] = []  # phrases already pasted
        self.out: List[str] = []  # words already pasted of the phrase being spoken
        self.obeyed = False  # an instruction was given in the middle of the recording
        self.typed_from = 0  # how many of `texts` those were
        # A full stop that waits for the next words, as the sound and language before it, and
        # then what to paste in front of those words.
        self.held: Optional[Tuple[np.ndarray, str]] = None
        self.lead = ""
        # For pressing Enter after a silence.
        self.unsent = False  # something was pasted since the last Enter
        self.sent = 0  # how many of `typed` were in earlier messages
        self.read_at = self.changed_at = 0.0  # the last reading, and the last with new words
        # For the experiments, which read speech before it is finished.
        self.segments = 0  # already handed over
        self.reading: Optional[ahead.Reading] = None
        self.words: List[str] = []  # as last shown
        self.unlooked = 0  # samples since the last look for something to read
        self.asked = threading.Event()  # a reading is on its way
        self.next_words = 0.0  # when to update them


class Dictation:
    """
    Speech is transcribed on one worker thread. Long dictations are transcribed
    at each pause while the person is still talking, so that only the last few
    seconds remain to be done when they let go of the key.
    """

    def __init__(
        self,
        ladder: Ladder,
        store: ModelStore,
        vocabulary: Vocabulary,
        microphone,
        deliver: Callable[[str], bool],
        notify: Callable[[str], None] = lambda message: None,
        on_state: Callable[[str], None] = lambda state: None,
        create: Callable = engines.create,
        clock: Callable[[], float] = time.monotonic,
        on_level: Callable[[float], None] = lambda loudness: None,
        on_download: Callable[[ModelSpec, int, int], None] = lambda spec, done, total: None,
    ):
        self.ladder = ladder
        self.store = store
        self.vocabulary = vocabulary
        self.microphone = microphone
        self.deliver = deliver
        self.notify = notify
        self.on_state = on_state
        self.create = create
        self.clock = clock
        self.on_level = on_level
        self.on_download = on_download
        self.last: Optional[Result] = None
        self.last_audio: Optional[np.ndarray] = None  # also when nothing was understood
        self.recordings = Recordings()
        # Recent speech for timing new models. Only ever held in memory.
        self.recent: Dict[str, Deque[np.ndarray]] = {}
        self.last_used = clock()
        self.early_starts = 0  # recordings that began in the middle of speech
        self.fade = 0.0  # seconds after the key press before this microphone can be heard
        # Given what a model heard, in Latin letters. Returns True if it was an instruction to
        # Locivox, which is then not typed. None while spoken instructions are off.
        self.on_command: Optional[Callable[[str], bool]] = None
        self._command_engine: Optional[engines.Engine] = None
        # Three experiments. While they are off, speech is read only at long pauses and the end.
        self.paste_sooner = False
        self.on_words: Optional[Callable[[str, str], None]] = None  # settled, and may change
        self.only_new_words = False  # give `on_words` just those that were not pasted yet
        # Pastes words while the recording goes on. Returns False if that is not possible now.
        # None, unless the person has done something since the last phrase was pasted, such as
        # send the message it was in. A full stop that was still waiting is then too late, and
        # this is what goes between the two phrases instead.
        self.moved_on: Callable[[], Optional[str]] = lambda: None
        self.press_enter: Callable[[], bool] = lambda: False
        self.send_after = 0.0  # seconds of silence, or 0 to leave Enter to the person
        self.paste_phrase: Optional[Callable[[str, bool], bool]] = None
        # Where the time went in recent dictations. Holds no text.
        self.timings: Deque[str] = deque(maxlen=20)
        self._take: Optional[_Take] = None
        self._working = threading.Event()
        self._jobs: "queue.Queue[Optional[Callable[[], None]]]" = queue.Queue()
        self._engine: Optional[engines.Engine] = None
        self._engine_id = ""
        self._thread = threading.Thread(target=self._work, name="dictation", daemon=True)
        self._thread.start()

    # -- called from the hotkey ------------------------------------------------

    @property
    def busy(self) -> bool:
        return self._take is not None or self._working.is_set() or not self._jobs.empty()

    def start(self, language: str) -> None:
        if self._take is not None:
            return
        take = _Take(language)
        self._take = take

        pressed_at = self.clock()

        def on_audio(block: np.ndarray) -> None:
            waited = self.clock() - pressed_at
            if not take.audio:
                logger.info("First audio %.2f s after the key press", waited)
            # A Bluetooth headset can send empty audio for seconds while it connects,
            # and words spoken before then are lost. So "recording" waits for sound,
            # but not for ever: some microphones are perfectly silent in a quiet room.
            if take.sound_at is None and (block.any() or waited > CONNECTING):
                take.sound_at = waited
                logger.info("First sound %.2f s after the key press", waited)
            if not take.live and take.sound_at is not None and waited >= self.fade:
                take.live = True
                self.on_state("recording")
            take.audio.append(block)
            self.on_level(float(np.sqrt(np.mean(block * block))) if len(block) else 0.0)
            segment = take.segmenter.add(block)
            if segment is not None:
                self._hand_over(take, segment)
            if self.paste_sooner or self.on_words is not None or self.paste_phrase is not None:
                self._look(take, len(block))

        self.on_state("opening")
        try:
            self.microphone.start(on_audio)
        except Exception as e:
            self._take = None
            logger.exception("Could not open the microphone")
            self.on_state("error")
            self.notify(f"Could not open the microphone: {e}")

    def stop(self) -> None:
        released_at = self.clock()
        finish = self.microphone.finish
        if self.paste_sooner and self._take is not None:
            segmenter = self._take.segmenter
            finish = lambda: self.microphone.finish(  # noqa: E731
                lambda: ahead.quiet_for(segmenter.so_far()[1]) >= ahead.SETTLED
            )
        take = self._end(finish)
        if take is None:
            return
        take.released_at = released_at
        take.closed_at = self.clock()
        if sum(map(len, take.audio)) < SHORTEST * RATE:
            take.cancelled = True
            self.on_state("ready")
            self.notify("That was too short. Keep recording for as long as you speak.")
            return
        self.on_state("working")
        self._jobs.put(lambda: self._finish(take))
        self.ready_microphone()

    def cancel(self) -> None:
        take = self._end(self.microphone.stop)
        if take is not None:
            take.cancelled = True
            self.on_state("ready")

    def ready_microphone(self) -> None:
        try:
            self.microphone.prepare()
        except Exception:
            logger.exception("Could not prepare the microphone")  # `start` tries again

    @property
    def recording(self) -> bool:
        return self._take is not None

    def _end(self, close_microphone: Callable[[], None]) -> Optional[_Take]:
        take = self._take
        if take is None:
            return None
        try:
            close_microphone()
        except Exception:
            logger.exception("The microphone did not close cleanly")
        self._take = None
        self.last_used = self.clock()
        return take

    def prepare(self, language: str) -> None:
        """Load the model for a language in the background."""
        if self._take is not None and self.paste_phrase is not None:
            self._take.language = language  # the person asked for it while speaking
        self._jobs.put(lambda: self._prepare(language))

    def close(self) -> None:
        self.cancel()
        self._jobs.put(None)
        self._thread.join(timeout=10)

    def wait(self) -> None:
        """Block until everything asked for so far is done."""
        done = threading.Event()
        self._jobs.put(done.set)
        done.wait()

    # -- on the worker thread --------------------------------------------------

    def _work(self) -> None:
        while True:
            job = self._jobs.get()
            if job is None:
                return
            self._working.set()
            try:
                job()
            except Exception as e:
                logger.exception("Dictation failed")
                self.on_state("error")
                self.notify(f"Dictation failed: {e}")
            finally:
                self._working.clear()

    def _prepare(self, language: str) -> None:
        self._engine_for(language)
        try:
            self._load_command_engine(language)
        except Exception as e:
            logger.exception("Could not load the model for voice commands")
            self.notify(f"Voice commands will not work in this language yet: {e}")
        going_on = self._take is not None and self.paste_phrase is not None
        self.on_state("recording" if going_on else "ready")

    def _load_command_engine(self, language: str) -> None:
        """Commands are spoken in English, which the models for other languages mishear."""
        english = getattr(self._engine, "english", None)
        if self.on_command is None or language == "english" or english is not None:
            self._command_engine = english
        elif self._command_engine is None:
            self._command_engine = self._create(MODELS["parakeet-small"], "english")

    def _engine_for(self, language: str) -> engines.Engine:
        spec = self.ladder.current(language)
        while spec.id != self._engine_id or self._engine is None:
            try:
                self._load(spec, language)
            except Exception as e:
                logger.exception("Could not load %s", spec.name)
                lower = self.ladder.step_down(language)
                if lower is None:
                    raise RuntimeError(f"{spec.name} could not be loaded: {e}") from e
                self.notify(f"{spec.name} could not be loaded. Using {lower.name}.")
                spec = lower
        return self._engine

    def _load(self, spec: ModelSpec, language: str) -> None:
        self._engine, self._engine_id = None, ""  # free the old model first
        self._engine, self._engine_id = self._create(spec, language), spec.id

    def _create(self, spec: ModelSpec, language: str) -> engines.Engine:
        if not self.store.installed(spec):
            self.on_state("downloading")
            self.notify(f"Downloading {spec.name} ({spec.download_mb} MB). This happens once.")
        engine = self.create(
            spec,
            self.store.install(spec, lambda done, total: self.on_download(spec, done, total)),
            self.ladder.hardware,
        )
        engine.transcribe(np.zeros(RATE, np.float32), LANGUAGES[language])  # first run is slow
        tidy("नमस्ते", LANGUAGES[language])  # so is this, which reads the word lists
        return engine

    def _is_command(self, take: _Take, text: str = "") -> bool:
        """
        Whether this was an instruction, which has then been carried out. `text` is what the
        language's own model wrote. Without it, an English model listens.
        """
        if self.on_command is None:
            return False
        if text:
            return self.on_command(in_latin(text, LANGUAGES[take.language].code))
        audio = ahead.from_the_first_sound(self.last_audio)
        if len(audio) > LONGEST * RATE:
            return False
        reading = take.reading
        if reading and reading.command and reading.covers(0, self.last_audio):
            return self.on_command(reading.command)
        if self._command_engine is None or not has_speech(audio):
            return False
        return self.on_command(self._hear_command(audio))

    def _hear_command(self, audio: np.ndarray, engine: Optional[engines.Engine] = None) -> str:
        return (engine or self._command_engine).transcribe(
            level_out(audio), LANGUAGES["english"], [*self.vocabulary.names, *HINTS]
        )

    def _hand_over(self, take: _Take, segment: np.ndarray) -> None:
        number, take.segments = take.segments, take.segments + 1

        def job() -> None:
            heard = take.reading.command if take.reading else ""
            self._segment(take, segment, number)
            if self.paste_phrase is not None:
                self._type_phrase(take, segment, heard)

        self._jobs.put(job)

    def _type_settled(self, take: _Take, safe: List[str]) -> None:
        """Paste the words that will not change any more, in the middle of a phrase."""
        if take is not self._take or self.paste_phrase is None or take.typed_from < len(take.texts):
            return  # released, or an earlier phrase could not be pasted yet
        if take.held is not None:
            return
        if self.on_command is not None:
            latin = in_latin(" ".join(safe), LANGUAGES[take.language].code)
            if not take.out and may_become_one(latin):
                return
            safe = safe[: self._switch_starts(take, safe)]
        new = ahead.after(take.out, safe) if len(safe) >= len(take.out) else []
        if new and self._put(take, new):
            take.out += new

    def _put(self, take: _Take, words: List[str], space: bool = True) -> bool:
        instead = self.moved_on() if take.lead else None
        if instead is not None:
            take.lead = instead
            if not words:
                return True
        if not self.paste_phrase(take.lead + " ".join(words), space):
            return False
        take.lead = ""
        take.unsent = take.unsent or bool(words)
        return True

    def _decide(self, take: _Take, audio: Optional[np.ndarray] = None) -> None:
        """
        A model that hears a phrase alone ends it with a full stop, also where the person only
        stopped to think. Hearing the next words with it shows which it was. Without `audio`,
        the full stop stays.
        """
        if take.held is None:
            return
        (before, language), take.held = take.held, None
        said = take.typed[-1]
        mark = said[-1]
        if audio is not None and language == take.language and self.moved_on() is None:
            text = self._engine.transcribe(
                level_out(ahead.across(before, audio)), LANGUAGES[language], self.vocabulary.names
            )
            found = ahead.mark_after(said.split(), clean(text).split())
            mark = mark if found is None else found
        take.typed[-1] = said.rstrip(".?!") + mark
        take.lead = f"{mark} "

    def _type_phrase(self, take: _Take, audio: np.ndarray, heard: str) -> None:
        """Paste what is left of a phrase that has ended, unless it was an instruction."""
        if take is not self._take:
            return  # the key was released, so `_finish` pastes the rest
        if self._phrase_is_command(take, audio, heard):
            self._decide(take)
            self._show_coming(take, [])
            return
        self._obey_the_end(take, audio, released=False)
        if self._clean(take, take.texts[take.typed_from :]):
            self._decide(take, audio)
        rest = self._rest(take)
        ends = bool(rest) and rest[-1][-1] in ".?!" and len(rest[-1]) > 1
        shown = [*rest[:-1], rest[-1].rstrip(".?!")] if ends else rest
        if not rest or self._put(take, shown, space=not ends):
            self._typed(take, rest)
            if ends:
                take.held = audio, take.language
            self._show_coming(take, [])

    def _typed(self, take: _Take, rest: List[str]) -> None:
        phrase = " ".join(take.out + rest)
        if phrase:
            take.typed.append(phrase)
        take.typed_from, take.out = len(take.texts), []

    def _rest(self, take: _Take) -> List[str]:
        return ahead.after(take.out, self._clean(take, take.texts[take.typed_from :]).split())

    def _phrase_is_command(self, take: _Take, audio: np.ndarray, heard: str) -> bool:
        """`heard` is what the English model made of it, if it has read it already."""
        if self.on_command is None or take.out:
            return False
        if take.typed_from == len(take.texts):
            return False  # nothing was said
        text = self._clean(take, take.texts[take.typed_from :])
        tries = [in_latin(text, LANGUAGES[take.language].code)]
        if take.language != "english" and self._command_engine is not None:
            # The wait before an instruction, for as long as nobody spoke, is no part of it.
            audio = ahead.from_the_first_sound(audio)
            if heard or len(audio) <= LONGEST * RATE:
                tries.insert(0, heard or self._hear_command(audio))
        if not any(self.on_command(words) for words in tries):
            return False
        del take.texts[take.typed_from :]
        take.obeyed = True
        return True

    def _switch_starts(self, take: _Take, words: List[str]) -> Optional[int]:
        code = LANGUAGES[take.language].code
        return switch_starts([in_latin(word, code) for word in words])

    def _obey_the_end(self, take: _Take, audio: np.ndarray, released: bool) -> None:
        """
        Carry out a "switch to Tamil" at the end of a phrase, if there was a short pause
        before it, and leave it out of the text.
        """
        if self.on_command is None or take.typed_from == len(take.texts):
            return
        words = self._clean(take, take.texts[take.typed_from :]).split()
        tries = MOST_GAPS if self._switch_starts(take, words) else 0
        # The Indian models may write nothing at all for English words. Listening for them
        # takes a moment, though, and nobody should have to wait for that at the end.
        if not tries and take.language != "english" and self._command_engine and not released:
            tries = 1
        for start in ahead.after_gaps(audio)[:tries]:
            if len(audio) - start > LONGEST_SWITCH * RATE:
                return
            heard = self._hear_command(audio[start:], self._command_engine or self._engine)
            if switch_starts(heard.split()) != 0:
                continue
            language = LANGUAGES[take.language]  # obeying may change it
            tail = " ".join(words[self._switch_starts(take, words) or 0 :])
            if self.on_command(heard) or (
                tries > 1 and self.on_command(in_latin(tail, language.code))
            ):
                before = level_out(ahead.with_more_quiet(audio[:start], start))
                text = self._engine.transcribe(before, language, self.vocabulary.names)
                text = self.vocabulary.apply(tidy(text, language))
                # Whatever was pasted already has to count as said.
                rest = ahead.after(take.out, text.split())
                take.texts[take.typed_from :] = [" ".join(take.out + rest)]
                take.obeyed = True
                return

    def _clean(self, take: _Take, texts: List[str]) -> str:
        # For a breath or a click, a model may write a full stop or question mark and no words.
        said = [text for text in texts if any(map(str.isalnum, text))]
        text = tidy(" ".join(said), LANGUAGES[take.language])
        if not any(map(str.isalnum, text)):
            return ""  # "Um. ." leaves one too
        text = self.vocabulary.apply(text)
        if len(take.typed) > take.sent and take.typed[-1][-1] not in ".?!।":
            return go_on(text, self.vocabulary.names)  # there was a pause within a sentence
        return text

    def _look(self, take: _Take, samples: int) -> None:
        """Called with each block of sound, so it only decides whether to read ahead."""
        take.unlooked += samples
        # A reading never waits in line: by the time it was its turn, it would be out of date.
        if take.unlooked < ahead.LOOK_EVERY or take.asked.is_set() or self.busy_reading:
            return
        take.unlooked = 0
        number, audio = take.segmenter.so_far()
        if self.send_after and self.paste_phrase is not None:
            silent, noisy = self._silent(take, audio)
            if silent or noisy:
                # Whatever was said but is not pasted yet goes first.
                phrase = take.segmenter.cut(number, len(audio)) if take.words else None
                if phrase is not None:
                    self._hand_over(take, phrase)
                self._jobs.put(lambda: self._send(take, noisy))
                return
        if take.held is not None and not has_speech(audio):
            # The cut was in the middle of the quiet that ended the phrase.
            if len(audio) >= (ahead.SENTENCE - ahead.PHRASE / 2) * RATE:
                self._jobs.put(lambda: self._end_sentence(take))
                return
        spoken = ahead.end_of_sound(audio)
        quiet = len(audio) - spoken
        long_enough = spoken >= ahead.SHORTEST_PHRASE * RATE
        if self.paste_phrase is not None and long_enough and quiet >= ahead.PHRASE * RATE:
            phrase = take.segmenter.cut(number, len(audio) - quiet // 2)
            if phrase is not None:
                self._hand_over(take, phrase)
            return
        last = take.reading
        if last and last.segment == number and spoken <= last.length and last.covers(number, audio):
            return  # nothing was said since
        early = self.paste_sooner or self.paste_phrase is not None
        paused = early and quiet >= ahead.PAUSE * RATE
        enough = number or take.words or ahead.sounding_for(audio) >= ahead.FIRST_WORDS
        live = self.on_words is not None or self.paste_phrase is not None
        due = live and enough and self.clock() >= take.next_words
        if (paused or due) and has_speech(audio):
            take.asked.set()
            self._jobs.put(lambda: self._read_ahead(take, number, audio, spoken, paused))

    def _silent(self, take: _Take, audio: np.ndarray) -> Tuple[bool, bool]:
        """
        Whether the person has said nothing for `send_after` seconds, going by the sound, and
        whether by the words. In noise the sound never stops, but no words are added.
        """
        if not take.unsent and not take.words:
            return False, False
        if has_speech(audio):
            quiet = ahead.quiet_for(audio)
        else:  # the cut was in the middle of the quiet that ended the phrase
            quiet = len(audio) / RATE + ahead.PHRASE / 2
        by_words = take.read_at - take.changed_at >= self.send_after
        return quiet >= self.send_after, by_words

    def _send(self, take: _Take, noisy: bool) -> None:
        if take is not self._take or not take.unsent:
            return
        if self.moved_on() is not None:  # sent by hand, or busy with something else
            take.unsent = False
            return
        if not noisy and has_speech(take.segmenter.so_far()[1]):
            return  # speaking again
        self._end_sentence(take)
        if self.press_enter():
            take.unsent, take.sent = False, len(take.typed)

    @property
    def busy_reading(self) -> bool:
        return self._working.is_set() or not self._jobs.empty()

    def _read_ahead(
        self, take: _Take, number: int, audio: np.ndarray, spoken: int, paused: bool
    ) -> None:
        try:
            if take.cancelled:
                return
            started = self.clock()
            take.read_at = started
            language = LANGUAGES[take.language]
            text = self._engine_for(take.language).transcribe(
                level_out(ahead.with_more_quiet(audio, spoken)), language, self.vocabulary.names
            )
            reading = ahead.Reading(number, len(audio), spoken, text)
            if self.on_words is not None or self.paste_phrase is not None:
                if len(text.split()) > 2 and ahead.sounding_for(audio) >= ahead.ENOUGH_AFTER:
                    self._decide(take, audio)
                self._use_words(take, text)
                typing = self.paste_phrase is not None
                share = ahead.TYPE_SHARE if typing else ahead.SHARE
                every = ahead.TYPE_EVERY if typing else ahead.WORDS_EVERY
                take.next_words = started + max(every, (self.clock() - started) / share)
            first = number == 0 or self.paste_phrase is not None
            sounding = ahead.from_the_first_sound(audio)
            short = first and not take.out and len(sounding) <= LONGEST * RATE
            listening = self.on_command is not None and self._command_engine is not None
            if paused and short and listening and take.language != "english":
                reading.command = self._hear_command(sounding)
            take.reading = reading
        except Exception:
            logger.exception("Reading ahead failed")  # the speech is read again at the end
        finally:
            take.asked.clear()

    def _use_words(self, take: _Take, text: str) -> None:
        words = self._clean(take, [text]).split()
        if words and ahead.after(take.words, words) + ahead.after(words, take.words):
            take.changed_at = take.read_at
        settled, rest = ahead.agreed(take.words, words)
        safe, take.words = ahead.safe(take.words, words), words
        before = " ".join([*take.typed, self._clean(take, take.texts[take.typed_from :])])
        coming = self.only_new_words and self.paste_phrase is not None
        if take is self._take and self.on_words is not None and not coming:  # not once released
            self.on_words(f"{before} {settled}".strip(), rest)
        self._type_settled(take, safe)
        if coming:
            waiting = self._clean(take, take.texts[take.typed_from :]).split()
            self._show_coming(take, ahead.after(take.out, waiting + words))

    def _show_coming(self, take: _Take, words: List[str]) -> None:
        if take is self._take and self.on_words is not None and self.only_new_words:
            self.on_words("", " ".join(words))

    def _segment(self, take: _Take, audio: np.ndarray, number: int) -> None:
        reading, take.reading = take.reading, None
        take.words = []
        if take.cancelled or not len(audio):
            return
        take.unread.append(audio)
        take.heard = take.heard or has_speech(audio)
        if not take.heard:
            return
        if reading and len(take.unread) == 1 and reading.covers(number, audio):
            take.texts.append(reading.text)
            take.unread = []
            return
        engine = self._engine_for(take.language)
        for part in take.unread:
            # Now that there is speech, a softer part of it counts too. True silence
            # is still skipped, because models invent words for it.
            if has_speech(part, soft=True):
                text = engine.transcribe(
                    level_out(part), LANGUAGES[take.language], self.vocabulary.names
                )
                take.texts.append(text)
        take.unread = []

    def _finish(self, take: _Take) -> None:
        self.last_audio = np.concatenate(take.audio)
        recording = Recording(take.language, self.last_audio)
        self.recordings.add(recording)
        started = self.clock()
        by_phrase = bool(take.typed or take.out or take.obeyed)
        if not by_phrase and take.language != "english" and self._is_command(take):
            recording.command = True
            return
        checking = self.clock() - started
        heard = take.reading.command if take.reading else ""
        recording.language = take.language  # it may have been changed while speaking
        last = take.segmenter.finish()
        self._segment(take, last, take.segments)
        if by_phrase and self._phrase_is_command(take, last, heard):
            self._end_sentence(take)
            recording.text, recording.command = " ".join(take.typed), True
            return
        if self.paste_phrase is not None:
            self._obey_the_end(take, last, released=True)
        logger.info("Volume at the start, every 0.1 s: %s dB", opening_volume(take.audio))
        if already_speaking(self.last_audio):
            logger.info("Speech had already begun when the recording started")
            self.early_starts += 1
        if self._clean(take, take.texts[take.typed_from :]):
            self._decide(take, last)
        rest = " ".join(self._rest(take))
        if not rest:
            self._end_sentence(take)
        text = " ".join([*take.typed, *take.out, rest]).strip()
        recording.text = text
        if not text and take.obeyed:
            recording.command = True
            self.on_state("ready")
            return
        if not text:
            self.on_state("ready")
            self.notify(self._why_nothing(take))
            return
        if not by_phrase and self._is_command(take, text):
            recording.text, recording.command = "", True
            return
        ready = self.clock()
        pasted = self.deliver(take.lead + rest) if rest else True
        took = self.clock() - take.released_at
        audio = self.last_audio
        self.last = Result(take.language, text, audio, took, pasted)
        self.last_used = self.clock()
        self.recent.setdefault(take.language, deque(maxlen=8)).append(audio[: 25 * RATE])
        seconds = len(audio) / RATE
        # Never log the text itself: it can hold anything the person says.
        volume = 20 * np.log10(max(1e-6, float(np.percentile(loudness(audio), 80))))
        logger.info(
            "%.1f s of %s in %.2f s with %s, %.2f s of it to check for a command, volume %.0f dB",
            seconds, take.language, took, self._engine_id, checking, volume,
        )
        self._note_timing(take, seconds, took, ready)
        self.on_state("ready")
        if not pasted:
            self.notify("The text is on the clipboard. Paste it to insert it.")
        lower = self.ladder.record(take.language, seconds, took - checking)
        if lower is not None:
            self.notify(f"That was too slow, so I switched to {lower.name}.")
            self.prepare(take.language)

    def _end_sentence(self, take: _Take) -> None:
        """Paste a full stop that was still waiting."""
        self._decide(take)
        if take.lead.strip() and self.paste_phrase is not None:
            self._put(take, [], space=False)

    def _note_timing(self, take: _Take, seconds: float, took: float, ready: float) -> None:
        on = [n for n, yes in (("sooner", self.paste_sooner), ("words", self.on_words),
                               ("phrases", self.paste_phrase),
                               ("cursor", self.only_new_words)) if yes]
        line = (
            f"{seconds:.1f} s of {take.language} [{' and '.join(on) or 'as usual'}]: "
            f"{took:.2f} s = {take.closed_at - take.released_at:.2f} listening on "
            f"+ {ready - take.closed_at:.2f} recognising "
            f"+ {took - (ready - take.released_at):.2f} pasting"
        )
        self.timings.append(line)
        logger.info("%s", line)

    @staticmethod
    def _why_nothing(take: _Take) -> str:
        peak = max((float(np.abs(b).max()) for b in take.audio if len(b)), default=0.0)
        if peak < MUTED:
            where = " and Settings > Privacy > Microphone" if sys.platform == "win32" else ""
            return f"The microphone sent only silence. Check that it is not muted{where}."
        return "No speech was heard. Try speaking louder or closer to the microphone."
