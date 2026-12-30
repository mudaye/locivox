# Contributing to Locivox

First off, thank you for considering contributing to Locivox! 🎉

## 🌟 How Can I Contribute?

### Reporting Bugs

**Before submitting a bug report:**
- Check the [TROUBLESHOOTING.md](TROUBLESHOOTING.md) guide
- Search existing [issues](https://github.com/mudaye/locivox/issues) to avoid duplicates

**When submitting a bug report, include:**
- OS and version (Windows 11, macOS 14, Ubuntu 22.04, etc.)
- Python version (`python --version`)
- Complete error message and stack trace
- Steps to reproduce
- Expected vs actual behavior
- For dictation: the output of `python -m src.dictation status`, and the end of `dictation.log`
- For the transcription tools: relevant config from `config.yaml`, and `logs/locivox.log`

### Suggesting Features

We love feature ideas! Please:
- Check the [ROADMAP.md](ROADMAP.md) first - it might already be planned
- Search existing feature requests
- Open an issue with the `enhancement` label
- Describe the use case and expected behavior

### Pull Requests

**We welcome PRs for:**
- Bug fixes
- Documentation improvements
- New STT engine integrations
- Performance optimizations
- Test coverage improvements
- New output formats
- UI/UX enhancements

**Before submitting:**
1. Fork the repo
2. Create a feature branch: `git checkout -b feature/amazing-feature`
3. Make your changes
4. Test thoroughly
5. Update documentation if needed
6. Commit with clear messages
7. Push to your fork
8. Open a Pull Request

## 🏗️ Development Setup

```bash
# Clone your fork
git clone https://github.com/YOUR-NAME/locivox.git
cd locivox

# Create virtual environment
python -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

pip install -r requirements-dictation.txt
pip install -r requirements-dev.txt

# Run the tests. The dictation ones use stand-ins. tests/test_cli.py downloads Whisper base
pytest
pytest tests/dictation            # one part
```

## 📝 Code Style

- Follow PEP 8 guidelines
- Use type hints for function signatures
- Add docstrings to all public functions/classes
- Keep functions focused and small
- Write descriptive variable names
- Add comments for complex logic

**Example:**
```python
def transcribe_audio(audio_data: np.ndarray, language: str = "en") -> Dict[str, Any]:
    """
    Transcribe audio data to text.
    
    Args:
        audio_data: NumPy array of audio samples (float32, mono, 16kHz)
        language: ISO language code or "auto" for detection
        
    Returns:
        Dictionary containing:
            - text: Full transcription
            - segments: List of timestamped segments
            - language: Detected or specified language
            
    Raises:
        RuntimeError: If model not loaded
        ValueError: If audio_data is invalid
    """
    # Implementation
```

## 🧪 Testing Guidelines

- Write unit tests for new functions
- Add integration tests for features
- Ensure tests pass before submitting PR
- Aim for >80% code coverage

## 📚 Documentation

- Update DICTATION.md or TRANSCRIPTION.md if adding features
- Add entries to TROUBLESHOOTING.md for common issues
- Update ROADMAP.md if you close a gap listed there
- Include docstrings for all public APIs
- Add examples for new functionality

## 🎯 Priority Areas

**No programming needed:**
- Dictate in a language you speak, and report what you said and what Locivox wrote
- Correct common words and spellings in `src/dictation/latin_data`
- Report timings from an old or small computer

**With programming:**
- The known gaps in [ROADMAP.md](ROADMAP.md)
- Tests, and bugs with clear steps to reproduce them

A new speech model needs numbers: words wrong, and seconds per 10 seconds of speech on two processor
cores. If it is too slow there, it can still be offered, but never as the first choice.

## 💬 Communication

- Use GitHub Issues for bug reports, feature requests and questions
- Report security problems privately, as [SECURITY.md](SECURITY.md) says
- Be respectful and constructive
- Follow the [Code of Conduct](CODE_OF_CONDUCT.md)

## 🏆 Recognition

Your commits stay under your name, and release notes mention what you contributed.

## ❓ Questions?

Not sure where to start? Open an issue with the `question` label.

Thank you for contributing to Locivox! 🎤✨
