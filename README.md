# Jesse AI

Jesse AI is een persoonlijke, lokale AI-werkruimte voor Windows. Deze eerste versie combineert chat, een zichtbaar activiteitenpaneel en lokale tools voor documenten, afbeeldingen en voice-overs.

## Installatie op Windows

1. Open de [actuele Windows-release](https://github.com/gramarlon242-hue/Jesse-AI/releases/latest) en kies de downloadlink voor `JesseAI-Setup-x64.exe` in de beschrijving. Deze is voor 64-bits Windows 10 of 11.
2. Open het installatiebestand. Het installeert Jesse en zet snelkoppelingen in het Startmenu en op het bureaublad.
3. Open **Jesse AI**. Bij de eerste start downloadt Jesse automatisch zijn eigen Qwen-taalmodel. Je ziet de voortgang boven de chat. Zodra het model klaar is, kun je chatten.

Linksonder zie je welke versie draait. Installeer bij **0.7.19 of ouder** één keer de herstelinstaller van **0.7.20 of nieuwer** via de releasepagina. Die overstap is nodig omdat de oorspronkelijke updatesleutel verloren is. Daarna werken automatische updates weer: **Opnieuw starten** controleert meteen en installeert een beschikbare gecontroleerde update. Het laatst gebruikte gesprek komt terug.

De desktopinstaller bevat Python en een lokale llama.cpp-engine. Hij installeert de Microsoft WebView2 Runtime als die ontbreekt. Jesse kiest automatisch Qwen3.5-4B (circa 2,74 GB), 2B (circa 1,28 GB) of 0.8B (circa 563 MB) op basis van het geheugen en de vrije opslag. Bij een mislukte download kan Jesse een geschikt, eerder gedownload model gebruiken. Na de eerste download werkt chat lokaal zonder internet, account of abonnement. [Qwen3.5-4B](https://huggingface.co/Qwen/Qwen3.5-4B)

De Windows-installer is onondertekend. De [releasebeschrijving](https://github.com/gramarlon242-hue/Jesse-AI/releases/latest) linkt ook naar het bijbehorende SHA-256-controlebestand. Jesse AI verschijnt onder **Geïnstalleerde apps**. Bij verwijderen blijven gesprekken en bestanden in `%LOCALAPPDATA%\JesseAI\data` behouden.

Vanaf **0.3.0** controleert Jesse bij het openen en daarna elke vijftien minuten op een nieuwe Windows-versie. De app installeert een gecontroleerde update na het sluiten van het venster. Je gesprekken, instellingen en lokale modellen blijven daarbij bewaard. Voor een versie vóór 0.3.0 moet je deze installer één keer uitvoeren.

Wie de broncode rechtstreeks wil draaien kan `Installeren.cmd` blijven gebruiken. Meldt Jesse dat de gegevensmap in gebruik is, sluit dan de andere Jesse-sessie. De oudere ZIP-versie kan actief blijven nadat je het venster sluit. Herstart in dat geval Windows en open Jesse via het Startmenu.

### Je Windows-pc bedienen vanuit Chat

Bij het openen van een programma of website laat Jesse op de Windows-desktop een mintgroene aanwijzer met de naam Jesse zien. Bij een klik of het invullen van een veld volgt deze de Windows-aanwijzer wanneer de cursorbediening actief is. Bij een webopdracht wijst de cursor de werkbalk van Google Chrome aan. Bij een trage start wacht hij maximaal vijftien seconden op het Chrome-venster. Zodra hij het venster aanwijst, blijft hij nog ongeveer drie seconden zichtbaar. Je kunt de weergave wijzigen onder **Werkruimte → Computer → Jesse-cursor buiten de app tonen**.

‘Open drive’ opent Google Drive in Chrome. Je kunt ook ‘open OneDrive’, ‘ga naar Docs’ of ‘open mijn C-schijf’ zeggen. Bij ‘open mail’ vraagt Jesse welke dienst je bedoelt. Antwoord bijvoorbeeld met ‘Outlook’ of ‘de tweede’. Bij een typefout als ‘open drvie’ kun je het voorstel met ‘ja’ bevestigen. Bij een onbekende naam opent Jesse meteen de zoekresultaten van Google in Chrome. Je kunt ook een volledig webadres sturen.

‘Open Roblox op Google’ opent Roblox in Chrome. ‘Zoek katten op Google’ opent zoekresultaten. ‘Open mijn browser’ opent Google in Chrome. Gebruik voor een lokaal geïnstalleerd programma ‘open de app’ gevolgd door de naam uit het Startmenu. Met ‘toon open vensters’ vind je de venstertitel voor een opdracht als ‘klik op "Volgende" in Installatie’.

‘Verwijder verslag.pdf uit Downloads’ toont een Windows-bevestiging met het volledige pad. Na bevestigen vraagt Jesse Windows het bestand naar de Prullenbak te verplaatsen. ‘Zet mijn pc uit’ vraagt eerst of je je werk hebt opgeslagen. De opdrachten gebruiken de rechten van je Windows-account.

### Mediamodellen

De Windows-installer bevat de beeldengine. Kies **Afbeelding genereren** of vraag in Chat om een afbeelding. Jesse haalt het DreamShaper LCM-beeldmodel van circa 1,6 GB bij de eerste opdracht automatisch op. Als het eerdere Stable Diffusion-model al volledig is opgehaald, gebruikt Jesse dat lokale bestand. Via **Modellen → Mediapakketten** kun je de download volgen, vooraf starten of pauzeren en hervatten. Daarna maakt Jesse afbeeldingen offline. Diezelfde app beheert ook de pakketten voor Whisper, H.264-video en semantisch zoeken. [Modelkaart](https://huggingface.co/haven-ai-companion/dreamshaper8-lcm-gguf)

Onder **Modellen → Chatmodel bij de volgende start** zie je de beschikbare downloads. **Automatisch** houdt rekening met de beschikbare ruimte en het geheugen. Je kunt zelf Qwen3.5-9B (5,68 GB) of Qwen3.8-27B (16,56 GB) kiezen. Met **Opnieuw starten** wordt je keuze geladen. Grotere modellen vragen meer werkgeheugen en kunnen langer nadenken. Via **Modellen** kun je Vulkan of NVIDIA CUDA inschakelen. Na het downloaden en herstarten probeert Jesse de ingeschakelde engines en kan hij terugvallen op CPU.

- **Geheugen** kan met het E5-small-pakket op betekenis zoeken in notities, recente gesprekken en eerder gelezen documenten. In chat haalt Jesse alleen passende passages op uit notities en het huidige gesprek.
- **Browser** en **Chat** gebruiken het Playwright-pakket voor zichtbaar zoeken in een apart Chrome-venster van Jesse. Bij de eerste zoekopdracht haalt Jesse het pakket van circa 43 MB zelf op. Elke opdracht opent een eigen tabblad. Je kunt Google- of YouTube-resultaten laten zien, een video openen of om de nieuwste upload van een kanaal vragen. Bij een YouTube-zoekopdracht toont chat maximaal vijf videotitels. Zeg bijvoorbeeld ‘speel de tweede video af’ om dat resultaat te openen. Bij een toestemmingspagina kun je zelf een keuze maken in Chrome. Bij een onzekere match toont Jesse de resultaten. Het venster sluit als Jesse afsluit.
- **Modellen → Eigen antwoorden trainen** gebruikt uitsluitend de vragen en gewenste antwoorden die je zelf toevoegt. Installeer de trainingshulp, voeg voorbeelden toe en start de training. Jesse bewaart de voorbeelden lokaal. Voeg dezelfde vraag met een nieuw antwoord toe om haar te verbeteren. De eerste training downloadt een aparte Python-omgeving, de trainingssoftware en het 4B-basismodel. Jesse gebruikt Unsloth met een geschikte NVIDIA-GPU en kan anders op de CPU trainen met PyTorch en PEFT. De modelgewichten voor training zijn circa 9,3 GB. Vooral CPU-training kan lang duren en veel werkgeheugen gebruiken. Na een geslaagde training kun je de optie **Qwen3.5-4B met eigen training** kiezen en op **Opnieuw starten** klikken. Je kunt altijd terugschakelen naar het basismodel.

## Gebruik

- **Sneller reageren**: begroetingen met je onthouden naam en taalvoorkeur komen direct. Eenvoudige vragen krijgen compacte antwoorden; vraag gerust om meer uitleg. Automatische achtergrondbronnen houden chat hoogstens 0,8 seconde op; expliciet onderzoek blijft op bronnen wachten. Bij minstens 2 GiB gemeld videogeheugen bereidt Windows vanzelf de ongeveer 40 MB grote Vulkan-engine voor. De volgende herstart kan de GPU gebruiken als de download bij het starten nog liep. Je eigen keuze bij **Modellen → Vulkan-versnelling** blijft gelden. Het bestaande taalmodel blijft behouden; **Hoge kwaliteit** blijft beschikbaar voor langer nadenken.
- **Chat** streamt antwoorden van een lokaal taalmodel. Drie bolletjes geven aan dat Jesse leest of nadenkt. Verstuur met **Enter** of voeg een nieuwe regel toe met **Shift+Enter**. Bijlage accepteert PDF, DOCX, XLSX, PPTX, TXT, Markdown, CSV, JSON, HTML en logbestanden tot 20 MB; slepen naar de chat werkt ook. Zonder vraag maakt Jesse een samenvatting. Je ziet de bestandsnaam en een download bij je bericht; met **PDF bekijken** open je een PDF in de chat. Vervolgvragen gebruiken de lokaal bewaarde documenttekst, ook na een herstart. Bij grote bestanden leest het model relevante fragmenten en benoemt die beperking. Gescande PDF's hebben eerst OCR nodig; je kunt ook een foto van de pagina meesturen. Oude binaire Office-formaten (DOC, XLS, PPT) moet je eerst opslaan als DOCX, XLSX of PPTX. Foto’s in PNG of JPEG blijven zichtbaar bij het gesprek. Bij de eerste fotovraag haalt de Windows-app een lokaal beeldmodel van circa 680 MB op. Daarna kan Jesse foto’s offline bekijken. Bij gebruik vanuit broncode werkt beeldinvoer ook met ondersteunde lokale Ollama-modellen.
- **Computeracties** werken rechtstreeks vanuit chat in de Windows-app. Je kunt bijvoorbeeld ‘Ga naar Roblox en speel Steal a Creature’, ‘Open Kladblok’, ‘Open Downloads’, ‘Open https://example.com’ en ‘Maak een screenshot’ sturen. Jesse stuurt voor Steal a Creature een startverzoek naar Roblox of opent de officiële spelpagina als Windows de app niet kan openen. Jesse toont acties in zijn activiteitenpaneel en bewaart screenshots lokaal. Ondersteunde programma’s zijn Kladblok, Rekenmachine, Paint en Verkenner. De ondersteunde mappen zijn Bureaublad, Documenten en Downloads.
- **Vervolgvragen** houden het laatst geopende webadres per gesprek bij. Na ‘Open Roblox’ opent ‘Open het op Google’ Roblox in Chrome. Bij ‘Hoeveel is 12 × 34?’ rekent Jesse de uitkomst exact uit. ‘Echt?’ of ‘Niet juist’ kan de recente som opnieuw laten berekenen.
- **Afbeeldingen en andere toolopdrachten** starten in Chat en tonen het resultaat in hetzelfde gesprek. Tijdens uitvoering staat de actuele voortgang boven het invoerveld. Open **Werkruimte** voor bestanden, modellen, apps en aanvullende instellingen.
- Gebruik “Maak een afbeelding met prompt: …” om een beeldprompt letterlijk door te geven. Met een herkend lokaal beeldmodel kan Jesse een chatresultaat visueel vergelijken met de opdracht.
- **Documenten** exporteert HTML, PDF, Word, Excel en PowerPoint. **Audio** maakt WAV-bestanden via een geïnstalleerde Windows-spraakstem. Op Linux gebruikt de audiotab FFmpeg met libflite en een Engelstalige stem.
- Met **Live Activity** volg je taakstatus, gebruikte modellen en tools. Pauzeren houdt Jesse tegen bij het volgende uitvoeringspunt. Ollama en ComfyUI kunnen ondertussen werk afronden dat al naar de engine is gestuurd. Bij stoppen laat Jesse resultaten vallen. ComfyUI 0.46 of nieuwer ondersteunt het onderbreken van de betreffende generatie.
- **Geheugen** bewaart bewerkbare notities en gesprekshistorie. Jesse onthoudt bijvoorbeeld ‘ik heet Marlon’, ‘antwoord voortaan kort zonder emoji’ en ‘met huiswerk bedoel ik Google Docs’. Daarna opent ‘open huiswerk’ de juiste site, ook in een nieuw gesprek of na een herstart. Een correctie als ‘nee, ik bedoel OneDrive’ past de betekenis van de direct voorafgaande openopdracht aan. Andere gegevens sla je op met ‘onthoud …’; ‘onthoud dit’ gebruikt je vorige bericht. Vraag ‘wat heb je onthouden?’ om de afspraken te bekijken, pas ze aan bij Geheugen of zeg bijvoorbeeld ‘vergeet wat huiswerk betekent’. Dit persoonlijke geheugen gebruikt je bestaande lokale model en traint dat model niet opnieuw. De JSON-export bevat notities en gesprekken. De bijbehorende bestanden download je via **Bestanden**.

- **Browser** heeft een leesweergave voor publieke webpagina’s. **Openen in Chrome** gebruikt de lokaal geïnstalleerde Google Chrome. Vanuit de leesweergave kun je een pagina als bron toevoegen aan de chat.
- **Computer** kan via Windows UI Automation zichtbare knoppen en gewone tekstvelden inspecteren, aanklikken of invullen. Met **Windows-aanwijzer gebruiken** ingeschakeld beweegt Jesse de echte aanwijzer naar het gekozen element vóór uitvoering. Houd **Esc** ingedrukt tijdens de beweging om te annuleren. Zorg dat het doel zichtbaar is.
- **Apps** opent webapps zoals OpenHiggsfield en Chatwoot in Chrome. Kies **Windows-apps installeren** om VoiceStudio, AppFlowy, OpenWhispr en Cap achter elkaar op te halen en te installeren. Houd Jesse open en bekijk de status per app. AppFlowy, OpenWhispr en Cap gebruiken Windows App Installer (WinGet). Gebruik **Eigen server** om een installatie van bijvoorbeeld OpenProject of Cal.diy te koppelen. Elke kaart linkt naar de broncode en de officiële installatie-informatie.
- **Wachtwoordkluis** versleutelt geheimen voor het Windows-account. Je kunt een op voorhand toegestane invulactie expliciet starten en toestemming intrekken. Jesse dient het inlogformulier niet in.
- **Video, Muziek en Transcriptie** leveren geanimeerde MP4, procedurele instrumentale WAV en echte Whisper-transcripten. Een MP4 kan ook een aangeleverde afbeelding gebruiken.
- **Projecten en Workflows** groeperen gesprekken en combineren een PDF met een voice-over of transcriptie. **Geheugen** kan met het optionele Qwen-zoekmodel inhoudelijk in opgeslagen notities zoeken.
- **Automatisering** bevat lokale geplande chatopdrachten en dagelijkse SQLite- en bestandsback-ups. Zet de achtergrondoptie aan om Jesse na het sluiten in het Windows-systeemvak te houden. Kies **Jesse AI afsluiten** in het systeemvak om de app volledig af te sluiten of een gereedstaande update toe te passen.
- **Plugins** voert door jou gekozen WASI-modules uit in een sandbox met alleen tekstinvoer en tekstuitvoer. Geheugen en tijd worden begrensd.

In de Windows-app bepaalt de prestatiemodus hoeveel tekst het lokale model kan genereren. Bij gebruik vanuit broncode bepaalt de instelling ook de volgorde van lokaal beschikbare modellen. Voor afbeeldingen gebruikt **Snel** 384×384 pixels, **Automatisch** 448×448 pixels en **Gebalanceerd** en **Hoge kwaliteit** 512×512 pixels.

## Handmatig starten

Gebruik Python 3.12 of nieuwer en een lokale Ollama-installatie. Start desgewenst een llama.cpp-server en geef zijn lokale poort door.

```sh
python -m jesse
python -m jesse --llama-port 18081 --no-open
```

Installeer voor starten vanuit broncode eerst de PDF-lezer met `python -m pip install --require-hashes -r requirements.txt`. De Windows-installer bevat deze al. ‘Open verslag.pdf uit Downloads’ opent een lokaal document via Windows; geef bij een onbekende locatie het volledige pad.

Met ‘lees verslag.pdf uit Downloads’ of ‘vat planning.docx in Documenten samen’ leest Jesse het genoemde bestand rechtstreeks, zonder door vensters te klikken. Een lokale kopie blijft als bijlage bij dit gesprek beschikbaar voor vervolgvragen. PDF's openen buiten de chat gebeurt in Google Chrome; andere documenten gebruiken hun Windows-app.

De broncode gebruikt standaard `http://127.0.0.1:8765`. De desktopapp gebruikt poort 8766 of een vrije poort op loopback en stopt de backend bij het sluiten van het venster. Op Windows staan gegevens standaard in `%LOCALAPPDATA%\JesseAI\data`. Op Linux staan ze in `~/.local/share/jesse-ai`. Met `--data` wijzig je de gegevensmap.

## Windows-installer bouwen

Bouw met Python, Go en NSIS via `python windows/build.py --output dist`. Het bouwscript gebruikt de gepinde Go-modules, CPython, WebView2-bootstrapper, llama.cpp-engine en Microsoft C++-runtime en maakt een apart SHA-256-bestand.

Publiceren gaat automatisch. Bij elke push naar `main` met een hogere `__version__` in `jesse/__init__.py` start de workflow **Windows-update publiceren** (`.github/workflows/windows-release.yml`). Die draait de tests, bouwt de installer, ondertekent het manifest met een kortlevend GitHub Actions/Sigstore-certificaat en publiceert onder `v<versie>/JesseAI-Setup-x64.exe` op de tak `windows-downloads`. Het nieuwe kanaal is `latest-v2.json`. De app en de workflow gebruiken dezelfde verifier. Die accepteert alleen de vaste release-workflow op main, deze repository-ID en een GitHub-hosted runner, met een geldige handtekening, logbewijs en passende inhoudsdigest. De exacte installer wordt vóór uitrollen op downloadbaarheid, grootte en SHA-256 gecontroleerd. Geïnstalleerde herstelversies vinden de update binnen vijftien minuten, of meteen via **Opnieuw starten**.

De workflow controleert main ook periodiek als vangnet wanneer een push-gebeurtenis uitblijft. Zonder hogere versie worden de bouw- en teststappen overgeslagen. Er is geen `JESSE_UPDATE_KEY` meer nodig. De workflow krijgt alleen `contents: write`, `id-token: write` en `attestations: write`; er wordt geen permanente privésleutel opgeslagen. De publieke verificatiesleutels van Sigstore worden met TUF gecontroleerd en lokaal gecachet. Het oude `latest.json` blijft intact voor oude apps; die kunnen de nieuwe ondertekening niet herkennen en hebben de eenmalige handmatige installatie nodig. De installer staat ook bij de GitHub-release. Zie [installatie en overstap](windows/UPDATE_INSTALL.md).

Zie [voortgang](PROGRESS.md), [architectuur](ARCHITECTURE.md), [ontwikkeling](DEVELOPMENT_PLAN.md), [taken](TASKS.md), [beveiliging](SECURITY.md), [testresultaten](TEST_RESULTS.md) en [wijzigingen](CHANGELOG.md).
