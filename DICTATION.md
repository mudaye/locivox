# Dictation

Hold a key, speak, let go. Locivox transcribes on your computer and pastes the text into the
app in front. It needs the internet only to download models.

## Set up

You need [Python](https://www.python.org/downloads/) 3.9 or newer.

**On Windows**, double-click `start-dictation.bat`. The first time, it installs what is needed
and runs the setup. After that it just starts Locivox.
If it cannot find Python, it offers to install it.

**Anywhere else**, or to do it by hand, in the Locivox folder. On Ubuntu or Debian, first run
`sudo apt install python3-venv python3-dev gcc python3-tk libportaudio2 xclip`:

```bash
python -m venv venv
venv\Scripts\activate            # Windows
source venv/bin/activate         # macOS and Linux
pip install -r requirements-dictation.txt
python -m src.dictation setup
python -m src.dictation
```

`setup` asks for your main language and where to keep models. For languages that have several
models it then offers to record six sentences. Recording them lets Locivox check which model hears *you* best. They stay on your
computer. If your system drive is small, choose a folder on another drive.

If Locivox is installed as a package with `pip install "locivox[dictation]"`, use
`locivox-dictate` in place of `python -m src.dictation`.

### Update

On Windows, double-click `update-dictation.bat`. It closes Locivox, gets the newest version and
starts it again. In a copy made with `git clone` it runs `git pull` on your branch. Your settings, models and recordings are kept. The version is shown when
Locivox starts and in the tray menu.

## Use

| Computer | Hold to dictate |
| --- | --- |
| Windows | Ctrl + Win |
| macOS | Ctrl + Option |
| Linux | Ctrl + Alt |

- A small bar at the bottom of the screen shows when Locivox is listening, with a moving sound
  meter, then what it pasted or what went wrong. Start speaking when it says *Listening*.
  On macOS, use the tray icon instead: green when ready, red while recording and amber while
  transcribing.
- When you let go, it still records for a moment to catch your last word. *Got it* means that
  everything has been recorded.
- If the first word is still lost when you speak right away, tick *Keep the microphone on* in
  the tray menu. Locivox then also hears the half second before the keys. That stays in memory,
  is thrown away unless you dictate, and the microphone goes off after five unused minutes.
- Names are hard to guess. List yours under *My names* in the tray menu: people in full, places,
  products. In English, Locivox then listens for them. The Indian languages cannot do this yet.
- If first words go missing, choose *Test the microphone...* in the tray menu and count aloud. It
  finds the quickest way to open your microphone, and "Listening" then appears only once it can
  hear you. *Keep the microphone on* also catches words spoken together with the key press.
- If other words go missing, choose *Save and play the last recording* in the tray menu. If you can
  hear the word, the model missed it. If you cannot, the microphone did.
- Noticed a mistake a few dictations later? *Recent recordings* in the tray menu has the last 10,
  with what Locivox wrote for each. Choose there how many to keep, from only the last one to 20.
  They are held in memory until Locivox closes, and saved only if you choose *Save and play*. If
  they add up to more than 30 minutes, the oldest go first, which keeps them under about 60 MB.
- To avoid holding the keys, right-click the tray icon and choose to press once to start and
  again to stop.
- Press Esc to cancel. While holding, any other key cancels too.
- Right-click the icon to change language, or to fix the last dictation. Tick a correction
  there and Locivox always makes it from then on. Teach it a name, such as "Srinivas", and it
  also catches other spellings that sound the same. Ordinary words are only matched exactly.
- **macOS** asks for the Microphone, Accessibility and Input Monitoring permissions.
- **Linux on Wayland** hides hotkeys from apps. Bind a system shortcut to
  `python -m src.dictation toggle`, and install `wtype` for pasting.

### Voice commands

Tick *Voice commands* in the tray menu, and you can also tell Locivox what to change. Hold the
same keys and say, in English, whichever language you dictate in:

| Say | What happens |
| --- | --- |
| "Switch to Tamil", "Change the language to Hindi" | Changes the language, to any in the tray menu |
| "Switch to Hindi and English", "Switch to Marathi and English" | Hinglish, Minglish |
| "Write in Tamil script", "Write in its own script", "Write in Latin letters" | Changes the letters |
| "Undo", "Go back" | Right after a command: puts back what it changed |
| "What are the settings?", "Which language is on?" | Shows the settings in the bar |
| "Keep the microphone on", "Keep the microphone off" | As in the tray menu. Off still turns it on while you dictate |
| "Hold to talk", "Press to talk" | As in the tray menu |
| "Show voice commands" | Shows examples |
| "Turn off voice commands" | Only the tray menu turns them on again |
| "Type that" | Right after a command: types its words instead, and puts back what it changed |

- You can start with "Locivox", but you do not have to.
- Commands are not typed. The answer appears in the bar at the bottom of the screen.
- It is a command only if you say nothing else while holding the keys. "We should switch to Tamil"
  is typed.
- If a command gets typed, choose *Copy what was heard, to report a failed command* in the tray
  menu. It copies the last ten short dictations as each model heard them. They are kept only in
  memory.
- The first word is easily lost while the microphone is off between dictations. Tick *Keep the
  microphone on* if commands often fail.
- "Hinglish" and "Minglish" are nearly always heard as "English", so use the names in the table.
- Of 12 synthetic voices each asking for a later language, 9 or more were understood for Telugu,
  Punjabi, Nepali, Sanskrit, Bodo, Manipuri, Sindhi, Kashmiri, Urdu, Santali and Dogri, and 6 to 8
  for Malayalam, Konkani, Odia, Assamese and Maithili. The tray menu always works.
- The small English model checks dictations of up to 8 seconds, in every language. Longer
  ones are never commands. For Hindi and Marathi this takes about 500 MB more memory.

## Languages and models

Each language starts on its first model and moves right only when that is an improvement.

| Language | Models, lightest first |
| --- | --- |
| Indian English | Parakeet small, Parakeet, Whisper turbo, Whisper turbo on an NVIDIA GPU |
| Hindi | IndicConformer Hindi, Flex |
| Marathi | IndicConformer Marathi, Flex |
| Hinglish | IndicConformer Hindi with Parakeet small, Hinglish Apex, Flex |
| Minglish | IndicConformer Marathi with Parakeet small, Flex |
| Gujarati | IndicConformer Gujarati with Parakeet small |
| Kannada | IndicConformer Kannada with Parakeet small |
| Tamil | IndicConformer Tamil with Parakeet small |
| Bengali | IndicConformer Bengali with Parakeet small |
| Telugu, Malayalam, Punjabi, Konkani, Nepali, Odia, Assamese, Sanskrit, Maithili | Their own IndicConformer, with Parakeet small |
| Urdu | IndicConformer Hindi with Parakeet small. In Urdu script, IndicConformer Urdu |
| Bodo, Manipuri, Sindhi, Santali, Dogri, Kashmiri | Their own IndicConformer |

All but Hindi and Marathi have one entry each, which also handles English mixed in. Each model
is a download of about 190 MB. The tray menu keeps the languages after Bengali under *More
languages*.

Dogri, Kashmiri, Maithili, Santali and Sindhi are marked *experimental*, because the model got
about 3 to 4 words in 10 wrong. [How the others did](#the-languages-under-more-languages) is
below.

### Latin letters or the language's own script

Hindi and Marathi are written in Latin letters: "kal meeting hai", "mala udya meeting ahe". For
Devanagari, tick *Write Hindi and Marathi in Devanagari* in the tray menu. In Devanagari,
English words are written by sound ("मीटिंग"), unless you have Flex.

Gujarati, Kannada, Tamil and Bengali work the same way: "kale meeting chhe", "naale meeting ide",
"naalaikku meeting irukku", "kal meeting ache". The tray menu offers their own script while one of them is chosen.
The choice is shared, so changing language keeps it.

So do Telugu, Malayalam, Punjabi, Konkani, Urdu, Nepali, Odia, Assamese, Sanskrit and Maithili:
"naaku meeting undi", "enikku meeting undu", "meeting kinne vaje hai". Urdu in Latin letters is
written by the Hindi model, because the two sound alike. Bodo, Dogri and Sindhi are always in
Devanagari, Manipuri in Meetei Mayek, Santali in Ol Chiki and Kashmiri in Perso-Arabic script.
Sindhi in the Arabic script is not possible with this model.

After a pause, the Sanskrit model tends to invent a verse number, as printed texts have. Locivox
drops numbers that fall in silence and keeps the ones you say. Vedic pitch marks are removed, and
Om is always "ॐ", or "om" in Latin letters. With computer voices reciting four verses in short
pieces, 131 of 264 pieces had an invented number before, and 4 after.

Words that people use about software, such as "configurable" and "overwrite", have their own list,
`src/dictation/latin_data/software.txt`. Add a word there, with how it is said in Devanagari, if
Locivox keeps missing it.

The IndicConformer models write only Devanagari, so Locivox converts it, and works out which
words were English. That adds about 0.02 seconds. On recordings of mixed Hindi and
English, it gave 84% of the English words that the model had heard their right spelling, and
turned 1% of the Hindi words into English ones. No recordings of mixed Marathi and English
were found to test with. On written Marathi sentences with English words, the figures were 85%
and under 1%. These models do not write punctuation or capitals.

On 200 recordings of everyday speech in each of the newer languages, about 85% of the English words
in Gujarati and Kannada and 80% in Tamil got their right spelling. On 120 other recordings each,
about 2% of the native words wrongly became English ones. Claude judged both by eye, so treat
them as estimates. To stop a common word from turning English, add it to `everyday-gu.txt`,
`everyday-kn.txt` or the one for your language in `src/dictation/latin_data`.

Bengali was tested on 201 recordings: 15% of the words were wrong in read sentences, and 14% in
everyday speech from a collection that the model's makers also use. Mixed Bengali and English was
tried only on a few written sentences.

For four of the later languages, Claude read 45 written transcripts of everyday speech each, not
used for tuning. About 90% of the English words in Punjabi and Konkani got their right spelling,
and about 75% in Telugu and Malayalam. Around 1% of the native words wrongly became English ones.
These were transcripts typed by people, so mistakes of the speech model come on top. Nobody who
speaks these languages has checked the spelling yet.

- If an English word comes out wrong, fix it with *Fix the last dictation* and tick *Always
  change*.
- **Hindi or Hinglish, Marathi or Minglish?** The mixed ones also check for speech that is
  mostly English, and give it to the English model instead. If you never speak whole
  sentences of English, there is no difference.

### What to expect on a weak laptop

Measured on two processor cores with no GPU, on public recordings of Indian speakers. The
processor was a server's, so your timings will differ; Locivox measures your computer itself.

| Speech | Model | Words wrong | Time per 10 s of speech |
| --- | --- | --- | --- |
| Indian English, read sentences | Parakeet small | 9% | 0.3 s |
| Indian English, read sentences | Parakeet | 6% | 1.1 s |
| Indian English, technical lectures | Parakeet small | 33% | 0.3 s |
| Indian English, technical lectures | Parakeet | 28% | 1.1 s |
| Hindi | IndicConformer Hindi | 15% | 0.7 s |
| Marathi | IndicConformer Marathi | 20% | 0.7 s |
| Gujarati, read sentences | IndicConformer Gujarati | 16% | 0.5 s |
| Kannada, read sentences | IndicConformer Kannada | 18% | 0.5 s |
| Tamil, read sentences | IndicConformer Tamil | 26% | 0.5 s |
| Bengali, read sentences | IndicConformer Bengali | 15% | 0.4 s |
| Hinglish | Hinglish Apex | not measured | 5.3 s, over the limit |

For comparison, Whisper base got 20% and 37% of the English words wrong, in 1.0 to 1.2 s.
Older processors, without the AVX-512 or VNNI instructions, take longer than this table.

The English, Gujarati, Kannada, Tamil and Bengali rows use 60 recordings each and the others 15 to 25.
Spelling differences count as mistakes. Kannada and Tamil join several words into one, so one wrong
sound costs more there: in Kannada, 5% of the letters were wrong. In everyday speech, more words
differ from the reference: 20% in Gujarati and 36 to 39% in Kannada and Tamil. Part of that is
spoken forms that the reference spells formally.

#### The languages under *More languages*

Tested on 60 to 100 recordings of everyday speech in each language, from
[IndicVoices](https://huggingface.co/datasets/ai4bharat/IndicVoices). The model's makers also use
that collection, so your results may be worse. Each takes about 0.5 s per 10 s of speech, as Tamil
does. Read sentences are from [FLEURS](https://huggingface.co/datasets/google/fleurs), 60 each.

| Language | Words wrong | Letters wrong | Words wrong, read sentences |
| --- | --- | --- | --- |
| Urdu, in Urdu script | 10% | 4% | 18% |
| Punjabi | 11% | 5% | 14% |
| Nepali | 13% | 4% | 24% |
| Assamese | 18% | 6% | 26% |
| Sanskrit | 21% | 5% | |
| Bodo | 22% | 6% | |
| Manipuri | 26% | 8% | |
| Odia | 26% | 8% | 20% |
| Telugu | 27% | 8% | 20% |
| Konkani | 29% | 10% | |
| Malayalam | 41% | 10% | 21% |
| Sindhi (experimental) | 29% | 11% | |
| Santali (experimental) | 34% | 9% | |
| Dogri (experimental) | 36% | 19% | |
| Maithili (experimental) | 37% | 14% | |
| Kashmiri (experimental) | 39% | 13% | |

Malayalam joins several words into one, so one wrong letter counts as a whole wrong word. Urdu in
Latin letters was only tried on 25 recordings, by eye. Assamese loses its apostrophes: "ক'ব"
is written "ক ব".

#### Why Hinglish starts on the Hindi model

Hinglish used to start on another model, Hinglish Swift, which writes Latin letters and
punctuation itself. The Hindi model with Parakeet small replaced it after this comparison on
446 recordings. The last two columns are for one processor core.

| Speech | Words wrong, now | Words wrong, Swift | Time per 10 s, now | Time per 10 s, Swift |
| --- | --- | --- | --- | --- |
| Everyday Hindi | 8% | 19% | 1.2 s | 3.0 s |
| Hindi mixed with English | 26% | 23% | 1.3 s | 3.7 s |
| English | 15% | 17% | 1.8 s | 2.5 s |

The Hindi recordings come from the same collection, IndicVoices, that the makers of the Hindi
model use, so that row may flatter it.

### How upgrades work

While the computer is idle and plugged in, Locivox tests the next model on your speech. It
moves up only if both are true:

1. Text appears within 2 seconds of a 10-second sentence, with some time to spare.
2. The model makes fewer mistakes on your test sentences. If you have not recorded any,
   Locivox relies on published results instead and tests speed only.

If more than 1 dictation in 10 goes over the limit, it steps back down. Models over 700 MB are
offered in the tray menu but never downloaded unasked.

```bash
python -m src.dictation status            # what is in use, and what is next
python -m src.dictation test hindi        # test now instead of waiting
python -m src.dictation install hinglish-apex
python -m src.dictation use english parakeet
python -m src.dictation transcribe clip.wav --model parakeet
```

### Adding Flex for Hinglish and Minglish

[Indic-Transcribe Flex](https://huggingface.co/bodhan-ai/indic-transcribe-flex) by Bodhan AI
and AI4Bharat has its own licence, so you have to accept it yourself:

1. Sign in to Hugging Face and accept the terms on the
   [CPU version's page](https://huggingface.co/omkar9896/indic-transcribe-openvino-int8).
2. Run `pip install -r requirements-flex.txt`, then `hf auth login`.
3. Run `python -m src.dictation install flex`. This also downloads a Python script by the
   publisher of the CPU version, which Locivox runs to use the model.
4. Run the `pip install` command it prints.

## Settings

Change one with `python -m src.dictation set NAME VALUE`, then restart Locivox.

| Name | Default | Meaning |
| --- | --- | --- |
| `hotkey` | see above | For example `"<ctrl>+<alt>"` or `"<f9>"` |
| `mode` | `hold` | `toggle` starts and stops with a press |
| `paste_keys` | `ctrl+v` | `ctrl+shift+v` suits many terminals |
| `time_limit` | `2.0` | Seconds allowed after a 10-second sentence |
| `auto_upgrade` | `on` | Test better models when idle |
| `max_download_mb` | `700` | Largest model to download unasked |
| `save_clips` | `off` | Keep the recordings you correct, to judge future upgrades |
| `keep_recordings` | `10` | Recent recordings to hold in memory, from 1 to 50 |
| `microphone_stays_on` | `off` | Listen between dictations, to catch the first word |
| `voice_commands` | `off` | Obey instructions such as "switch to Tamil" |
| `paste_sooner` | `off` | Experiment: read speech during pauses. See below |
| `paste_phrases` | `off` | Experiment: paste while you speak. Needs `mode` to be `toggle` |
| `type_phrases` | `on` | With `paste_phrases`, on Windows: type the words as key presses |
| `send_after` | `0` | Experiment: press Enter after this many seconds of silence, such as `3` |
| `words_at_cursor` | `off` | Experiment: show words at the text cursor until they are pasted |
| `live_words` | `off` | Experiment: show the words while you speak. See below |
| `microphone` | system default | Part of a name from `python -m src.dictation microphones` |
| `models_dir` | app data | Where models are kept |

## Experiments: closer to real time

All of these are off until you turn them on, under *Experiments* in the tray menu. Turned off,
Locivox works as it did before, with the same models.

- **Paste sooner.** Locivox reads what you have said whenever you pause, and stops listening for
  a late last word once you have been quiet for 0.35 seconds. If anything follows the pause, it
  reads the speech again, so no word is left out. In steady noise it hears no pauses, and works
  as usual.
- **Paste while I speak.** A word goes into your app once two readings in a row agree on it,
  usually about 2 seconds after you say it. The last words of a phrase follow when you
  pause for 0.6 seconds. Press the keys once to start and again to stop. Holding them cannot
  work, because pasting is itself a shortcut, and with Ctrl and Win held down it would be a
  different one. So this option switches Locivox to pressing. Words go to the window in front at
  that moment, and are not corrected later.
  In English, a full stop waits for your next words, because you may only have stopped to think.
  After 1.5 seconds of quiet it is pasted anyway. If you press Enter or click before that, to
  send a message for instance, it is left out, so that it cannot end up in the next message.
  On Windows, the words are typed as key presses, so what you copied stays on the clipboard, and a
  slow program cannot lose a phrase. If a program does not take them well, untick *Type those
  words as key presses*, and they are pasted.
  With voice commands on, you can also say one in the middle, such as "switch to Marathi", with a
  short pause before it and a longer one after. Words that sound like the start of a command wait
  until that is clear.
- **Press Enter when I stop talking.** Choose how many seconds of silence it takes; 3 is a good
  start. Everything you said is pasted first, and then Enter is pressed once, so you can send one
  message after another without touching the keyboard. In noise it goes by whether you say new
  words. If you press Enter yourself, click or go to another window, it leaves that text alone.
  Careful: a long pause to think sends an unfinished message, and in a terminal Enter runs what
  was typed. This turns on *Paste while I speak*, which it needs.
- **Show the words while I speak.** The model reads your speech again about once a second, or
  less often if it is slow, and shows the words in the status window. White words are settled and
  grey ones may change. They are not typed into your document from there. There is no status
  window on macOS, so this does nothing there.
- **Show the words at my cursor.** The grey words appear where they are about to be pasted, and go
  away once they are, so that they and your text read as one line. This turns on *Paste while I
  speak* and *Show the words while I speak*, which it needs. Windows only. Some programs do not
  say where their text cursor is. There, the words stay in the status window.
- **Copy how long the last dictations took.** This splits each wait into listening on,
  recognising and pasting. It holds no text.

Measured in real time with a simulated microphone on one server core. The keys were released
0.05 to 0.4 seconds after the last word. English is 7 dictations and Hindi 12.

| | As usual | Paste sooner | Words while speaking | Both |
| --- | --- | --- | --- | --- |
| English, usual wait | 0.97 s | 0.55 s | 0.92 s | 0.56 s |
| English, longest wait | 1.10 s | 0.83 s | 1.04 s | 0.96 s |
| Hindi, usual wait (two sets of 6) | 1.16 and 1.04 s | 0.93 and 0.68 s | 1.15 and 0.82 s | 0.93 and 0.70 s |
| Hindi, longest wait | 1.38 s | 1.24 s | 1.61 s | 1.59 s |
| Processor busy while speaking | 8 to 12% | 12 to 17% | 31 to 37% | 32 to 39% |

The longest waits come from letting go while a reading is under way, which then has to end first.

Pasting while speaking, measured the same way with four to eight recordings each:

| | Median delay of a word | Pasted before the keys are pressed again |
| --- | --- | --- |
| English | 1.5 s | 60% |
| English, noise added | 1.5 s | 57% |
| Hindi, noise added | 2.3 s | 58% |
| Marathi | 1.7 s | 41% |
| Marathi in Latin letters, noise added | 3.5 s | 58% |

The recordings are single sentences of 4 to 14 seconds. In longer speech, more is pasted early.
Compared with reading each recording once, at most one more word in about 60 was wrong.

### Models built for live speech

`python -m src.dictation try-live english` (or `hindi`) downloads a model of about 670 MB that
writes as you speak, and measures it on the sentences you recorded in setup. It does not change
which model dictation uses. `--chunk 1120` tries a version that needs less work but is slower to
show words. Quit Locivox first.

| On two server cores | Words wrong | Today's model | Work, compared with today's |
| --- | --- | --- | --- |
| Nemotron streaming, English, 56 sentences | 1.4% | 2.8% | about 6 times |
| Nemotron 3.5 streaming, Hindi, 30 sentences | 13% | 12% | about 5 to 6 times |

It was busy 33 to 46% of the time there. Older processors without VNNI will probably be busier.
The English sentences are easy ones that the models may have learned from.

## Practise speaking

Choose *Practise speaking* in the tray menu, then Bengali, Marathi or Tamil, or run
`python -m src.dictation practice marathi`. For each of 33 to 41 everyday phrases: listen, record
yourself, and see which words Locivox recognised. *Play both* puts the voice and your recording
side by side. The first time, each language downloads its voice (77 MB) and, unless you already
dictate in it, its speech model (190 MB). After that it works offline, and your recordings are
gone when you close the window.

**If a mark is wrong**, click the word, or press its number: a word you said well that was not
recognised, or one you said wrongly that was. Click again to take it back. *Copy marks* copies how
many marks were wrong and in which phrases, to paste into a message. To find mistakes of the second
kind, say a word wrongly on purpose now and then.

**How far to trust it.** Locivox checks whether each word can be recognised, not how good it
sounds.

| | Bengali | Marathi | Tamil |
| --- | --- | --- | --- |
| Words of its own two voices recognised, at normal speed | 98% | 96% | 99% |
| Words doubted in recordings of people reading longer sentences | 7% | 10% | 13% |
| Lost breath noticed ("balo" for "bhalo") | 1 in 3 | 1 in 4 | |
| The two kinds of T and D mixed up, noticed | under half | under half | 3 in 4 |
| "s" for "sh", noticed | 2 of 26 | 4 of 6 | |
| "n" for the "n" of "pani", noticed | | 2 of 16 | 1 of 6 |
| "l" for the "zh" of "mazhai", noticed | | | 2 of 12 |

The wrong sounds were made with the voices, not by people. If one word is never recognised but
sounds right to you, go on. Noise around you makes the marks worse.

The phrases and translations were written by contributors to Tatoeba. They were chosen, and their
pronunciation written down, by Claude, and no Bengali, Marathi or Tamil speaker has checked them
yet. The Tamil phrases are mostly in the written form, "irukkireergal", which people shorten when
they talk. The Bengali voice learned from speakers in India and Bangladesh; the two used here are
from India.

Reading other text aloud is not possible yet: the voices need sounds, not letters.
Sources and licences are in `src/dictation/practice_data/README.md`.

## Privacy

Speech and text stay on the computer. Recordings are saved only during `setup`, or when you
correct a dictation with `save_clips` on. The last few recordings are held in memory for
testing models, and are gone when Locivox closes. The log holds timings, never your words.
The practice window keeps the text of what it heard, and the marks, in `practice-<language>.jsonl`
beside the settings, so that *Copy marks* can use them. Delete the file to start again.
Dictated text passes through the clipboard, except with *Paste while I speak* on Windows, and replaces what was there. It is not put back, as a
slow program could then paste that instead of your words. To keep what you copy, turn on
Windows' clipboard history, and press Win+V to choose from it.
