"""Command line for dictation: locivox-dictate"""

from __future__ import annotations

import argparse
import os
import signal
import subprocess
import sys
import time
from dataclasses import asdict
from pathlib import Path
from typing import List, Optional

from src.dictation import settings as paths
from src.dictation.catalog import FLEX_PAGE, LANGUAGES, MODELS, PRACTISED, SPOKEN, label, resolve
from src.dictation.settings import Settings
from src.dictation.version import version


def main(argv: Optional[List[str]] = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")  # Hindi on a Windows console
    args = _parser().parse_args(argv)
    try:
        return args.action(args) or 0
    except KeyboardInterrupt:
        return 130
    except ModuleNotFoundError as e:
        if (e.name or "").startswith("src"):
            raise
        print(f"Error: dictation needs a package that is missing: {e.name}", file=sys.stderr)
        print('Install it with: pip install "locivox[dictation]"', file=sys.stderr)
        return 1
    except (ValueError, RuntimeError, OSError) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="locivox-dictate", description="Hold a key and dictate into any app, offline."
    )
    parser.set_defaults(action=run)
    parser.add_argument("--version", action="version", version=f"Locivox dictation {version()}")
    commands = parser.add_subparsers(metavar="command")

    def add(name, action, help):
        command = commands.add_parser(name, help=help, description=help)
        command.set_defaults(action=action)
        return command

    add("run", run, "start dictation (the default)")
    add("setup", setup, "choose a language and record a few sentences to test models with")
    add("update", update, "get the newest version")
    add("status", status, "show this computer, the models in use and what comes next")
    spoken = add("practice", practice, "say everyday phrases: listen, repeat and compare")
    spoken.add_argument("language", nargs="?", default=PRACTISED[0], choices=PRACTISED)
    add("microphones", microphones, "list microphones")
    add("toggle", toggle, "start or stop recording in the running app (Linux and macOS)")
    command = add("test", test, "test the next model up now, instead of when idle")
    command.add_argument("language", nargs="?", choices=SPOKEN)
    command = add("try-live", try_live, "measure if a model that writes as you speak could keep up")
    command.add_argument("language", choices=("english", "hindi"))
    command.add_argument("--chunk", type=int, choices=(560, 1120), default=560,
                         help="thousandths of a second heard at a time; 1120 is less work")
    command = add("install", install, "download a model")
    command.add_argument("model", choices=sorted(MODELS))
    command = add("use", use, "choose a model by hand")
    command.add_argument("language", choices=SPOKEN)
    command.add_argument("model", choices=sorted(MODELS))
    command = add("set", change, "change a setting")
    command.add_argument("name")
    command.add_argument("value")
    command = add("transcribe", transcribe, "transcribe a 16-bit WAV file and show the time taken")
    command.add_argument("file", type=Path)
    command.add_argument("--language", choices=SPOKEN)
    command.add_argument("--model", choices=sorted(MODELS))
    return parser


def _parts():
    from src.dictation.app import build_ladder
    from src.dictation.store import ModelStore

    settings = Settings.load()
    store = ModelStore(Path(settings.models_dir))
    return settings, store, build_ladder(settings, store)


def _not_while_running() -> None:
    from src.dictation.app import running_pid

    if running_pid():
        raise RuntimeError("Locivox is running. Quit it from the tray icon first.")


def _progress(done: int, total: int) -> None:
    if sys.stdout.isatty() and total:
        end = "\n" if done >= total else ""
        print(f"\r  {done >> 20} of {total >> 20} MB", end=end, flush=True)


def run(args) -> int:
    from src.dictation.app import App, readable, start_logging

    _not_while_running()
    start_logging()
    print(f"Locivox dictation, version {version()}")
    settings = Settings.load()
    language = LANGUAGES[resolve(settings.language, settings.script)].name
    how = "Hold" if settings.mode == "hold" else "Press"
    print(f"{how} {readable(settings.hotkey)} to dictate in {language}.")
    print("Look for the Locivox icon in the tray. It is green when ready, red when recording.")
    App(settings).run()
    return 0


def setup(args) -> int:
    import numpy as np

    from src.dictation.audio import Microphone, has_speech
    from src.dictation.clips import SENTENCES, ClipStore

    _not_while_running()
    settings = Settings.load()
    print("Which language will you dictate in most?")
    for number, language in enumerate(SPOKEN, 1):
        print(f"  {number}. {label(language)}")
    answer = input(f"Number [{SPOKEN.index(settings.language) + 1}]: ").strip()
    if answer:
        if answer not in [str(n) for n in range(1, len(SPOKEN) + 1)]:
            raise ValueError("Please answer with one of the numbers shown")
        settings = settings.change("language", SPOKEN[int(answer) - 1])
    print("\nModels can take several gigabytes. Choose a folder on a disk with space.")
    folder = input(f"Folder [{settings.models_dir}]: ").strip().strip('"')
    if folder:
        settings = settings.change("models_dir", str(Path(folder).expanduser().resolve()))
    settings.save()

    language = resolve(settings.language, settings.script)
    if language not in SENTENCES:  # with one model, there is nothing to compare
        print("\nDone. Start dictating with: locivox-dictate")
        return 0
    print("\nRead six sentences aloud, and Locivox can check which model hears you best.")
    print("The recordings stay on this computer, in:")
    print(f"  {paths.clips_dir()}")
    if input("Record them now? [Y/n]: ").strip().lower() in ("n", "no"):
        return 0
    clips = ClipStore(paths.clips_dir())
    microphone = Microphone(settings.microphone, way=settings.microphone_way)
    for sentence in SENTENCES[language]:
        while True:
            print(f"\n  {sentence}")
            if input("Enter to start, s to skip: ").strip().lower() == "s":
                break
            blocks: list = []
            microphone.start(blocks.append)
            try:
                input("Recording. Press Enter when done.")
            finally:
                microphone.finish()
            audio = np.concatenate(blocks) if blocks else np.zeros(0, np.float32)
            if has_speech(audio) and len(audio) <= 25 * 16000:
                clips.add(language, audio, sentence)
                break
            print("That was too quiet or too long. Please try again.")
    print("\nDone. Start dictating with: locivox-dictate")
    return 0


def update(args) -> int:
    from src.dictation import version as program
    from src.dictation.app import running_pid

    pid = running_pid()
    if pid:
        # Left running, the old version would still be the one that answers the hotkey.
        import psutil

        print("Closing Locivox...")
        process = psutil.Process(pid)
        process.terminate()
        process.wait(10)
    print("Getting the newest version...")
    program.update()
    # This process still has the old version loaded, so ask a new one.
    subprocess.run([sys.executable, "-m", "src.dictation", "--version"], check=True)
    return 0


def status(args) -> int:
    from src.dictation.app import running_pid
    from src.dictation.clips import ClipStore

    settings, store, ladder = _parts()
    hw = ladder.hardware
    gpu = "NVIDIA GPU" if hw.cuda else "no NVIDIA GPU"
    print(f"Version:  {version()}")
    print(f"Computer: {hw.cores} cores, {hw.ram_mb / 1024:.0f} GB memory, {gpu}")
    print(f"Running:  {'yes' if running_pid() else 'no'}")
    print(f"Limit:    {settings.time_limit:g} s after a 10 s sentence\n")
    clips = ClipStore(paths.clips_dir())
    for name in SPOKEN:
        language = resolve(name, settings.script)
        marker = "*" if name == settings.language else " "
        print(f"{marker} {LANGUAGES[language].name}  ({clips.count(language)} test recordings)")
        current = ladder.current(language)
        candidate = ladder.next_candidate(language)
        for spec in ladder.steps(language):
            notes = [
                n
                for n, yes in (
                    ("in use", spec == current),
                    ("next to test", spec == candidate),
                    ("downloaded", store.installed(spec)),
                    ("needs you to install it", spec in ladder.needs_install(language)),
                )
                if yes
            ]
            print(f"      {spec.id:18} {spec.download_mb:5} MB  {', '.join(notes)}")
    print("\nSettings:")
    for key, value in asdict(settings).items():
        print(f"  {key}: {value}")
    return 0


def practice(args) -> int:
    from src.dictation.practice_window import main as open_window

    open_window(args.language)
    return 0


def microphones(args) -> int:
    import sounddevice as sd

    for device in sd.query_devices():
        if device["max_input_channels"] > 0:
            print(device["name"])
    return 0


def toggle(args) -> int:
    from src.dictation.app import running_pid

    if not hasattr(signal, "SIGUSR2"):
        raise RuntimeError("Not available on Windows. Use the hotkey.")
    pid = running_pid()
    if pid is None:
        raise RuntimeError("Locivox is not running")
    os.kill(pid, signal.SIGUSR2)
    return 0


def test(args) -> int:
    from src.dictation.clips import ClipStore
    from src.dictation.ladder import MIN_CLIPS
    from src.dictation.tuner import Tuner

    _not_while_running()
    settings, store, ladder = _parts()
    language = resolve(args.language or settings.language, settings.script)
    clips = ClipStore(paths.clips_dir())
    if clips.count(language) < MIN_CLIPS:
        raise RuntimeError("Record some test sentences first: locivox-dictate setup")
    while True:
        candidate = ladder.next_candidate(language)
        if candidate is None:
            print(f"{LANGUAGES[language].name} uses {ladder.current(language).name}.")
            return 0
        print(f"Testing {candidate.name}...")
        better = Tuner(ladder, store, clips).run_once(language)
        if better is None and ladder.next_candidate(language) == candidate:
            raise RuntimeError(f"{candidate.name} could not be downloaded")
        print("  Better. Moving up." if better else "  Too slow, or no more accurate. Not used.")


def try_live(args) -> int:
    from src.dictation import engines
    from src.dictation.clips import ClipStore
    from src.dictation.live_models import LIVE, LiveModel, measure, verdict
    from src.dictation.text import Vocabulary

    _not_while_running()  # it would slow the measurements down
    settings, store, ladder = _parts()
    language = resolve(args.language, settings.script)
    clips = ClipStore(paths.clips_dir()).load(language)
    if not clips:
        raise ValueError(
            f"There are no recordings of you speaking {LANGUAGES[language].name} yet. "
            "Record six sentences first, with: python -m src.dictation setup"
        )
    spec, now = LIVE[args.language, args.chunk], ladder.current(language)
    if not store.installed(spec):
        print(f"Downloading {spec.name} ({spec.download_mb} MB), to {store.path(spec)}")
    folder, threads = store.install(spec, _progress), ladder.hardware.threads
    names = Vocabulary(paths.vocabulary_file(), paths.names_file()).names
    engine = engines.create(now, store.install(now, _progress), ladder.hardware)

    def today(audio):
        start = time.perf_counter()
        text = engine.transcribe(audio, LANGUAGES[language], names)
        return text, [time.perf_counter() - start]

    print(f"Measuring with {len(clips)} of your recordings...")
    scores = [measure(today, clips, language)]
    scores.append(measure(LiveModel(folder, threads, args.language, args.chunk).transcribe,
                          clips, language))
    for name, score in zip((now.name, spec.name), scores):
        print(
            f"{name}: {score.wrong:.0%} of words wrong, busy {score.work:.0%} of the time, "
            f"slowest step {score.slowest:.2f} s"
        )
    print(verdict(scores[1], scores[0], args.chunk))
    print("Dictation still uses the same model as before.")
    return 0


def install(args) -> int:
    from src.dictation.store import ModelStore

    spec = MODELS[args.model]
    if spec.gated:
        print(f"{spec.name} has its own licence. Read and accept it first: {FLEX_PAGE}")
        print("Installing it also downloads a script by the model's publisher, which Locivox runs.")
        answer = input("Have you accepted the terms, and do you want to continue? [y/N]: ")
        if answer.strip().lower() not in ("y", "yes"):
            return 1
    print(f"Downloading {spec.name} ({spec.download_mb} MB)")
    folder = ModelStore(Path(Settings.load().models_dir)).install(spec, _progress)
    print("Done.")
    if spec.gated:
        requirements = folder / "requirements.txt"
        print(f'Now install what it needs: pip install -r "{requirements}"')
    return 0


def use(args) -> int:
    _not_while_running()
    settings, _, ladder = _parts()
    ladder.choose(resolve(args.language, settings.script), args.model)
    print(f"{LANGUAGES[args.language].name} now uses {MODELS[args.model].name}.")
    return 0


def change(args) -> int:
    settings = Settings.load().change(args.name, args.value)
    if args.name == "hotkey":
        from pynput.keyboard import HotKey

        HotKey.parse(args.value)  # raises ValueError if it cannot be understood
    settings.save()
    print(f"{args.name} is now {getattr(settings, args.name)}. Restart Locivox to apply it.")
    return 0


def transcribe(args) -> int:
    from src.dictation import engines
    from src.dictation.audio import RATE, load_wav
    from src.dictation.latin import tidy
    from src.dictation.text import Vocabulary

    settings, store, ladder = _parts()
    language = resolve(args.language or settings.language, settings.script)
    spec = MODELS[args.model] if args.model else ladder.current(language)
    audio = load_wav(args.file)
    vocabulary = Vocabulary(paths.vocabulary_file(), paths.names_file())
    if len(audio) > 30 * RATE:
        raise ValueError("Please use a recording of 30 seconds or less")
    engine = engines.create(spec, store.install(spec, _progress), ladder.hardware)
    start = time.perf_counter()
    text = engine.transcribe(audio, LANGUAGES[language], vocabulary.names)
    took = time.perf_counter() - start
    print(vocabulary.apply(tidy(text, LANGUAGES[language])))
    print(f"[{spec.name}: {len(audio) / RATE:.1f} s of speech in {took:.2f} s]", file=sys.stderr)
    return 0
