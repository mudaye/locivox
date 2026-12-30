# Locivox

**Dictation for the way India actually speaks, on the laptop you already have, with nothing leaving it.**

Hold a key in any app, talk, let go. The words appear at your cursor. Indian English and 22 Indian
languages, with English mixed in the way people really mix it. No graphics card, no account, no
cloud. It can also help you [learn to speak](#learn-a-language-by-speaking-it) Bengali, Marathi or
Tamil.

| What a speech model writes | What Locivox types |
| --- | --- |
| कल ऑफिस मे मीटिंग है प्लीज सबको बता दो | kal office mein meeting hai please sabko bata do |
| लॅपटॉप स्लो झालाय रिस्टार्ट करून बघ | laptop slow jhalay restart karun bagh |
| நாளைக்கு ஆபீஸ்ல மீட்டிங் இருக்கு | naalaikku officela meeting irukku |

If you want the language's own script instead, that is one tick in the menu or a voice command.

## Why this exists

Good dictation apps already exist. Many of them assume at least one of three things about you:

- **that you speak one language at a time.** Much of India doesn't. "Kal meeting hai" is one
  sentence, not a Hindi sentence with an error in it.
- **that you have a fast computer.** Accurate speech models are usually built and timed on graphics
  cards and many-core processors. On an old two-core laptop, the same models can keep you waiting
  longer than typing would have.
- **that you don't mind sending your voice to someone else's.** That is the usual way around a slow
  computer.

**Locivox exists for the person all three leave out:** someone who speaks two or three languages in
a day, on an ordinary laptop, and wants what they say to stay there.

It is built for, and tried out on, a laptop with a two-core Intel i5-7200U from 2016 and no graphics
card. That laptop is the target, not the fallback.

## What that decides

Everything else follows from four rules.

1. **Too slow means not used, however accurate.** Text has to appear within 2 seconds of a
   10-second sentence. A dedicated Hinglish model took 5.3 seconds on two cores, so Locivox does not
   switch to it there. Better models are tested on *your* computer while it is idle, and it moves up
   only to one that is fast enough and, if you recorded test sentences, makes fewer mistakes on
   *your* voice.
2. **Mixed speech is the normal case.** Small, fast models for Indian languages write English words
   by sound: "मीटिंग". Locivox works out which words were English and gives them their spelling
   back, in about 0.02 seconds and without a second AI model.
3. **Your voice stays on your computer.** Locivox goes online to download models, voices and
   updates. It never uploads what you say, and there is no server to upload it to.
4. **The failures get published too.** The numbers below include the bad ones.

## How well it works

Measured on two processor cores without a graphics card, on public recordings of Indian speakers.
These were a server's cores, so expect other timings on yours.

| Speech | Words wrong | Time per 10 s of speech |
| --- | --- | --- |
| Indian English, read sentences | 9%, or 6% with the larger model | 0.3 s, or 1.1 s |
| Indian English, technical lectures | 33%, or 28% with the larger model | 0.3 s, or 1.1 s |
| Hindi | 15% | 0.7 s |
| Marathi | 20% | 0.7 s |
| Bengali, read sentences | 15% | 0.4 s |
| Gujarati, read sentences | 16% | 0.5 s |
| Kannada, read sentences | 18% | 0.5 s |
| Tamil, read sentences | 26% | 0.5 s |
| Hindi mixed with English | 26% | 1.3 s, on one core |

For comparison, Whisper base got 20% of the read English and 37% of the lectures wrong, in 1.0 to
1.2 seconds.

**On the i5 laptop itself**, half of 17 dictations were on screen within 0.25 seconds of finishing,
with the *Paste sooner* experiment on.

Results for the other 16 languages run from 10% of words wrong (Urdu) to 41% (Malayalam, which joins
several words into one). [DICTATION.md](DICTATION.md#what-to-expect-on-a-weak-laptop) has all of
them, and how each was tested.

### Where it falls short

- **It has been proven on one laptop.** That laptop has 32 GB of memory. The default models need
  roughly 0.7 to 1.2 GB, but no machine with little memory has been tried.
- **Speech that is half English, half something else is the hardest.** One word in four is still
  wrong in mixed Hindi and English.
- **The Indian language models write no punctuation or capitals.**
- **Dogri, Kashmiri, Maithili, Santali and Sindhi are experimental.** They get 3 to 4 words in 10
  wrong.
- **The 16 newest languages are nearly unchecked.** Only Sanskrit has been tried by a person, and only
  briefly. [You could be the first](#help-wanted) for the others.
- **There is no installer.** You need Python. Windows gets the most testing, and pasting on macOS
  has not been tested at all.

## Try it

**Windows:** install [Python](https://www.python.org/downloads/) 3.9 or newer,
[download Locivox](https://github.com/mudaye/locivox/archive/refs/heads/main.zip), unzip it and
double-click `start-dictation.bat`. The first start sets everything up. Then hold **Ctrl + Win** in
any app and speak.

**macOS and Linux.** On Ubuntu or Debian, first install what Python leaves out:

```bash
sudo apt install python3-venv python3-dev gcc python3-tk libportaudio2 xclip
```

Then, on both:

```bash
git clone https://github.com/mudaye/locivox.git
cd locivox
python3 -m venv venv
source venv/bin/activate
pip install -r requirements-dictation.txt
python -m src.dictation setup
python -m src.dictation
```

Hold **Ctrl + Option** on macOS or **Ctrl + Alt** on Linux.

**With pip:** `pip install "locivox[dictation]"`, then `locivox-dictate setup` and
`locivox-dictate`. This also installs the [transcription tools](#also-in-this-repository) and
PyTorch, so it is a much larger download than the ways above.

Each Indian language downloads about 190 MB the first time, and 140 MB more once for the English
mixed into it. After that you can turn the Wi-Fi off.

## Learn a language by speaking it

A speech model that hears a language can also tell you whether you were understood. Choose
*Practise speaking* in the menu, then Bengali, Marathi or Tamil, and take 33 to 41 everyday phrases
one at a time:

1. **Listen** to the phrase.
2. **Say it** and record yourself.
3. **See which words were recognised**, and which were not.
4. **Compare**: hear the voice and your own recording one after the other.

Like dictation, it runs on your computer. Your recordings are gone when you close the window.

**How far to trust it.** A mark means "recognised", not "well pronounced". In recordings of people
reading aloud, it doubted 7% of the words in Bengali, 10% in Marathi and 13% in Tamil. It misses many
slips too, such as "balo" for "bhalo" two times in three. If a mark is wrong, click the word to say
so. No native speaker has checked the phrases yet. [DICTATION.md](DICTATION.md#practise-speaking) has
the measurements.

## What else it does

- **Types while you are still talking.** Words land in your app about 1.5 seconds behind you in
  English, and 1.7 to 3.5 in Hindi and Marathi. An experiment, off until you turn it on.
- **Obeys voice commands**, once you tick them in the menu. Say "switch to Tamil" or "write in its own
  script", even in the middle of a recording when it types as you talk.
- **Learns names.** Teach it one, and it also catches other spellings that sound the same.

[DICTATION.md](DICTATION.md) covers all of it, with every setting.

## The languages

| Written in | Languages |
| --- | --- |
| Latin letters or their own script | Hindi, Marathi, Gujarati, Kannada, Tamil, Bengali, Telugu, Malayalam, Punjabi, Konkani, Urdu, Nepali, Odia, Assamese, Sanskrit, Maithili |
| Their own script only | Bodo, Manipuri, Santali, Kashmiri, Dogri, and Sindhi (in Devanagari) |
| English | Indian English |

## What is ours, and what is not

**The speech models are other people's work**, and Locivox would be nothing without them:
[IndicConformer](https://huggingface.co/ai4bharat) by AI4Bharat for the Indian languages, Parakeet
by NVIDIA for English, and Whisper by OpenAI. They run on
[sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) and
[whisper.cpp](https://github.com/ggml-org/whisper.cpp). The practice voices are
[Piper](https://huggingface.co/rhasspy/piper-voices)'s.

**What Locivox adds is the judgement around them:** which model for which language on a weak
machine, when to refuse a better one, how to turn "मीटिंग" back into "meeting", and when a word is
settled enough to type while you are still speaking.

**If something else suits you better, use it:**

- [Handy](https://github.com/cjpais/Handy) is a polished offline dictation app with proper
  installers. Pick it if you don't need Indian languages.
- [LiveWhisper](https://github.com/itsskofficial/LiveWhisper) also writes Indian languages in Latin
  letters, adds punctuation, and has a Windows installer. It is at its best with an NVIDIA graphics
  card.
- [vaak](https://github.com/amlan-pattnayak/vaak) offers a larger IndicConformer model for 22 Indian
  languages, along with AI editing.

Pick Locivox if your laptop is slow, your sentences are mixed, and you want to see the error rates
before you trust it.

## Help wanted

The most useful thing you can bring is your ear. If you speak one of these languages, dictate for
ten minutes and [open an issue](https://github.com/mudaye/locivox/issues) with what you said, what
Locivox wrote, and the language. Timings from other old laptops are just as welcome.

For code, see [CONTRIBUTING.md](CONTRIBUTING.md). Common words and their spellings are plain text
files in [`src/dictation/latin_data`](src/dictation/latin_data), so fixing your language doesn't
take a programmer.

## Also in this repository

Locivox began as a set of Whisper tools for transcribing files and live audio. They are still here: a
command line, a desktop window, batch jobs, folder watching, and TXT, JSON or SRT output. Start
with [TRANSCRIPTION.md](TRANSCRIPTION.md). They use heavier models than dictation does.

## Licence

The code is under the [MIT licence](LICENSE). The word lists in `src/dictation/latin_data` come from
public datasets and keep
[their own licences](src/dictation/latin_data/README.md), some of them CC BY-SA. The practice
phrases come from Tatoeba, under [CC BY](src/dictation/practice_data/README.md). Each speech model
and voice has its own licence too.

*Locivox: Latin* loci, *of a place, and* vox, *voice. A voice that stays where it is.*
