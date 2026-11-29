# Testresultaten

De integratiesuite start Jesse met tijdelijke SQLite-opslag, gebruikt een echte lokale qwen2.5 0.5B Q4_K_M via llama.cpp en bestuurt de interface via Chromium. FFmpeg met libflite rendert echte WAV-audio. Voor de optionele beeldtest wordt een draaiende ComfyUI met SD 1.5 gebruikt.

Uitgevoerd op Linux x86-64, Python 3.12 en Chromium. Zes tests slaagden voor streaming chat, zichtbare cursor en documentdownload, WAV-download, bewaren en verwijderen van notities, verzoeken van vreemde origins en de centrale stop. Windows-specifieke werking is nog niet getest.

```sh
python -m pip install playwright
playwright install chromium
JESSE_TEST_LLAMA_PORT=18081 python -m unittest discover -s tests -p integration.py -v
JESSE_TEST_LLAMA_PORT=18081 JESSE_TEST_IMAGE=1 python -m unittest discover -s tests -p integration.py -v
```
