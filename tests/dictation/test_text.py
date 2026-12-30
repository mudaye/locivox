import numpy as np
import pytest

from src.dictation.engines import hints, without_silent_numbers
from src.dictation.text import Vocabulary, clean, corrections, word_errors


@pytest.mark.parametrize(
    "heard, expected",
    [
        ("Um, we should go.", "We should go."),
        ("So, uh, call me", "So, call me"),
        ("I think, um.", "I think."),
        ("The the report is is ready", "The report is is ready"),
        ("I know that that is right", "I know that that is right"),
        ("It costs 1,00,000 or 10.5", "It costs 1,00,000 or 10.5"),
        ("hi there", "hi there"),
        ("जल्दी जल्दी आओ", "जल्दी जल्दी आओ"),
        ("उम्म, कल meeting है।", "कल meeting है।"),
        ("hello , world", "hello, world"),
        ("um", ""),
        ("", ""),
    ],
)
def test_clean(heard, expected):
    assert clean(heard) == expected


@pytest.fixture
def vocabulary(tmp_path):
    v = Vocabulary(tmp_path / "words.txt")
    v.add("coober netes", "Kubernetes")
    v.add("samir", "Sameer")
    v.add("पूणे", "पुणे")
    return v


@pytest.mark.parametrize(
    "heard, expected",
    [
        ("Deploy to Coober Netes, please", "Deploy to Kubernetes, please"),
        ('Ask "samir".', 'Ask "Sameer".'),
        ("samira called", "samira called"),
        ("मैं पूणे में हूँ", "मैं पुणे में हूँ"),
        ("the coober. Netes", "the coober. Netes"),
    ],
)
def test_vocabulary(vocabulary, heard, expected):
    assert vocabulary.apply(heard) == expected


def test_vocabulary_is_saved(vocabulary):
    assert Vocabulary(vocabulary.file).apply("samir") == "Sameer"


def test_missing_vocabulary_file(tmp_path):
    assert Vocabulary(tmp_path / "none.txt").apply("as it was") == "as it was"


def test_corrections():
    assert corrections("ask samir today.", "Ask Sameer today.") == [("samir", "Sameer")]
    assert corrections("use coober netes now", "use Kubernetes now") == [
        ("coober netes", "Kubernetes")
    ]
    assert corrections("same text", "same text") == []


def test_word_errors():
    assert word_errors("Kal subah meeting hai.", "kal subah meeting hai") == (0, 4)
    assert word_errors("one two three", "one too three four") == (2, 3)
    assert word_errors("कल मीटिंग है।", "कल मीटिंग है") == (0, 3)
    assert word_errors("one two", "") == (2, 2)


def test_names_are_matched_by_sound(tmp_path):
    v = Vocabulary(tmp_path / "words.txt")
    for heard in ("low C-box", "Losi Box", "Lossy Vox", "loci vox", "locivox"):
        assert v.apply(f"I use {heard}, daily.") == "I use Locivox, daily."
    v.add("shree nivas", "Srinivas")
    assert v.apply("ask Shri Nivas") == "ask Srinivas"


def test_common_words_are_never_matched_by_sound(tmp_path):
    v = Vocabulary(tmp_path / "words.txt")
    v.add("write", "Right")
    v.add("rider", "ride carefully")
    text = "ride on the right box, the box office, or lose a box"
    assert v.apply(text) == text


def test_impossible_devanagari_is_repaired():
    assert clean("आाना") == "आना" and clean("अाना") == "आना"
    assert clean("मैं और मेरी तन्हाई को कौआ अॅप") == "मैं और मेरी तन्हाई को कौआ अॅप"


def test_impossible_letters_are_repaired_in_the_other_scripts():
    assert clean("\u0a95\u0abe\u0abe\u0aae") == "\u0a95\u0abe\u0aae"  # a second "aa" in "કામ"
    assert clean("\u0c95\u0ccd\u0ccd\u0caf\u0cbe") == "\u0c95\u0ccd\u0caf\u0cbe"
    assert (
        clean("\u0c16\u0c48\u0c26\u0c40\u0c15\u0c3f\u0c40")
        == "\u0c16\u0c48\u0c26\u0c40\u0c15\u0c3f"
    )
    assert (
        clean("\u0d15\u0d4d\u0d32\u0d3e\u0d38\u0d4d\u0d3f\u0d7d")
        == "\u0d15\u0d4d\u0d32\u0d3e\u0d38\u0d3f\u0d7d"
    )  # "ക്ലാസിൽ"
    assert clean("ਸ਼ਹਿਰ ਵਿੱਚ") == "ਸ਼ਹਿਰ ਵਿੱਚ" and clean("ବଡ଼ ଯାଏ") == "ବଡ଼ ଯାଏ"
    # Tamil "o" may be stored as one sign or two. Both are valid.
    assert clean("\u0baa\u0bc7\u0bbe") == clean("\u0baa\u0bcb") == "\u0baa\u0bcb"


def test_my_names(tmp_path):
    v = Vocabulary(tmp_path / "words.txt", tmp_path / "names.txt")
    v.set_my_names(["Rohan  Deshpande", "", "Meera"])
    v = Vocabulary(tmp_path / "words.txt", tmp_path / "names.txt")
    assert v.names == ["Locivox", "Rohan Deshpande", "Meera"]
    assert v.apply("I am Rohun Desh Pandey.") == "I am Rohan Deshpande."
    assert v.apply("Rohan Deshmukh met Rohit Deshpande.") == "Rohan Deshmukh met Rohit Deshpande."
    # Too short to be told apart by sound from ordinary words.
    assert v.apply("a mere mirror") == "a mere mirror"


def test_listed_names_that_differ_only_in_vowels_stay_apart(tmp_path):
    v = Vocabulary(tmp_path / "words.txt", tmp_path / "names.txt")
    v.set_my_names(["Samir Kulkarni", "Samar Kulkarni"])
    assert v.apply("Samir Kulkarni and Samar Kulkarni") == "Samir Kulkarni and Samar Kulkarni"


def test_hints_skip_what_the_model_cannot_spell():
    assert hints(["Rohan Deshpande", "Jean-Luc", "Zoë", "समीर", "Q8", "Al"]) == (
        "Rohan Deshpande/Rohan/Deshpande/Jean Luc/Jean/Luc/Zoe"
    )


def test_split_tamil_and_kannada_endings_are_joined():
    assert clean("ஸ்டேஷன் க்கு போ") == "ஸ்டேஷன்க்கு போ"
    assert clean("நான் வரல") == "நான் வரல"
    assert clean("ஆஓட்டோ") == "ஆட்டோ"


def test_numbers_written_during_silence_are_dropped():
    speech = np.full(16000, 0.2, np.float32)
    audio = np.concatenate([np.zeros(8000, np.float32), speech])
    # The last digit of the invented "१२" is close to the first word.
    heard = without_silent_numbers([" १", "२", " सर्व", " ५"], [0.0, 0.44, 0.6, 1.0], audio)
    assert heard == "सर्व ५"
    assert without_silent_numbers([" सर्व"], [0.6], audio, "सर्व") == "सर्व"
    assert without_silent_numbers([" १"], [], audio, " १ सर्व") == " १ सर्व"
