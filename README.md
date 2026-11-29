# Jesse AI

Jesse AI is een persoonlijke, lokale AI-werkruimte voor Windows. Deze eerste versie combineert chat, een zichtbaar activiteitenpaneel en lokale tools voor documenten, afbeeldingen en voice-overs.

## Installatie op Windows

1. Download [JesseAI-Setup-x64.exe](https://raw.githubusercontent.com/gramarlon242-hue/Jesse-AI/b88a6172337f8662250f4dd8c6ca52ddfc575615/v0.4.0/JesseAI-Setup-x64.exe) voor 64-bits Windows 10 of 11.
2. Open het installatiebestand. Het installeert Jesse en zet snelkoppelingen in het Startmenu en op het bureaublad.
3. Open **Jesse AI**. Bij de eerste start downloadt Jesse automatisch zijn eigen Qwen-taalmodel. Je ziet de voortgang boven de chat. Zodra het model klaar is, kun je chatten.

De desktopinstaller bevat Python en een lokale llama.cpp-engine. Hij installeert de Microsoft WebView2 Runtime als die ontbreekt. De eerste start haalt circa 1,1 GB aan modelgewichten op. Op pc's met minder geheugen of opslagruimte gebruikt Jesse een variant van circa 490 MB. Na die download start het taalmodel steeds mee met Jesse en werkt chat lokaal zonder internet, account of abonnement.

De Windows-installer is onondertekend. De installer heeft een apart [SHA-256-bestand](https://raw.githubusercontent.com/gramarlon242-hue/Jesse-AI/b88a6172337f8662250f4dd8c6ca52ddfc575615/v0.4.0/JesseAI-Setup-x64.exe.sha256). Jesse AI verschijnt onder **Geïnstalleerde apps**. Bij verwijderen blijven gesprekken en bestanden in `%LOCALAPPDATA%\JesseAI\data` behouden.

Vanaf **0.3.0** controleert Jesse bij het openen en daarna elke vijftien minuten op een nieuwe Windows-versie. De app installeert een gecontroleerde update na het sluiten van het venster. Je gesprekken, instellingen en lokale modellen blijven daarbij bewaard. Voor een versie vóór 0.3.0 moet je deze installer één keer uitvoeren.

Wie de broncode rechtstreeks wil draaien kan `Installeren.cmd` blijven gebruiken. Meldt Jesse dat de gegevensmap in gebruik is, sluit dan de andere Jesse-sessie. De oudere ZIP-versie kan actief blijven nadat je het venster sluit. Herstart in dat geval Windows en open Jesse via het Startmenu.

### Afbeeldingen inschakelen

Installeer [ComfyUI](https://docs.comfy.org/installation/manual_install) en plaats een compatibel Stable Diffusion 1.5-checkpoint in `ComfyUI/models/checkpoints`. De standaardnaam is `v1-5-pruned-emaonly.safetensors` en het bestand is circa 4,27 GB. De [modelkaart](https://huggingface.co/stable-diffusion-v1-5/stable-diffusion-v1-5) bevat de licentie en gebruiksvoorwaarden. Gebruik alleen een checkpoint uit een bron die je vertrouwt.

Start ComfyUI op `127.0.0.1:8188`. Gebruik bij de handmatige ComfyUI-installatie `--disable-all-custom-nodes --disable-api-nodes` om de ingebouwde lokale workflow te gebruiken. Voeg op een systeem zonder ondersteunde GPU `--cpu` toe. Voor een andere SD 1.5-bestandsnaam kun je de omgevingsvariabele `JESSE_SD_CHECKPOINT` instellen voordat je Jesse start. **Modellen** laat zien of het checkpoint bereikbaar is.

## Gebruik

- **Chat** streamt antwoorden van een lokaal taalmodel. Voeg TXT toe als bronmateriaal. Beeldinvoer via PNG en JPEG is beschikbaar bij het draaien vanuit broncode met een herkend Ollama-model met beeldinvoer.
- **Opdrachten** zoals “Maak een afbeelding van een rode vuurtoren bij zonsondergang” openen de juiste tab, vullen het veld in en brengen het resultaat terug naar de chat. Diezelfde tab kun je ook handmatig gebruiken.
- Gebruik “Maak een afbeelding met prompt: …” om een beeldprompt letterlijk door te geven. Met een herkend lokaal beeldmodel kan Jesse een chatresultaat visueel vergelijken met de opdracht.
- **Documenten** levert HTML-bestanden die je lokaal kunt openen. **Audio** maakt WAV-bestanden via een geïnstalleerde Windows-spraakstem. Op Linux gebruikt de audiotab FFmpeg met libflite en een Engelstalige stem.
- Met **Live Activity** volg je taakstatus, gebruikte modellen en tools. Pauzeren houdt Jesse tegen bij het volgende uitvoeringspunt. Ollama en ComfyUI kunnen ondertussen werk afronden dat al naar de engine is gestuurd. Bij stoppen laat Jesse resultaten vallen. ComfyUI 0.46 of nieuwer ondersteunt het onderbreken van de betreffende generatie.
- **Geheugen** bewaart bewerkbare notities en gesprekshistorie. De JSON-export bevat notities en gesprekken. De bijbehorende bestanden download je via **Bestanden**.

De modelrouter gebruikt beschikbare lokale modellen die naar schatting in het werkgeheugen passen. **Snel** geeft kleinere modellen voorrang. **Gebalanceerd** geeft een model tot circa 4 GiB voorrang. **Automatisch** kiest eerst binnen een budget op basis van RAM en gedetecteerd VRAM. **Hoge kwaliteit** geeft het grootste passende model voorrang. Bij een modelstoring vóór het antwoorden probeert Jesse een volgende kandidaat. De beeldworkflow gebruikt 12 stappen voor Snel, 20 voor Gebalanceerd en Automatisch, en 30 voor Hoge kwaliteit.

## Handmatig starten

Gebruik Python 3.12 of nieuwer en een lokale Ollama-installatie. Start desgewenst een llama.cpp-server en geef zijn lokale poort door.

```sh
python -m jesse
python -m jesse --llama-port 18081 --no-open
```

De broncode gebruikt standaard `http://127.0.0.1:8765`. De desktopapp gebruikt poort 8766 of een vrije poort op loopback en stopt de backend bij het sluiten van het venster. Op Windows staan gegevens standaard in `%LOCALAPPDATA%\JesseAI\data`. Op Linux staan ze in `~/.local/share/jesse-ai`. Met `--data` wijzig je de gegevensmap.

## Windows-installer bouwen

Bouw met Python, Go en NSIS via `python windows/build.py --output dist`. Het bouwscript gebruikt de gepinde Go-modules, CPython, WebView2-bootstrapper, llama.cpp-engine en Microsoft C++-runtime en maakt een apart SHA-256-bestand.

Publiceer de geteste installer onder `v<versie>/JesseAI-Setup-x64.exe` op de tak `windows-downloads`. Maak met `windows/sign_update.py` en de privépublicatiesleutel een manifest met de volledige commit-SHA van dat bestand. Publiceer daarna het ondertekende manifest als `latest.json` op dezelfde tak. Houd de privésleutel buiten Git.

Zie [voortgang](PROGRESS.md), [architectuur](ARCHITECTURE.md), [ontwikkeling](DEVELOPMENT_PLAN.md), [taken](TASKS.md), [beveiliging](SECURITY.md), [testresultaten](TEST_RESULTS.md) en [wijzigingen](CHANGELOG.md).
