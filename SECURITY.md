# Security

## Reporting a problem

Please do not open a public issue. Use
[Report a vulnerability](https://github.com/mudaye/locivox/security/advisories/new), which only the
maintainer can see. Say what you did, what happened, and which version you have
(`python -m src.dictation --version`).

Locivox is a small project, so fixes go into the newest version only.

## What to know

- Dictation listens for its hotkey in every app, uses the microphone, and pastes through the
  clipboard. It needs no administrator rights.
- What you say is never uploaded. [DICTATION.md](DICTATION.md#privacy) lists what is kept on your
  computer.
- Speech models are downloaded from Hugging Face and checked against the checksum it gives. The ones
  that come from individuals' copies are pinned to one version.
- `update-dictation.bat` replaces the program with the newest code from this repository.
- The optional Flex model runs a Python script supplied by its publisher. Nothing installs it unless
  you ask.
