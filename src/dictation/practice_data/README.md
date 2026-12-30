# Phrases for practising a language

Used by `src/dictation/practice.py`. **The `.tsv` files are not covered by Locivox's MIT
licence.**

| What | From | Licence |
| --- | --- | --- |
| The phrases and their English translations | [Tatoeba](https://tatoeba.org) and its contributors, through [this selection](https://huggingface.co/datasets/mteb/tatoeba-bitext-mining) | [CC BY 2.0 FR](https://creativecommons.org/licenses/by/2.0/fr/) |
| Latin letters, sounds, notes and topics | Written for Locivox | As the phrases |

Full stops were added to Tamil phrases that had none.

`latin` follows how a word is said, so in Bengali it writes "sh" and "chh" where dictation writes
"s" and "ch", and in Tamil "dh" where dictation writes "th". `sounds` is what the voice is given, in the phonetic alphabet.

To add a phrase, check that the voice says it clearly: the speech model should recognise its words
from both speakers. Put faint noise around the audio first, because perfect silence before it makes
the Marathi and Tamil models leave out the first word.

## The voices

Not part of this repository. Locivox downloads
[bn_BD-google-medium](https://huggingface.co/rhasspy/piper-voices/tree/main/bn/bn_BD/google/medium)
from the Piper project. It was trained on
[OpenSLR 37](http://www.openslr.org/37/) by Google, licensed
[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/), and
[CMU Indic](http://festvox.org/cmu_indic/index.html) by Carnegie Mellon University, under its own
permissive licence.

[mr_IN-google-medium](https://huggingface.co/rhasspy/piper-voices/tree/main/mr/mr_IN/google/medium)
and [ta_IN-google-medium](https://huggingface.co/rhasspy/piper-voices/tree/main/ta/ta_IN/google/medium),
from the same project, were trained on [OpenSLR 64](https://openslr.org/64/) and
[OpenSLR 65](https://openslr.org/65/) by Google, both licensed CC BY-SA 4.0.
