"""Hindi and Marathi in Latin letters, with English words spelled as English."""

import numpy as np
import pytest

from src.dictation.catalog import LANGUAGES, resolve
from src.dictation.latin import distances, encode, heard, in_latin, initials, spell, tidy


@pytest.mark.parametrize(
    "language, written, expected",
    [
        # What the Marathi model wrote for real dictations.
        (
            "mr",
            "व्हेट दो यू मीं बाय मला काहीतरी सांगायचंय",
            "what do you mean by mala kahitari sangaychay",
        ),
        ("mr", "एंड थेन स्टार्टिंग तो स्पेक", "and then starting to speak"),
        ("mr", "लॅपटॉप स्लो झालाय रिस्टार्ट करून बघ", "laptop slow jhalay restart karun bagh"),
        ("hi", "कल मीटिंग है", "kal meeting hai"),
        ("hi", "क्या तुम मुझे वो डॉक्यूमेंट भेज सकते हो", "kya tum mujhe wo document bhej sakte ho"),
        # English that the model spelled letter by letter: "have always been in the same".
        ("hi", "हवे अल्वएसे बेन इन थे समे", "have always been in the same"),
    ],
)
def test_mixed_speech(language, written, expected):
    assert in_latin(written, language) == expected


def test_words_that_exist_in_both_languages_follow_their_neighbours():
    assert in_latin("मला वाटतं तो घरी आला", "mr").split()[2] == "to"
    assert in_latin("आई घरी आहे", "mr").split()[0] == "aai"  # mother
    assert in_latin("आई थिंक सो", "hi") == "I think so"
    assert in_latin("मेरी आई कहाँ है", "hi").split()[1] != "I"


@pytest.mark.parametrize(
    "sentence",
    [
        "मला भूक लागली आहे काहीतरी खायला दे",
        "त्याने मला सांगितलं की तो येणार नाही",
        "जेवण झालं का तुझं",
        "पण ती मुलगी कोण होती रे",
    ],
)
def test_everyday_marathi_is_not_mistaken_for_english(sentence):
    # Words read as Marathi are spelled one at a time, whatever is around them.
    from src.dictation.latin import choose

    assert not any(option.foreign for option in choose(sentence.split(), "mr"))


def test_marathi_endings_stay_on_english_words():
    assert in_latin("मला ऑफिसमध्ये मीटिंग आहे", "mr").split()[1] == "officemadhye"


def test_initials():
    assert initials("जीपीएस") == "GPS"
    assert initials("पीडीएफ") == "PDF"
    assert initials("आई") == ""
    assert initials("बीबी") == ""  # two letters are too often a word: this is "wife"


def test_the_rest_of_the_text_is_untouched():
    assert in_latin("Please send it by 5 pm.", "hi") == "Please send it by 5 pm."
    assert in_latin("Client को १२ बजे call करना है।", "hi") == "Client ko 12 baje call karna hai."
    assert in_latin("", "mr") == ""


@pytest.mark.parametrize(
    "language, word, latin",
    [
        ("mr", "करणार", "karnar"),
        ("mr", "सांगायचंय", "sangaychay"),
        ("mr", "ज्ञान", "dnyan"),
        ("hi", "ज्ञान", "gyan"),
        ("hi", "मित्र", "mitra"),
        ("hi", "लड़का", "ladka"),
        ("hi", "संबंध", "sambandh"),
    ],
)
def test_spelling_of_words_that_are_in_no_list(language, word, latin):
    assert spell(word, language) == latin


def test_nuktas_can_be_one_character_or_two():
    assert spell("\u095bरूर", "hi") == spell("\u091c\u093cरूर", "hi") == "zarur"


def test_closer_sounds_have_a_smaller_distance():
    codes, lengths = encode(["miTing", "miTin", "kampani", ""])
    far = distances(heard("मीटिंग"), codes, lengths)
    assert far[0] == 0
    assert np.all(np.diff(far[:3]) > 0)


def test_only_the_languages_written_in_latin_letters_are_changed():
    assert tidy("उम्म मीटिंग आहे", LANGUAGES[resolve("minglish")]) == "meeting ahe"
    assert tidy("मीटिंग आहे", LANGUAGES[resolve("marathi", "devanagari")]) == "मीटिंग आहे"
    assert LANGUAGES[resolve("marathi")].latin
    assert not LANGUAGES[resolve("english")].latin
