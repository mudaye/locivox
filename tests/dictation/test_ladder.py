import json

import pytest

from src.dictation.catalog import (
    FIRST,
    LANGUAGES,
    MODELS,
    SPOKEN,
    has_scripts,
    label,
    ladder,
    resolve,
)
from src.dictation.hardware import Hardware
from src.dictation.ladder import DAY, Ladder, time_limit

LAPTOP = Hardware(cores=2, ram_mb=32000, cuda=False)
FAST = [(10.0, 1.0)] * 5
SLOW = [(10.0, 4.0)] * 5


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def make(tmp_path, clock):
    def build(hardware=LAPTOP, **options):
        return Ladder(tmp_path / "ladder.json", hardware, now=clock, **options)

    return build


def climb(steps, language, model):
    steps.choose(language, model)
    return steps


def test_catalogue_is_consistent():
    for language in LANGUAGES.values():
        assert all(m in MODELS for m in language.ladder)
        first = MODELS[language.ladder[0]]
        assert not first.gated and not first.needs_gpu
    assert resolve("hinglish", "devanagari") == "hinglish-devanagari"
    assert resolve("english", "devanagari") == "english"
    assert resolve("marathi") == "marathi-latin"
    assert resolve("marathi", "devanagari") == "marathi"
    assert all(s in LANGUAGES for s in SPOKEN)


@pytest.mark.parametrize(
    "language", [*FIRST[5:], "telugu", "malayalam", "punjabi", "konkani", "nepali", "sanskrit"]
)
def test_newer_languages_handle_english_unless_in_their_own_script(language):
    latin, own = LANGUAGES[resolve(language)], LANGUAGES[resolve(language, "devanagari")]
    assert latin.latin and not own.latin
    assert latin.ladder == (f"{own.ladder[0]}-english",)


def test_languages_without_latin_letters_or_with_a_borrowed_model():
    assert [name for name in SPOKEN if not has_scripts(name)] == [
        "english", "bodo", "manipuri", "sindhi", "santali", "dogri", "kashmiri",
    ]  # fmt: skip
    assert resolve("dogri") == "dogri" and label("dogri") == "Dogri (experimental)"
    urdu = LANGUAGES[resolve("urdu")]
    assert urdu.latin and urdu.code == "hi" and urdu.ladder == ("indic-hi-english",)
    assert LANGUAGES[resolve("urdu", "devanagari")].ladder == ("indic-ur",)


def test_starts_on_the_lightest_model(make):
    assert make().current("english").id == "parakeet-small"


def test_gpu_models_need_a_gpu(make):
    assert "whisper-turbo-gpu" not in [s.id for s in make().steps("english")]
    gpu = Hardware(8, 32000, True)
    assert "whisper-turbo-gpu" in [s.id for s in make(gpu).steps("english")]


def test_small_memory_keeps_only_the_first_step(make):
    tiny = Hardware(2, 800, False)
    assert [s.id for s in make(tiny).steps("english")] == ["parakeet-small"]


def test_moves_up_when_fast(make):
    steps = make()
    assert steps.judge("english", MODELS["parakeet"], FAST)
    assert steps.current("english").id == "parakeet"
    assert steps.current("hindi").id == "indic-hi"


def test_fast_but_less_accurate_stays(make):
    steps = make()
    assert not steps.judge("english", MODELS["parakeet"], FAST, (0.10, 0.12))
    assert steps.current("english").id == "parakeet-small"
    # Having failed, the test moves on to the step after it.
    assert steps.next_candidate("english").id == "whisper-turbo"


def test_equal_accuracy_is_not_an_upgrade(make):
    assert not make().judge("english", MODELS["parakeet"], FAST, (0.1, 0.1))


def test_accurate_but_slow_stays(make):
    steps = make()
    assert not steps.judge("english", MODELS["parakeet"], SLOW, (0.3, 0.1))


def test_no_timings_is_never_a_pass(make):
    assert not make().judge("english", MODELS["parakeet"], [])


def test_upgrade_needs_headroom(make):
    assert not make().judge("english", MODELS["parakeet"], [(10.0, 1.9)] * 5)


def test_rejected_models_are_retested_later(make, clock):
    steps = make()
    steps.judge("english", MODELS["parakeet"], SLOW)
    clock.now += 13 * DAY
    assert steps.next_candidate("english").id == "whisper-turbo"
    clock.now += 2 * DAY
    assert steps.next_candidate("english").id == "parakeet"


def test_big_or_gated_models_are_offered_not_fetched(make):
    steps = make()
    assert steps.next_candidate("hinglish") is None
    assert [s.id for s in steps.needs_install("hinglish")] == ["hinglish-apex", "flex"]


def test_installed_models_are_candidates_whatever_their_size(make):
    steps = make(installed=lambda spec: spec.id == "flex")
    assert steps.next_candidate("minglish").id == "flex"


def test_one_slow_answer_in_ten_is_allowed(make):
    steps = climb(make(), "english", "parakeet")
    for took in [1.0] * 9 + [5.0]:
        assert steps.record("english", 10, took) is None
    assert steps.record("english", 10, 5.0).id == "parakeet-small"


def test_does_not_judge_too_early(make):
    steps = climb(make(), "english", "parakeet")
    results = [steps.record("english", 5, 9.0) for _ in range(5)]
    assert results[:4] == [None] * 4 and results[4].id == "parakeet-small"
    assert steps.next_candidate("english").id == "whisper-turbo"


def test_first_step_never_steps_down(make):
    steps = make()
    assert [steps.record("english", 5, 9.0) for _ in range(12)] == [None] * 12


def test_stepping_down_skips_models_already_rejected(make):
    steps = make()
    steps.judge("english", MODELS["parakeet"], FAST, (0.1, 0.2))
    steps.judge("english", MODELS["whisper-turbo"], FAST, (0.1, 0.05))
    assert steps.step_down("english").id == "parakeet-small"


def test_long_speech_gets_proportionally_longer():
    assert time_limit(3, 2) == 2
    assert time_limit(10, 2) == 2
    assert time_limit(30, 2) == 6


def test_state_survives_a_restart(make):
    climb(make(), "english", "parakeet")
    assert make().current("english").id == "parakeet"


def test_new_hardware_or_limit_starts_again(make):
    climb(make(), "english", "parakeet")
    assert make(limit=1.0).current("english").id == "parakeet-small"
    assert make(Hardware(8, 64000, False)).current("english").id == "parakeet-small"


@pytest.mark.parametrize("content", ["", "{", "[]", "null", '{"hardware": 1}'])
def test_damaged_state_is_ignored(make, tmp_path, content):
    (tmp_path / "ladder.json").write_text(content)
    assert make().current("english").id == "parakeet-small"


def test_unknown_model_in_state_is_ignored(make, tmp_path):
    climb(make(), "english", "parakeet")
    file = tmp_path / "ladder.json"
    state = json.loads(file.read_text())
    state["current"]["english"] = "gone"
    file.write_text(json.dumps(state))
    assert make().current("english").id == "parakeet-small"


def test_choosing_a_model_for_the_wrong_language(make):
    with pytest.raises(ValueError):
        make().choose("english", "indic-hi")


def test_ladders_end_with_a_specialist_for_indian_languages():
    for language in ("hindi", "marathi", "hinglish", "minglish"):
        assert ladder(language)[-1].id == "flex"
