# Word lists for writing Indian languages in Latin letters

Made by `tools/build_latin_data.py`, and used by `src/dictation/latin.py`.

**These files are not covered by Locivox's MIT licence**, except `everyday-hi.txt` and
`everyday-mr.txt`, which were written for Locivox. They are counts and spellings taken from the sources below, filtered and
combined.

| File | Holds | Made from | Licence |
| --- | --- | --- | --- |
| `hi.tsv.gz`, `mr.tsv.gz`, `gu.tsv.gz`, `kn.tsv.gz`, `ta.tsv.gz`, `bn.tsv.gz`, `te.tsv.gz`, `ml.tsv.gz`, `pa.tsv.gz` | Hindi, Marathi, Gujarati, Kannada, Tamil, Bengali, Telugu, Malayalam and Punjabi words, how people type them in Latin letters, and how often they occur | [Dakshina](https://github.com/google-research-datasets/dakshina) by Google Research | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/), which also applies to these files |
| `kok.tsv.gz`, `ne.tsv.gz`, `or.tsv.gz`, `as.tsv.gz`, `mai.tsv.gz`, `sa.tsv.gz` | The same for Konkani, Nepali, Odia, Assamese, Maithili and Sanskrit | How people type them: [Aksharantar](https://huggingface.co/datasets/ai4bharat/Aksharantar) by AI4Bharat | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) for the part made by hand, [CC0](https://creativecommons.org/publicdomain/zero/1.0/) for the rest |
| | | How often they occur: [Wikipedia](https://huggingface.co/datasets/wikimedia/wikipedia), November 2023, by its contributors | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/), which also applies to these files |
| The other `everyday-*.txt` | Common words in speech, and how to type some of them | Written for Locivox, with the most frequent words in the transcripts of [IndicVoices](https://huggingface.co/datasets/ai4bharat/IndicVoices) by AI4Bharat | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `english.npz` | How often English words and pairs of words occur | [SODA](https://huggingface.co/datasets/allenai/soda) by the Allen Institute for AI | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| | | [FineWeb](https://huggingface.co/datasets/HuggingFaceFW/fineweb) by Hugging Face | [ODC-By 1.0](https://opendatacommons.org/licenses/by/1-0/) |
| | How English words are pronounced | [CMUdict](https://github.com/cmusphinx/cmudict) by Carnegie Mellon University | BSD 2-Clause, below |

The `everyday-*.txt` files can be edited by hand. Add a word there if it keeps
turning into an English one.

## CMUdict

Copyright (C) 1993-2015 Carnegie Mellon University. All rights reserved.

Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions
are met:

1. Redistributions of source code must retain the above copyright
   notice, this list of conditions and the following disclaimer.
   The contents of this file are deemed to be source code.

2. Redistributions in binary form must reproduce the above copyright
   notice, this list of conditions and the following disclaimer in
   the documentation and/or other materials provided with the
   distribution.

This work was supported in part by funding from the Defense Advanced
Research Projects Agency, the Office of Naval Research and the National
Science Foundation of the United States of America, and by member
companies of the Carnegie Mellon Sphinx Speech Consortium. We acknowledge
the contributions of many volunteers to the expansion and improvement of
this dictionary.

THIS SOFTWARE IS PROVIDED BY CARNEGIE MELLON UNIVERSITY ``AS IS'' AND
ANY EXPRESSED OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO,
THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR
PURPOSE ARE DISCLAIMED.  IN NO EVENT SHALL CARNEGIE MELLON UNIVERSITY
NOR ITS EMPLOYEES BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL,
SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT
LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE,
DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY
THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT
(INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
