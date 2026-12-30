# Transcription tools

Locivox began as these tools: they turn recordings, or a microphone, into text files with Whisper.
Everything runs on your computer. To type into other apps by speaking, use
[dictation](DICTATION.md) instead, which is lighter and knows the Indian languages.

## Set up

You need Python 3.9 or newer and [FFmpeg](https://ffmpeg.org/):

```bash
brew install ffmpeg          # macOS
sudo apt install ffmpeg libportaudio2   # Ubuntu and Debian
choco install ffmpeg         # Windows
```

Then, in the Locivox folder:

```bash
./setup.sh                   # macOS and Linux
source venv/bin/activate

setup.bat                    # Windows
venv\Scripts\activate
```

`setup.bat` installs only what `src/cli.py` needs. For the other tools on Windows, also run
`pip install silero-vad librosa jellyfish PyQt6`.

If something fails, see [TROUBLESHOOTING.md](TROUBLESHOOTING.md).

## The tools

| Command | What it does |
| --- | --- |
| `python src/cli.py` | Records from the microphone between two presses of Enter, then transcribes |
| `python src/cli.py --file audio.wav` | Transcribes one file |
| `python -m src.cli_streaming` | Transcribes while you speak, until Ctrl + C |
| `python -m src.cli_batch recordings/` | Transcribes a folder, or the files you name |
| `python -m src.watcher inbox/` | Watches a folder and transcribes each new file |
| `python -m src.gui_main` | Opens the desktop window |

Results go to `output/`. Add `--help` to any command except the last to see its options. These are
the ones you are likely to need:

| Option | Works with | Values |
| --- | --- | --- |
| `--model` | all | `tiny`, `base`, `small`, `medium`, `large`. Larger is slower and usually more accurate |
| `--language` | `cli.py` | `en`, `es`, `auto` and so on |
| `--output-format` | `cli.py` | `txt`, `json`, `srt` |
| `--format` | batch, watcher | `txt`, `json`, `srt` |
| `--device` | batch, watcher | `cpu` or `cuda`. In `cli_streaming` it is the number of the microphone |
| `--vocab` | batch, watcher | A file with your own terms |
| `--output` | batch, watcher | Another folder for the results |
| `--recursive`, `--overwrite`, `--report FILE` | batch | Include subfolders, redo finished files, save a report |
| `--interval`, `--process-existing` | watcher | Seconds between looks, and whether to start with the files already there |

Defaults are in `config.yaml`. In its `streaming` section, a larger `chunk_overlap` helps if words
are lost between chunks, and a higher `vad_threshold` skips more silence.

## Your own terms

Put words that Whisper gets wrong in `vocabulary.txt`, with the ways it writes them:

```text
# The right spelling, then what to replace
Kubernetes: coober netes, kube ernetes
FastAPI: fast api
YourProjectName
```

Similar spellings are corrected too. The `vocabulary` section of `config.yaml` decides how:

- `library: jellyfish` compares how words sound, and needs `pip install jellyfish`.
- `library: fuzzy` compares spelling, and needs nothing. It also takes over if the chosen library is
  missing. Raise `fuzzy_threshold` if it changes words it should not.
- `library: abydos` offers many more algorithms, chosen with `abydos_algorithm`.

To add your own, subclass `PhoneticMatcher` in `src/matchers.py` and pass it to
`MatcherFactory.register`.

## From Python

```python
from src.streaming import StreamingTranscriber
from src.utils import load_config

transcriber = StreamingTranscriber(
    load_config("config.yaml"), callback=lambda text, is_final: print(text)
)
transcriber.start()
transcriber.add_audio(samples)  # float32, mono, 16 kHz
transcriber.stop()
print(transcriber.get_full_text())
```

More are in [examples](examples).
