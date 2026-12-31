# tinyasr against Locivox's models

An evaluation run on 2026-12-31. It changes nothing in the app and is not meant to be merged.
tinyasr: https://github.com/dkaraush/tinyasr, commit c2e03f2, Apache-2.0 (model files included).

## Setup
- 2 cores (`taskset -c 0,1`), one engine at a time, on a Sapphire-Rapids-class server with AVX-512 and VNNI
  hidden by `mask.c` (CPUID faulting), so both sides run their AVX2 paths. The i5-7200U will be slower.
- tinyasr: `cargo build --release --features c-api`, the static library relinked as a shared one, 2 threads, beam 4.
- Scripts expect the work folder `/tmp/w` (scripts in `/tmp/w/s`, models in `/tmp/w/m` and `/tmp/w/t`,
  datasets in `/tmp/w/d`) and this repository at `/home/user/locivox`. No audio is committed.

## Recordings
| Set | Source | Clips |
| --- | --- | --- |
| Hindi, Marathi everyday | IndicVoices validation, non-read | 100 each |
| Hindi, Marathi read | FLEURS dev | 60 each |
| English read, Indian accent | WillHeld/india_accent_cv | 100 |
| English lectures, Indian | skbose/indian-english-nptel-test | 100 |
| Hindi-English mixed | MUCS-Hinglish, from addyo07/noisy-hinglish-asr | 100 |

## Words wrong, %
Hindi, Marathi and mixed: both sides and the reference are passed through Locivox's Latin-letter step, so
that writing an English word in Latin letters is not counted as a mistake.

| Set | Locivox today | tinyasr, file | tinyasr, streaming | tinyasr, file + 0.5 s silence first |
| --- | --- | --- | --- | --- |
| Hindi everyday | 13.5 | 17.8 | 16.8 | 17.7 |
| Hindi read | 8.2 | 7.9 | 7.8 | 7.8 |
| Marathi everyday | 13.7 | 19.0 | 19.1 | 17.9 |
| Marathi read | 16.4 | 17.8 | 16.0 | 16.5 |
| Hinglish | 31.7 | 22.8 | 19.6 | 27.3 |
| English read | 8.8 (large Parakeet 5.2) | 11.4 | 11.0 | 11.6 |
| English lectures | 25.0 (large 25.1) | 26.7 | see lead.py | 28.2 |

In the app's Hindi and Marathi own-script modes, tinyasr writes many English words in Latin letters and
numbers as digits. References do neither, which raises its raw error (Hindi 21.1, Marathi 25.8).
Numbers as digits still count against tinyasr above.

Other English models, read / lectures: en-es-it-pt 12.0 / 30.0, en-fa 14.0 / 35.4.
Hinglish with tinyasr beam 1: 19.8 (file), 23.2 (file + silence).

## Speed and memory, AVX2, 2 cores
| | Seconds per 10 s of speech | Peak memory added |
| --- | --- | --- |
| Parakeet small | 0.6 | 321 MB |
| Large Parakeet | 1.9 | 930 MB |
| IndicConformer Hindi / Marathi | 0.8 to 1.1 | 375 MB |
| Hinglish (Hindi + Parakeet small) | 0.9 to 1.2 | 662 MB |
| tinyasr, file, beam 4 | 0.3 to 0.7 | 312 MB peak, 73 MB after loading |
| tinyasr, file, beam 1 | 0.3 to 0.5 | |

## Wait after the last word, seconds (median of 20 clips of about 7 s; one long clip)
| | Locivox today | tinyasr streaming | tinyasr streaming, low_cpu |
| --- | --- | --- | --- |
| English | 0.43; 46 s clip 2.7 | 0.25; 0.18 | 0.18; 0.11 |
| Hindi | 0.45; 51 s clip 4.7 | 0.37; 1.50 | 0.41; 0.97 |
| Marathi | 0.53 | 0.55; 0.77 (64 s clip) | 0.48 |

Streaming keeps the two cores busy while you speak: 43 to 53% of real time, 21 to 34% with low_cpu.
These waits leave out the app's own 0.35 s of listening for a late last word.

## Dropped speech
tinyasr sometimes writes nothing, or much less than was said. File mode, clips under 60% of the reference's
words: Hindi everyday 5 of 100 (2 empty), mixed 11 of 100 (7 empty). Streaming: 4 and 6. Locivox today: 0 on
Hindi everyday, 10 on mixed. Raising the volume made no difference.

## Limits
- tinyasr's models were trained mostly on CC-licensed YouTube audio. MUCS comes from Spoken Tutorial videos,
  which may be on YouTube, so the Hinglish result may flatter tinyasr. Check it on your own speech.
- The makers of the IndicConformer models also use IndicVoices, which may flatter Locivox there.
- No Marathi-English recordings, no noise test, nothing run on the laptop or on Windows.
