"""Hindi and Marathi in Latin letters, with English words spelled as English."""

import numpy as np
import pytest

from src.dictation.catalog import LANGUAGES, resolve
from src.dictation.latin import (
    distances,
    encode,
    heard,
    in_latin,
    initials,
    mostly_english,
    native,
    spell,
    tidy,
)
from src.dictation.text import clean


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
        (
            "mr",
            "उद्या ऑफिसमध्ये मीटिंग आहे प्लीज सगळ्यांना सांग",
            "udya officemadhye meeting ahe please sagalyanna sang",
        ),
        ("hi", "कल मीटिंग है", "kal meeting hai"),
        (
            "hi",
            "कल ऑफिस मे मीटिंग है प्लीज सबको बता दो",
            "kal office mein meeting hai please sabko bata do",
        ),
        (
            "hi",
            "क्या तुम मुझे वो डॉक्यूमेंट भेज सकते हो",
            "kya tum mujhe wo document bhej sakte ho",
        ),
        # English that the model spelled letter by letter: "have always been in the same".
        ("hi", "हवे अल्वएसे बेन इन थे समे", "have always been in the same"),
    ],
)
def test_mixed_speech(language, written, expected):
    assert in_latin(written, language) == expected


@pytest.mark.parametrize(
    "language, written, expected",
    [
        (
            "gu",
            "કાલે ઓફિસમાં મીટિંગ છે પ્લીઝ બધાને કહી દેજો",
            "kale officema meeting chhe please badhane kahi dejo",
        ),
        ("gu", "તમે મારો મેસેજ જોયો", "tame maro message joyo"),
        ("kn", "ನಾಳೆ ಆಫೀಸಲ್ಲಿ ಮೀಟಿಂಗ್ ಇದೆ", "naale officealli meeting ide"),
        ("kn", "ನನ್ನ ಮೊಬೈಲನ್ನು ನೋಡಿ", "nanna mobileannu nodi"),
        ("ta", "நாளைக்கு ஆபீஸ்ல மீட்டிங் இருக்கு", "naalaikku officela meeting irukku"),
        ("gu", "એ ઘરે ગયો", "e ghare gayo"),
        ("gu", "એ છે મારો દ્વારકાધીશ", "e chhe maro dwarkadhish"),
        ("kn", "ಸಾರಿಗೆ", "saarige"),
        ("kn", "ನಾಳೆ ಮೀಟಿಂಗ್ ಬರ್ತಾ ಇದ್ಯಾ", "naale meeting barta idya"),
        ("ta", "சாமியே டீ குடிச்சியா", "saamiye tea kudicchiya"),
        # As the Tamil model spelled them for a real speaker.
        ("ta", "நாளைக்கு ஆஃபிஸ் ல மேட்டிங் இருக்கு", "naalaikku officela meeting irukku"),
        ("ta", "கொஞ்சம் லேத்த் ஆகும்", "konjam late aagum"),
        ("ta", "அந்த பைலேல அனுப்பாங்க பிளியாஸ்", "antha filela anuppanga please"),
        ("ta", "ஸ்டேஷன் க்கு ஆஓட்டோ எவ்வளவு ஆகும்", "stationukku auto evvalavu aagum"),
        ("gu", "આ ફાઇલ મને ઈમેલ કરો પ્લીઝ", "aa file mane email karo please"),
        ("kn", "ಈ ಫೈಲ್ ನನಗೆ ಇಮೇಲ್ ಮಾಡಿ ಪ್ಲೀಸ್", "ee file nanage email maadi please"),
        ("ta", "டாக்டர் வந்து பஸ் டைம் சொன்னாங்க", "doctor vanthu bus time sonnanga"),
    ],
)
def test_other_scripts(language, written, expected):
    assert in_latin(clean(written), language) == expected


@pytest.mark.parametrize(
    "language, word, latin",
    [
        ("gu", "આવજો", "aavjo"),
        ("gu", "હતું", "hatu"),
        ("kn", "ಹೇಗಿದ್ದೀರಾ", "hegiddira"),
        ("kn", "ಸಂಸ್ಥೆ", "samsthe"),
        ("kn", "ಸ್ವಲ್ಪ", "swalpa"),
        ("kn", "ತತ್ವ", "tatva"),
        # One Tamil letter is K, G or part of NG, and so on for the others.
        ("ta", "வாங்க", "vaanga"),
        ("ta", "அவர்கள்", "avargal"),
        ("ta", "பார்க்கலாம்", "paarkkalam"),
        ("ta", "போய்", "poi"),
    ],
)
def test_spelling_in_other_scripts(language, word, latin):
    assert spell(word, language) == latin


@pytest.mark.parametrize(
    "language, written, expected",
    [
        ("te", "ఈ ఫైల్ నాకు ఈమెయిల్ చెయ్యి ప్లీజ్", "ee file naaku email cheyyi please"),
        ("te", "నేను రేపు ఆఫీస్కి వస్తాను", "nenu repu officeki vastanu"),
        ("te", "అడి బయట విద్య", "adi bayata vidya"),  # not "the but with"
        ("ml", "ഈ ഫയൽ എനിക്ക് ഇമെയിൽ ചെയ്യൂ പ്ലീസ്", "ee file enikku email cheyyu please"),
        ("ml", "ഞാൻ നാളെ ഉൾപ്പെടുത്തി", "njan naale ulppeduthi"),
        ("pa", "ਇਹ ਫਾਈਲ ਮੈਨੂੰ ਈਮੇਲ ਕਰ ਦਿਓ ਪਲੀਜ਼", "eh file mainu email kar dio please"),
        ("pa", "ਤੁਸੀਂ ਕਿਵੇਂ ਹੋ", "tusi kiven ho"),
        ("kok", "मिटींग केन्ना आसा सांग", "meeting kenna asa sang"),
        ("ne", "तपाईँलाई कस्तो छ", "tapailai kasto cha"),
        ("or", "ମିଟିଂ କେତେବେଳେ ଅଛି", "meeting ketebele achhi"),
        ("as", "আপুনি কেনে আছে", "apuni kene ase"),
        ("mai", "अहाँ केहन छी", "ahaan kehan chhi"),
        ("sa", "मम नाम रामः", "mama nama ramah"),
        ("hi", "कल मीटिंग है", "kal meeting hai"),
    ],
)
def test_later_languages(language, written, expected):
    assert in_latin(clean(written), language) == expected


def test_a_language_without_word_lists_can_still_be_searched_for_commands():
    assert in_latin("स्विच टू तमिल", "sd").startswith("switch to")


def test_every_language_with_latin_letters_has_its_word_lists():
    for language in LANGUAGES.values():
        if language.latin:
            assert native(language.code).everyday


def test_languages_can_be_written_in_their_own_script():
    for language, text in (
        ("gujarati", "મીટિંગ છે"),
        ("kannada", "ಮೀಟಿಂಗ್ ಇದೆ"),
        ("tamil", "மீட்டிங் இருக்கு"),
    ):
        assert tidy(text, LANGUAGES[resolve(language, "devanagari")]) == text
        assert tidy(text, LANGUAGES[resolve(language)]).startswith("meeting ")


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


def test_mostly_english():
    assert mostly_english("लुकिंग ऐट द टू चाइल्ड व्हाट आई कैन", "hi")
    assert not mostly_english("मेल अकाउंट सेटअप डायलॉग बॉक्स प्रदर्शित होता है", "hi")
    assert not mostly_english("कल मीटिंग है तो मैं ऑफिस जाऊंगा", "hi")
    assert not mostly_english("ओके थैंक यू", "hi")  # too short to tell
    assert not mostly_english("", "mr")
    assert mostly_english("ವಿ ಕ್ಯಾನ್ ಸೀ ಪೀಪಲ್ ಸ್ಟ್ಯಾಂಡಿಂಗ್ ನಿಯರ್ ದ ಬಸ್", "kn")
    assert not mostly_english("ನಾಳೆ ಮೀಟಿಂಗ್ ಇದೆ ಆಫೀಸಿಗೆ ಬನ್ನಿ", "kn")


def test_common_hindi_spellings():
    written = "वो आए तो उसे कहना कि छेनू आया था"
    assert in_latin(written, "hi") == "wo aaye to use kehna ki chhenu aaya tha"
    assert in_latin("पहले रहना कहा जगह सहयोग", "hi") == "pehle rehna kaha jagah sahyog"


def test_joined_english_words_are_split():
    written = "बिंजवॉचिंग झालं असेल तर उठा आणि नाश्ता करा"
    assert in_latin(written, "mr") == "binge watching zala asel tar utha ani nashta kara"
    assert " " not in in_latin("त्याचप्रमाणे", "mr")  # a long Marathi word stays whole


def test_marathi_endings_keep_their_vowel():
    assert spell("घोड्यावरून", "mr") == "ghodyavarun"
    assert spell("पत्रांवरून", "mr") == "patranvarun"
    assert spell("माझ्याकडे", "mr") == "majhyakade"


@pytest.mark.parametrize(
    "text, expected",
    [
        ("So much scratched up.", "so much scratched up."),
        ("Peace, of", "peace, of"),
        ("I'm here", "I'm here"),
        ("Monday it is", "Monday it is"),
        ("Palindrome is", "Palindrome is"),
        ("AI and", "AI and"),
        ("Hindi is", "Hindi is"),
        ("Forest told me", "Forest told me"),  # someone's own name for a person
        ("", ""),
    ],
)
def test_a_sentence_goes_on_without_a_capital(text, expected):
    from src.dictation.latin import go_on

    assert go_on(text, ["Forest Gupta"]) == expected


def test_signs_are_never_doubled():
    from src.dictation.latin import mend

    assert mend("स्पिंंगस") == "स्पिंगस"
    assert mend("শ্রেষ্্ট") == "শ্রেষ্ট" and mend("नमस्ते") == "नमस्ते"


def test_sanskrit_has_one_om_and_no_vedic_marks():
    own, latin = LANGUAGES["sanskrit"], LANGUAGES["sanskrit-latin"]
    heard = "ओम् सह॑ नो व॒क्र हरिः ओं। ओ३म्"
    assert tidy(heard, own) == "ॐ सह नो वक्र हरिः ॐ। ॐ"
    assert tidy(heard, latin) == "om saha no vakra harih om. om"
    # Om is a name in Hindi, and Sindhi uses one of the marks as part of a letter.
    assert tidy("ओम प्रकाश", LANGUAGES["hindi"]) == "ओम प्रकाश"
    assert tidy("ॐ नमः", LANGUAGES["hindi-latin"]).startswith("om ")
    assert tidy("ज॒", LANGUAGES["sindhi"]) == "ज॒"


@pytest.mark.parametrize("word", ["ಕಾನ್ಫುಗರಬಲ್", "ಕಾನ್ಫೈಗರಬಲ್", "ಕಾನ್ಸಿಗರೆಬಲ್", "ಕಾನ್ಫಿಗರೇಬಲ್"])
def test_software_words_are_found_however_they_were_heard(word):
    assert in_latin(f"ಇದು {word} ಹೆಂಗ್ ಮಾಡ್ಬೋದು", "kn") == "idu configurable heng maadbodu"


def test_more_software_words():
    assert "overwrite" in in_latin("ये ओवरराइट हो गया", "hi")
    assert "logout" in in_latin("हे लॉगआउट करा", "mr")
    assert "function" in in_latin("આ ફંક્શન કરો", "gu")
    assert "fridge" in in_latin("ये फ्रिज है", "hi")
    assert in_latin("ಅದು ತ್ರಿ ಮಾಡಿದೀನಿ", "kn") == "adu try maadidini"
    assert "three" in in_latin("ಅದು ತ್ರೀ ಡೇಸ್ ಆಯ್ತು", "kn")
    assert "overwrite" in in_latin("ರೆಕಾರ್ಡಿಂಗ್ ಓವರ್ ರೈಟ್ ಆಗಿದೆ", "kn")
    assert "over right now" in in_latin("मीटिंग ओवर राइट नाउ", "hi")
