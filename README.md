# Jesse AI

Jesse AI is een persoonlijke, lokale AI-werkruimte voor Windows. Deze eerste versie combineert chat, een zichtbaar activiteitenpaneel en lokale tools voor documenten, afbeeldingen en voice-overs.

## Installatie op Windows

1. Download de broncode als ZIP vanaf GitHub en pak het archief uit.
2. Dubbelklik op **Installeren.cmd**. Windows Package Manager installeert zo nodig Python 3.12 en Ollama. De installer toont de geschatte modeldownload en controleert vrije schijfruimte.
3. Open **Jesse AI** via de snelkoppeling op het bureaublad. Microsoft Edge opent de interface in een appvenster. Op systemen zonder Edge wordt de standaardbrowser gebruikt.

De eerste installatie gebruikt internet. Voor chat met een geïnstalleerd lokaal model is daarna geen account, cloud-API of abonnement nodig. Gebruik `Installeren.cmd -LichtModel` voor het kleinere taalmodel of `Installeren.cmd -ZonderModel` als je de download wilt overslaan. De Windows-installatie is voorbereid, maar nog niet uitgevoerd op Windows.

### Afbeeldingen inschakelen

Installeer [ComfyUI](https://docs.comfy.org/installation/manual_install) en plaats een compatibel Stable Diffusion 1.5-checkpoint in `ComfyUI/models/checkpoints`. De standaardnaam is `v1-5-pruned-emaonly.safetensors` en het bestand is circa 4,27 GB. De [modelkaart](https://huggingface.co/stable-diffusion-v1-5/stable-diffusion-v1-5) bevat de licentie en gebruiksvoorwaarden. Gebruik alleen een checkpoint uit een bron die je vertrouwt.

Start ComfyUI op `127.0.0.1:8188`. Gebruik bij de handmatige ComfyUI-installatie `--disable-all-custom-nodes --disable-api-nodes` om de ingebouwde lokale workflow te gebruiken. Voeg op een systeem zonder ondersteunde GPU `--cpu` toe. Voor een andere SD 1.5-bestandsnaam kun je de omgevingsvariabele `JESSE_SD_CHECKPOINT` instellen voordat je Jesse start. **Modellen** laat zien of het checkpoint bereikbaar is.

## Gebruik

- **Chat** streamt antwoorden van een lokaal taalmodel. Voeg TXT toe als bronmateriaal of gebruik PNG en JPEG met een herkend Ollama-model met beeldinvoer.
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

De werkruimte luistert op `http://127.0.0.1:8765`. Op Windows staan gegevens standaard in `%LOCALAPPDATA%\JesseAI\data`. Op Linux staan ze in `~/.local/share/jesse-ai`. Met `--data` wijzig je de gegevensmap.

Zie [voortgang](PROGRESS.md), [architectuur](ARCHITECTURE.md), [ontwikkeling](DEVELOPMENT_PLAN.md), [taken](TASKS.md), [beveiliging](SECURITY.md), [testresultaten](TEST_RESULTS.md) en [wijzigingen](CHANGELOG.md).
