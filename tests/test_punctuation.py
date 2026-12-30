import pytest

from src.punctuation import improve_punctuation


@pytest.mark.parametrize(
    "text, expected",
    [
        ("hi there", "hi there"),
        ("nahi hai", "nahi hai"),
        ("i think i can", "I think I can"),
        ("so i'm here", "so I'm here"),
        ("1,2,3", "1, 2, 3"),
        ("it costs 1,00,000 or 10,000", "it costs 1,00,000 or 10,000"),
    ],
)
def test_improve_punctuation(text, expected):
    assert improve_punctuation(text) == expected
