# Generator rolek neonowych – Po Godzinach

Odtworzony 17.12.2026 (cairo + OpenCV + ffmpeg, głos mc_speech przez sherpa-onnx<2).

## Instalacja
```
pip install --break-system-packages "sherpa-onnx<2" cairocffi opencv-python numpy
mkdir -p /home/claude/tts && cd /home/claude/tts
curl -sL https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/vits-piper-pl_PL-mc_speech-medium.tar.bz2 | tar xj
mkdir -p fonts && for w in Bold Black Regular; do curl -sfL -o fonts/Lato-$w.ttf https://raw.githubusercontent.com/google/fonts/main/ofl/lato/Lato-$w.ttf; done
```
(fonts/ obok render.py)

## Użycie
```
python3 render.py reels9 /ścieżka/wyjścia 55_za_cieplo_w_sypialni:instagram 55_za_cieplo_w_sypialni:tiktok
```
Max 2 procesy równolegle (2 rdzenie). Moduł reelsN.py: TH (7 par kolorów na scenę), REELS (sceny: (tekst mówiony, słowa napisu, indeksy podświetlenia, ikona, parametry)), CTA_IG, CTA_TT, oraz opisy ig/tt.
Ikony: question, sofa, calendar, cloud, list, timer, check, arrow, battery, phone, moon, clock, plans.
Parametry: lvl=[a,b] (bateria), run=1 (timer), check=1 (lista/kalendarz), cta=1 (ostatnia scena).
