# NOTICE: Sources and third-party licenses

This repository is MIT-licensed (`LICENSE`). Parts taken from the projects below keep their own MIT licenses, and their copyright notices and permission text are reproduced here. The Korean version is [NOTICE.md](NOTICE.md).

## 1. stanpumpR (algorithm and API)

- Repository: https://github.com/StevenLShafer/stanpumpR (`DESCRIPTION`: `License: MIT + file LICENSE`)
- What was taken: `tci/tci_engine.py` ports stanpumpR's `R/tci.R` `tciRate()`, `R/tci-api.R` `tciApiCompute()`, and the API specification `docs/tci-api.md` v1.0 to Python. The safety rules that `tci/tci_as50.py` follows come from §7 of the same document. The newer models in `tci/tci_pk.py` (Eleveld propofol and remifentanil, Kim, Gepts, Eleveld 2025 remimazolam) and the drug-library values also come from stanpumpR.
- Original algorithm paper: Shafer SL, Gregg KM. Algorithms to rapidly achieve and maintain stable drug concentrations at the site of drug effect with a computer-controlled infusion pump. J Pharmacokinet Biopharm 1992;20:147-169 (PMID 1629794).
- License text (checked against the GitHub `LICENSE.md` on 2026-12-04):

```
MIT License

Copyright (c) 2019-2026 Steven L. Shafer and contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## 2. FauxTCI (validation fixtures and model port)

- Repository: https://github.com/StevenLShafer/FauxTCI (MIT)
- What was taken: `tci/fixtures/` `models.json`, `rate-cases.json` and `closed-loop.json` are FauxTCI `test/fixtures`, produced directly by stanpumpR. `tci/test_tci_engine.py` compares the Python port with these values. The license text is kept in `tci/fixtures/LICENSE-FauxTCI.txt`.

```
MIT License

Copyright (c) 2026 Steven L. Shafer

(The permission and disclaimer are the same standard MIT text as in section 1. Full text: tci/fixtures/LICENSE-FauxTCI.txt)
```

## 3. Asan Pump 2.1.5 (reference for screen layout and shortcuts)

- **Layout and operation were borrowed.** The status screen (`tci/status.html`) was built with reference to Asan Pump 2.1.5: per-pump Cp, Ce and target graphs plus a rate graph; a right-hand value panel (Target, Ce, Cp, Pump Rate, Inf.Rate, Elapsed Time, Total Dose, Ce_awake, Wake up); and a bottom shortcut toolbar (F2 drug information, F4 pump switch, F5 start, F6 pause, F7 stop, F8 release, Ctrl+E/P effect-site and plasma target, Ctrl+S syringe, Ctrl+B bolus, Ctrl+M Cp_max, Ctrl+W Ce_awake, F11 event, F12 record).
- **Not taken:** Asan Pump program code, graphics or icons, and settings files (`Setting/*.ini`). The screen was redrawn in HTML.
- **Model reference:** the Marsh (Diprifusor, ke0 0.26/min) and Schüttler 2020 remimazolam coefficient choices follow the formulas in Asan Pump 2.1.5's `1% LCT propofol.ini` and `Remimazolam.ini`. The coefficients are published values; their sources are in `tci/tci_pk.py` and `tci/README_TCI.md`. Basis for Asan Pump's model set: Yi 2019, Acta Anaesthesiol Scand (PMID 30690713).

## 4. Baxter Auto Syringe AS50 manuals

The communication protocol and alarm handling cite page numbers of the Programmer's Manual AS3AB3008, Operator's Manual 07-19-B3-430 and Service Manual AS3AB3001. The manuals themselves are Baxter Healthcare Corporation's copyright and are not covered by the MIT license, so they are not included in this repository. Only page numbers are cited.

## 5. TIVA PK Simulator v3.4 (simulator layout and Rate Solver)

- Repository: https://github.com/slrmwm/Anesthesia-PKPD-Common-drug (by the same author as this repository, Juseok Oh; its file header reads "Created with Perplexity Computer"). That repository has no license file; the author reuses the work here under MIT.
- **Followed:** the layout of `tci/pkpd.html` (drug tabs, dosing modes, model A/B overlay, BIS panel, Rate Solver, Combined view) and the three Rate Solver problems in `tci/tci_pkpd.py` (rate for a time point, largest loading dose without overshoot, stepped rate schedule).
- **Not taken:** that page's JavaScript engine, its BIS formulas (propofol Ce50 2.01, remimazolam Emax 56.7: not the source papers' values), Chart.js (CDN), and the "Created with Perplexity" inline-edit and screenshot scripts. Every simulator curve is calculated by `tci_pk.py`, `tci_engine.py` and `tci_pd.py`, and the page was drawn anew with no outside requests.
- Sources of the added model values and how far each was checked: [`docs/pkpd-model-verification.md`](docs/pkpd-model-verification.md) (Korean).

## Trademarks and affiliation

Baxter, Auto Syringe and AS50 are trademarks of their owners. This project is not affiliated with Baxter, the stanpumpR or FauxTCI authors, or the Asan Pump developers, and it has not received their endorsement.
