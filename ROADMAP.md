# Roadmap

What Locivox is for is in the [README](README.md#why-this-exists). Ideas are judged against it: does
this help someone who mixes languages, on a slow laptop, without their voice leaving it?

There are no dates here, and nothing below is a promise. What has been done is in the
[changelog](CHANGELOG.md).

**Everything on this page is open to anyone.** If you want to work on something,
[open an issue](https://github.com/mudaye/locivox/issues) saying so, so that two people don't build
the same thing. [CONTRIBUTING.md](CONTRIBUTING.md) has the setup and the tests. You don't need a
fast computer.

## Known gaps in dictation

- No installer. You need Python.
- Proven on one laptop. Other old or small machines have not been tried.
- Of the 16 newest languages, only Sanskrit has been tried by a person, and only briefly.
- Speech that mixes Hindi and English still gets one word in four wrong.
- The Indian language models write no punctuation or capitals.
- Typing while you speak is still an experiment, off by default.
- Pasting on macOS, the graphics card model and Flex have not been tested.

## Ideas

- Entry modes: lists, a journal with times, to-dos with tick boxes, a brain dump split into
  paragraphs.
- Practice for more languages.
- Technical words in more languages. About 130 software words already keep their English spelling in
  every language written in Latin letters, but they were mostly tested in Kannada. The others need
  checking, and their gaps filling.
- A command line pack for Windows and Linux: say what you want done, and Locivox types the matching
  command. It could leave pressing Enter to you, since a misheard command can do harm.
- Reading selected text aloud, offline.

### Technical words in more languages

Say "configurable" in the middle of a Kannada sentence, and the speech model writes it by sound. A
list of about 130 software words that turns such words back into English is being tried in
[pull request 22](https://github.com/mudaye/locivox/pull/22). It is meant for every language written
in Latin letters, but was mostly tested in Kannada.

- **What is needed:** people who speak the other languages, to say these words in ordinary sentences
  and report what Locivox wrote. Then the missing spellings, and words from other fields such as
  medicine, law or accounts.
- **Where:** `software.txt` in that pull request, a plain text file with each word and how it is said
  in Devanagari. No programming needed. `src/dictation/latin.py` does the matching.

### A command line pack for Windows and Linux

Say what you want done, such as "show the largest files here", and Locivox types the matching
command.

- **What is needed:** a list of instructions with their commands for PowerShell and for Linux shells,
  a way to match what was heard to one of them, and a way to turn it on.
- **Where:** `src/dictation/commands.py` already tells voice commands from ordinary dictation, and is
  the closest thing to copy from.
- **To settle first:** a misheard command can do harm. One answer is to type it and leave pressing
  Enter to the person. It also has to stay fast on two processor cores, which rules out most language
  models.

### Reading selected text aloud

Select text in any app, press a key, and hear it, offline.

- **What is needed:** a way to get the selected text, and a small voice for each language.
- **Where:** `src/dictation/voice.py` already runs [Piper](https://huggingface.co/rhasspy/piper-voices)
  voices for Bengali, Marathi and Tamil, for the practice window.
- **The hard part:** those voices need the sounds of each word, and Locivox has them stored only for
  its practice phrases. Reading any text needs something that turns spelling into sounds.
  The usual program for that, eSpeak NG, is under the GPL, which doesn't fit with Locivox's licence.

## Ideas for the transcription tools

- Labels for who is speaking.
- More output formats, such as WebVTT and Markdown.
- Playing a recording in step with its text.
- Known problems in the desktop window: long transcripts slow it down, and interim text is not
  always replaced by the final text.
