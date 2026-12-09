# Third-party notices

Eumolpus's own code is under the MIT License ([LICENSE](LICENSE)). It uses the software below,
which keeps its own license. Full license texts are in [licenses/](licenses/); the Docker image
also has every Python package's license in its `site-packages/*.dist-info` folder, every Debian
package's license in `/usr/share/doc/<package>/copyright`, and the Studio front end's bundled
packages in `eumolpus/server/static/THIRD_PARTY_LICENSES.md`.

## In this repository

| Component | License | Where |
|---|---|---|
| [Geist and Geist Mono](https://github.com/vercel/geist-font) fonts, © 2024 The Geist Project Authors | SIL Open Font License 1.1 | `studio/src/fonts/`, text in [studio/src/fonts/OFL.txt](studio/src/fonts/OFL.txt) (in the image: `/app/licenses/OFL-1.1-Geist.txt`) |

Everything else in this repository is Eumolpus's own work under the MIT License, including the
icon, the screenshots and the example lesson.

## In the Docker image (`ghcr.io/nilsdotexe/eumolpus`)

Eumolpus's own source code is under the MIT License and is included in this repository and in the
image. At runtime, Eumolpus's Python process imports `kokoro` → `misaki` → `phonemizer-fork`
(GPL-3.0-or-later) and `espeakng-loader` (`libespeak-ng`, GPL-3.0-or-later); because MIT and
Apache-2.0 are GPL-3.0-compatible, the combined Python runtime distributed in the Docker image is
subject to the GPL-3.0-or-later as a whole, while Eumolpus's standalone source code remains
available under the MIT License. Separate programs in the image (such as FFmpeg and Chromium) are
executed as separate processes and remain separate works under their own licenses.

### Copyleft components (GPL, LGPL, MPL)

| Component | Version | License | Source code |
|---|---|---|---|
| [eSpeak NG](https://github.com/espeak-ng/espeak-ng) (`libespeak-ng` and its data, shipped inside the `espeakng-loader` wheel) | 1.52.0 | GPL-3.0-or-later | <https://github.com/espeak-ng/espeak-ng/tree/1.52.0>, built by <https://github.com/thewh1teagle/espeakng-loader> (v0.2.4) |
| [phonemizer-fork](https://pypi.org/project/phonemizer-fork/) | 3.3.2 | GPL-3.0-or-later | Python source is in the image; also <https://pypi.org/project/phonemizer-fork/3.3.2/#files> |
| [FFmpeg](https://ffmpeg.org) (Debian package `ffmpeg`) | Debian 12 "bookworm" | GPL-2.0-or-later (Debian builds it with GPL parts such as x264) | `apt-get source ffmpeg` on Debian 12, or <https://snapshot.debian.org/package/ffmpeg/> |
| [libsndfile](https://github.com/libsndfile/libsndfile) (bundled inside the `soundfile` Python wheel) | see `/app/licenses/packages.txt` | LGPL-2.1-or-later | <https://github.com/libsndfile/libsndfile>, packaged by <https://github.com/bastibe/python-soundfile> |
| [num2words](https://github.com/savoirfairelinux/num2words) | 0.5.14 | LGPL-2.1-or-later | Python source is in the image; also <https://pypi.org/project/num2words/0.5.14/#files> |
| [certifi](https://github.com/certifi/python-certifi), [tqdm](https://github.com/tqdm/tqdm) | see `/app/licenses/packages.txt` | MPL-2.0 (tqdm: MPL-2.0 and MIT) | Python source is in the image; also <https://pypi.org/project/certifi/> and <https://pypi.org/project/tqdm/> |
| Debian 12 base system and packages (from the `python:3.12-slim-bookworm` image) | Debian 12 | various, mostly GPL/LGPL | <https://sources.debian.org>, <https://snapshot.debian.org> |

Full license texts are in [licenses/](licenses/) (`GPL-3.0.txt`, `GPL-2.0.txt`, `LGPL-2.1.txt`,
`MPL-2.0.txt`, `Apache-2.0.txt`) and in the image at `/app/licenses/` and `/usr/share/common-licenses/`.

**Corresponding Source access (GPL-3.0 § 6(d) & GPL-2.0 § 3(b)).** Every published image records
the exact Debian and Python package versions baked into it at `/app/licenses/packages.txt`
(`dpkg-query -W` and `pip freeze`), matching the upstream source links above (including
`snapshot.debian.org` for exact Debian source packages) and the Python sources shipped inside the
image. In addition, for at least three years after the last image was published, anyone who has a
copy of the image can request the complete corresponding source code of the GPL and LGPL components
in it, for no more than the cost of providing it, by opening an issue at
<https://github.com/nilsDOTexe/traings-video-creation/issues>.

Eumolpus calls FFmpeg as a separate program and uses eSpeak NG through Kokoro's text-to-phoneme
library (misaki) only as a fallback for words that are not in its dictionary.

### Voice model and other components

| Component | License |
|---|---|
| [Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M) model and voices, by hexgrad | Apache-2.0 ([text](licenses/Apache-2.0.txt)) |
| [kokoro](https://github.com/hexgrad/kokoro), [misaki](https://github.com/hexgrad/misaki) | Apache-2.0 |
| [PyTorch](https://pytorch.org) (CPU build) | BSD-3-Clause |
| [Transformers](https://github.com/huggingface/transformers), [huggingface_hub](https://github.com/huggingface/huggingface_hub) | Apache-2.0 |
| [spaCy](https://spacy.io) and the `en_core_web_sm` model | MIT |
| [Playwright](https://playwright.dev) | Apache-2.0 |
| [latex2mathml](https://github.com/roniemartinez/latex2mathml) | MIT |
| Chromium headless shell (installed by Playwright) | BSD-3-Clause and others (Chromium's `about:credits` lists them all) |
| [FastAPI](https://fastapi.tiangolo.com), [Starlette](https://www.starlette.io), [Uvicorn](https://www.uvicorn.org), [NumPy](https://numpy.org) | MIT / BSD-3-Clause |
| [React](https://react.dev), react-dom, scheduler (bundled into Studio) | MIT |
| DejaVu, Liberation, Noto and Noto Color Emoji fonts (Debian packages) | Bitstream Vera / SIL OFL 1.1 / Apache-2.0 |
| Carlito and Caladea fonts, with the same widths as Calibri and Cambria (Debian packages `fonts-crosextra-carlito`, `fonts-crosextra-caladea`) | SIL OFL 1.1 / Apache-2.0 |
| Latin Modern fonts incl. Latin Modern Math, for formulas (Debian package `fonts-lmodern`) | GUST Font License |

## Video formats

Rendered videos use H.264 video and AAC audio, encoded by FFmpeg. These formats are covered by
patents in some countries. Eumolpus grants no patent license for them; if you distribute videos
commercially, check whether a license from the patent pools applies to you.

## Trademarks

Microsoft, Microsoft 365, Copilot, PowerPoint and Windows are trademarks of the Microsoft group of
companies. Docker is a trademark of Docker, Inc. Other names are trademarks of their owners.
Eumolpus is an independent project and is not affiliated with, sponsored by or endorsed by any of
them. They are named only to describe compatibility.
