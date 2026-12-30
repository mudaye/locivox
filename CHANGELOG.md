# Changelog

All notable changes to Locivox will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.5.0] - 2026-12-30

Locivox now dictates into any app. Install it with `pip install "locivox[dictation]"`, then run
`locivox-dictate setup`.

### Added
- `locivox-dictate`: hold a key in any app, speak, and the text is pasted at the cursor. Dictated text that is pasted stays on the clipboard, so that a slow
  program can't be given what you had copied before
- Indian English, Hindi, Marathi, Hinglish and Minglish, each with its own set of models
- Gujarati, Kannada and Tamil, in Latin letters or their own scripts, with English mixed in
- Bengali, in Latin letters or its own script
- Telugu, Malayalam, Punjabi, Konkani, Urdu, Nepali, Odia, Assamese, Sanskrit and Maithili, in
  Latin letters or their own scripts, and Bodo, Manipuri, Sindhi, Santali, Dogri and Kashmiri in
  their own scripts. Five of them are marked experimental
- A window for practising Bengali, Marathi and Tamil phrases: listen, repeat, and see which words
  were recognised, with a way to report marks that are wrong
- Marathi words such as "हवं" and "होतं" keep their last vowel in Latin letters: "hava", "hota"
- Models upgrade themselves: a heavier model is tested while the computer is idle, and used
  only if it is fast enough and, where test recordings exist, makes fewer mistakes
- Parakeet for Indian English, which made less than half the mistakes of Whisper base at a
  higher speed, and Whisper through whisper.cpp, with its window fitted to the speech
- A bar on screen that shows listening, transcribing, the result or the problem
- Words that trail off at the end of a sentence are raised before the model hears them
- The last 10 recordings in the tray menu, each with what was written for it, to look into a
  mistake after the next dictation. They stay in memory, and the number can be changed
- A one-time suggestion to keep the microphone on, if recordings keep starting mid-speech
- A microphone test, for laptops that swallow the first word
- Voice commands, off until you tick them in the tray menu: change the language or letters, undo
  that, and ask for the current settings, with or without saying "Locivox" first
- A list of your own names, which the English models listen for
- Names you teach it are recognised by sound, however they were misheard
- Hindi, Marathi and Minglish written in Latin letters, with English words given back their
  spelling, or in Devanagari if you prefer
- Hinglish and Minglish switch to the English model by themselves when you speak mostly English
- Experiments, off until you turn them on: paste sooner, paste while you speak, show words as you
  say them, and press Enter when you stop talking
- Filler-word removal, a personal vocabulary, and a window for fixing the last dictation

### Fixed
- About 130 software words, such as "configurable", "overwrite" and "logout", keep their English
  spelling in Latin-letter languages, even when they are misheard a little
- Sanskrit no longer gets invented verse numbers after a pause, or Vedic pitch marks, and Om is
  always written "ॐ", or "om" in Latin letters, where it used to go missing
- Installed copies of Locivox failed to start outside the source folder, because
  `config.yaml` was not part of the package
- Installing on Python 3.12 and newer, where the old pinned packages do not exist
- Model downloads try again when the server is busy or the connection drops
- Punctuation cleanup turned "hi there" into "hI there" and "10,000" into "10, 000"

## [0.4.1] - 2026-02-17

### Fixed
- Correct GitHub repository URLs in package metadata

## [0.4.0] - 2026-02-17

### Added
- Full PyQt6 GUI with real-time transcription display
- Settings dialog (model, audio, streaming, vocabulary, advanced tabs)
- Vocabulary Manager — CRUD, import/export, fuzzy/phonetic test matcher
- Right-click word correction with optional vocabulary integration
- Analytics module — session tracking, deduplication/punctuation/vocab events, auto-export
- Word-level timestamps from Faster-Whisper throughout the pipeline
- SRT export with real word-level timestamps (millisecond precision)
- JSON export with `words[]` and `segments[]` arrays
- Timestamp-based deduplication replacing word-matching (resolves punctuation edge cases)
- Graceful fallback for models without word timestamp support
- Custom vocabulary file format v2 (multi-line `correct:` / `- variation` blocks)

### Fixed
- Vocabulary corrections replacing words with literal "correct" (file format mismatch)
- Punctuation rules (`add_periods`, `capitalize_first`) firing on mid-sentence chunks
- Word timestamps lost after recording stopped (worker lifecycle caching)
- `chunk_start_offset` advancing by full chunk duration instead of step duration
- Vocabulary analytics misattributed to punctuation events
- `VocabularyManager` attribute error in GUI worker thread
- Duplicate words in timestamp export arrays

### Changed
- Punctuation pipeline now only applies safe rules (spacing, artifact removal)
  — Whisper's own capitalization and sentence-ending periods are preserved
- Analytics vocabulary events now only fire on genuine vocabulary matches
- Debug logging cleaned from production paths (transcriber, streaming, SRT export)

## [0.1.0] - 2026-02-13

### Added
- Initial release of Locivox CLI
- Model-agnostic STT architecture with factory pattern
- Support for Faster-Whisper engine (recommended)
- Support for OpenAI-Whisper engine
- Real-time microphone recording with device selection
- Audio file transcription support (WAV, MP3, FLAC, OGG, M4A)
- Multiple output formats (TXT, JSON, SRT)
- Automatic language detection
- YAML-based configuration system
- Comprehensive logging system
- CLI argument parsing for flexible usage
- Cross-platform support (Windows, macOS, Linux)
- CPU-optimized inference
- Colored console output for better UX
- Virtual environment setup scripts (setup.sh, setup.bat)
- Complete documentation (README, QUICKSTART, ROADMAP, TROUBLESHOOTING)

### Technical Details
- Python 3.9+ support
- Modular architecture (audio_capture, transcriber, utils, cli)
- Type hints throughout codebase
- Graceful error handling
- Support for model sizes: tiny, base, small, medium, large

### Documentation
- Comprehensive README with installation and usage guide
- Quick start guide (3-minute setup)
- Detailed roadmap with 6-phase development plan
- Troubleshooting guide for common issues
- Project structure documentation
- Contributing guidelines
- Security policy
- GitHub issue and PR templates
- MIT License

### Dependencies
- faster-whisper 1.0.3
- openai-whisper 20231117
- sounddevice 0.4.6
- numpy 1.26.0
- soundfile 0.12.1
- librosa (for resampling)
- torch 2.1.0 (CPU)
- torchaudio 2.1.0
- pyyaml 6.0.1
- colorama 0.4.6
- tqdm 4.66.1

[Unreleased]: https://github.com/mudaye/locivox/compare/v0.5.0...HEAD
[0.5.0]: https://github.com/mudaye/locivox/compare/v0.4.1...v0.5.0
[0.4.1]: https://github.com/mudaye/locivox/compare/v0.4.0...v0.4.1
[0.4.0]: https://github.com/mudaye/locivox/releases/tag/v0.4.0
