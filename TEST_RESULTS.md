# Testresultaten

## Windows-desktopinstaller

Voor 0.7.7 opende de chat op een Windows-runner twee lokale testpagina’s in de geïnstalleerde Google Chrome. De eerste opdracht startte Chrome. Bij de tweede draaide de browser al. De HTTP-server ontving beide navigaties. In beide gevallen werd de zichtbare positie van de Jesse-cursor aan de bovenkant van het Chrome-venster gemeten, waarna de aanwijzer verdween. [Windows-proef](https://github.com/gramarlon242-hue/Jesse-AI/actions/runs/46398983611)

De Windows-installer werkte 0.7.6 onder Wine bij naar 0.7.7. Daar ontving een testprogramma tweemaal het Google Drive-adres voor ‘open drive’. Bij de eerste opdracht verscheen het testvenster na 5,5 seconden, terwijl een tweede programma met dezelfde Chromium-vensterklasse op de voorgrond stond. Bij beide opdrachten wees de cursor pas het juiste venster aan. De fysieke muis behield zijn positie. De native aanwijzertest en alle 39 Python-tests slaagden.

Voor 0.7.6 werkte de Windows-installer in Wine een bestaande installatie van 0.7.5 bij. Acht chatberichten via de HTTP-interface van de geïnstalleerde app resulteerden in vijf browserstarts. Een testprogramma op het Chrome-installatiepad registreerde exact de verwachte adressen voor ‘open drive’, de correctie naar OneDrive, de keuze voor Outlook, de bevestigde typefout en het Google-zoekverzoek. Bij de verduidelijkingsvragen werd geen browser gestart. Voor deze acht berichten werd geen taalmodel gebruikt. Alle 37 Python-tests slaagden. De test opende geen aangemelde Google-sessie op een fysieke Windows-pc.

Voor 0.7.5 is de installatie vanaf 0.7.4 in Wine getest. De geïnstalleerde chat opende Kladblok met een zichtbare Jesse-cursor. Een test boven een ander venster controleerde een geschilderde pixel, twee aanwijzerposities, de zichtbaarheid boven het venster, doorklikken en het behouden van de toetsenbordfocus. Het aanwijzen van het geopende venster liet de fysieke muispositie intact. De cursor verdween na de actie en bij uitschakelen. Bij sluiten van de backend sloot het cursorproces af. De instelling bleef bewaard bij een volgende start. Alle 33 Python-tests slaagden. Exclusief volledig scherm en fysieke opstellingen met meerdere beeldschermen zijn nog niet getest.

Voor 0.7.4 werkte de installer onder Wine bij vanaf 0.7.3. De drie Roblox-opdrachten uit de schermafbeelding leverden drie aanroepen van dezelfde Chrome-URL op, getest met een nagebootste browseraanroep. Twintig eenvoudige opdrachten in de lokale backend hadden op de testmachine een mediane verwerkingstijd van 9,7 ms, exclusief browserstart en frontend. Het echte lokale Qwen3.5-4B-model selecteerde GitHub bij een indirect geformuleerd verzoek en beantwoordde een vervolgvraag met de naam uit de eerdere beurt. Het model maakte nog een Nederlandse grammaticafout.

De venstertest mat nul pixels tussen de bovenrand en het clientgebied van het herstelde venster. Minimaliseren, maximaliseren en herstellen werkten in Wine. Chromium controleerde de chat bij 720 en 1200 pixels breedte. Alle 31 Python-tests slaagden. De geïnstalleerde Windows-backend doorliep zes regressietests. De afsluitopdracht en het verwijderen na bevestiging zijn gesimuleerd. De aparte proef met een wegwerpbestand stuitte in Wine op E_NOTIMPL bij IFileOperation.SetOperationFlags. Daadwerkelijk afsluiten en verplaatsen naar de Windows-Prullenbak op fysieke hardware zijn nog open.

Voor 0.7.3 werd de beeldadapter van 115.923.616 bytes viermaal opgehaald via de modelserver. De volgorde was oud, nieuw, nieuw, oud. De tijden inclusief SHA-256-controle waren 4,17 s, 2,76 s, 2,59 s en 3,99 s. Dit meet de verbinding van de testomgeving. De installer werkte 0.7.2 in Wine bij naar 0.7.3. Alle 25 Python-tests slaagden op Linux, inclusief het delen van een gelijktijdige download, hervatten van oude segmenten en een chatbericht tijdens de modeldownload.

Voor 0.7.2 blokkeerde de verpakte 0.7.1-launcher in Wine wanneer het oude Windows-signaal nog openstond. De verpakte 0.7.2-launcher startte onder dezelfde omstandigheden de werkruimte. De installer werkte 0.7.1 bij met behoud van lokale gegevens en startte de nieuwe launcher automatisch. Windows-tests bevestigden opnieuw openen tijdens afsluiten, reactiveren vanuit het systeemvak en de backend opnieuw starten na afsluiten. Tweeëntwintig Python-tests slaagden.

Voor 0.7.1 werkte de installer versie 0.7.0 bij in Wine. De geïnstalleerde backend berekende de som uit de schermafbeelding exact en controleerde dezelfde uitkomst op twee vervolgvragen. Een nagebootste Chrome-aanroep bevestigde dat ‘open het op Google’ naar de eerder geopende Roblox-site verwees. Het lokale Qwen3.5-4B-model gebruikte de naam uit het vorige bericht en gaf bij een andere vraag een Nederlandse uitleg met taal- en inhoudsfouten. Qwen3.5-0.8B Vision herkende een rode PNG-bijlage. Tweeëntwintig Python-tests slaagden.

Voor 0.7.0 wachtte de installer in Wine op het oude proces, werkte hij versie 0.6.9 bij en opende hij automatisch het nieuwe Jesse-proces. Chromium controleerde de herstartknop, de herstelstatus bij een mislukte controle en het bewaren van het geopende gesprek. De geïnstalleerde Windows-backend doorliep de vier chatberichten uit de schermafbeelding en stuurde met een nagebootste Chrome-aanroep de officiële Roblox-zoekpagina aan. Twintig Python-tests en de Go-updatertests slaagden.

Voor 0.6.9 werkte de upgrade vanaf 0.6.8 in Wine. Het geïnstalleerde programma bevatte het nieuwe Windows-pictogram. Het lokale Qwen3.5-beeldmodel beantwoordde de vraag naar de kleur van een rode foto in het Nederlands. Chromium bevestigde foto-bijlage zonder tekst, voorbeeld, drie bolletjes, antwoord en weergave na heropenen. Chrome werd geverifieerd met een nagebootste aanroep. Negentien Python-tests slaagden.

Voor 0.6.8 werkte de upgrade vanaf 0.6.7 in Wine. Een Windows-venster zonder systeemcaption kon maximaliseren, herstellen en minimaliseren. Chromium controleerde de ingebouwde knoppen met een nagebootste vensterbridge, de compacte zijbalk en een echte PDF als chatresultaat. De geïnstalleerde backend stuurde het juiste Roblox-startverzoek voor ‘open steal a creature op roblox’ met een nagebootste Windows-aanroep. De opdracht ‘Kun je een afbeelding maken met prompt: a photograph of a ginger cat’ leverde een echte 384×384-PNG op in Chat in circa 58 seconden, met de modelbestanden al lokaal. Er waren geen automatische schermwissels. Het volledige WebView2-venster is nog niet op fysieke Windows-hardware getest. Achttien Python-tests slaagden.

Voor 0.6.7 werkte de upgrade vanaf 0.6.6 in Wine. De geïnstalleerde backend routeerde ‘ga naar roblox en speel steal a creature’ zonder taalmodel. Met een nagebootste Windows-aanroep controleerden we het Roblox-startverzoek en de officiële spelpagina als terugval. Roblox bevestigde de titel en het plaatsnummer via zijn openbare API. Achttien Python-tests slaagden.

Voor 0.6.6 gaf de geïnstalleerde backend in Wine bij ‘waarom’ en ‘?’ een Nederlandse verduidelijkingsvraag. Chromium en een Wine-API-test bevestigden de wachtrij voor vier apps met nagebootste installatieprocessen. De SHA-256 van de officiële VoiceStudio-installer kwam overeen met de publicatie. De 32-bits installer kon niet draaien in de 64-bits Wine-omgeving zonder WoW64. De pakketinstallaties zijn nog niet op een fysieke Windows-pc getest. Zestien Python-tests slaagden.

Voor 0.6.5 werkte de upgrade vanaf 0.6.4 in Wine. De geïnstalleerde backend toonde negen apps, routeerde ‘open higgsfield’ zonder taalmodel en opende het ingestelde Cal.diy-adres via een nagebootste browseraanroep. Via user32 kon de Wine-desktop de echte systeemaanwijzer verplaatsen en de nieuwe positie teruglezen. Het PowerShell-script is syntactisch gecontroleerd. Chromium bevestigde de appkaarten, het opslaan van een serveradres en de aanwijzeroptie in de aanvraag voor het gekozen element. De volledige Windows UI Automation-keten op fysieke Windows-hardware is nog niet getest. Dertien Python-tests slaagden.

Voor 0.6.4 werkte de upgrade vanaf 0.6.3 in Wine. De chatopdracht ‘ga naar roblox’ bereikte de nagebootste Windows-shell met de juiste HTTPS-URL en zonder taalmodel. De geïnstalleerde app maakte in de stand Snel via de chat een echte PNG van 384×384 in 52,4 seconden met het beeldmodel al op schijf. Jesse downloadde en verifieerde het volledige DreamShaper-model apart vanaf de officiële pakket-URL. Chromium bevestigde dat een nieuwe voortgangsregel de vorige vervangt. Elf Python-tests slaagden.

Voor 0.6.3 werkte de upgrade vanaf 0.5.0 in Wine met behoud van gebruikersgegevens. De installer verving de oude startscriptkopie, installeerde de beeldengine en de verpakte backend toonde versie 0.6.3 en gaf een lokaal chatantwoord. Chromium bevestigde dat de versie linksonder zichtbaar bleef in drie venstergroottes, ook bij scrollen door de navigatie. De chatopdracht ‘maak een foto van een kat’ leverde in Wine een echte PNG van 512×512 op met één generatiestap.

Voor 0.6.2 werkte de installer in Wine bij vanaf 0.6.1 met behoud van gebruikersgegevens. Een taak via de geïnstalleerde backend controleerde een lokaal gedeeltelijk modelbestand met alle bytes aanwezig, gebruikte de meegeleverde beeldengine en bracht een echte PNG van 512×512 terug. Die integratietest gebruikte één generatiestap. Met de normale twaalf stappen schreef de engine ook een geldige PNG van 512×512 na circa zes minuten. De API-testwachttermijn van vijf minuten verliep voordat die tweede render klaar was. De officiële modelserver leverde een opgevraagd bytebereik en negen regressietests op Linux slaagden.

In 0.6.1 duurde het hervatten van de laatste 137,6 MB van het officiële chatmodel 4,81 seconden met vier verbindingen en 13,42 seconden met één verbinding, inclusief SHA-256-controle. Vier regressietests dekken een bestaand gedeeltelijk bestand, hervatte segmenten, een server die bytebereiken negeert en hergebruik van een volledig bestand zonder netwerkverzoek.

Voor 0.6.0 installeerde Wine de app en de update vanaf 0.5.0 met behoud van gegevens. De Windows-tests bevestigden lokaal chatten, screenshot, DPAPI-versleuteling en het heropenen vanuit het systeemvak. De Windows-uitvoerbare media-engines leverden echte H.264-video, een Whisper-transcript en een lokaal gegenereerde PNG. De WASI-uitvoerder leverde tekstuitvoer en weigerde een module die meer dan 32 MiB opeiste. Vulkan werd in de testomgeving zonder beschikbare GPU niet geactiveerd.

Onder Linux maakten Chromium- en API-tests een project aan, koppelden een Word-document, controleerden de ZIP-back-up en lieten een geplande chatopdracht een lokaal antwoord opleveren. Een herstelsimulatie bevestigde dat een onderbroken geplande taak opnieuw in de wachtrij kwam. Andere tests lazen PDF, DOCX, XLSX en PPTX terug, verifieerden de lokale semantische zoekvolgorde en controleerden de publieke adresfiltering in de leesbrowser met een testpagina.

Open voor fysieke Windows-hardware zijn de interactieve WebView2-sessie, UI Automation en overlay, invullen op een echte HTTPS-inlogpagina en Vulkan-versnelling. De UI Automation PowerShell-code is syntactisch gecontroleerd.

Voor versie 0.5.0 bevestigde Chromium dat Enter een bericht verstuurt en Shift+Enter een nieuwe regel invoegt. Bij drie gelijke CPU-tests met 96 uitvoertokens daalde de gemiddelde antwoordtijd van 3,26 naar 1,53 seconde. De meting gebruikte vier threads en een context van 4096 tokens. In Wine startte de verpakte app het snellere model, opende via chat Kladblok en leverde een geldige PNG-schermopname. De installatie over 0.4.0 behield bestaande gegevens.

Voor versie 0.4.0 leverde de verpakte Windows-engine via Wine een echt chatantwoord met Qwen2.5 1.5B. Wine gebruikte daarbij de meegeleverde Microsoft C++-bibliotheken. In Chromium leverde dezelfde modelrevisie een Nederlandstalig antwoord en stopte Jesse zowel de appserver als de modelengine bij afsluiten. Een hervatte download vanaf de officiële modelopslag leverde de verwachte SHA-256 op. Het volledige appvenster moet nog op een Windows-pc worden gecontroleerd.

Voor versie 0.3.0 accepteerden de Go-tests een correct ondertekende update en weigerden ze gemanipuleerde inhoud, ongeldige handtekeningen en downgrades. In Wine wachtte de stille installer op het einde van het doorgegeven proces en werkte versie 0.2.1 bij naar 0.3.0, met behoud van lokale bestanden.

Voor versie 0.2.1 bevestigde de Windows-launchertest via Wine dat Jesse uitwijkt bij een bezette poort en een specifieke fout meldt als een andere sessie de gegevensmap bezet houdt.

De x64-installer is gebouwd met Go en NSIS. Onder Wine zijn installatie, de Startmenu- en bureaubladsnelkoppelingen, de verwijderregistratie en de meegeleverde Windows-Python gecontroleerd. De Windows-launchertest startte de lokale webapp via de meegeleverde runtime en bevestigde dat hij de backend kon stoppen. De verwijdertest behield de SQLite-gegevens.

Het echte WebView2-venster en WinGet zijn nog niet op Windows uitgevoerd. Wine gebruikte een testregistratie voor de aanwezigheid van WebView2. In Chromium is de eerste-gebruikinterface apart getest met nagebootste installatie- en downloadstatussen. Zes regressietests van de bestaande lokale app slaagden opnieuw op Linux.

## Lokale AI-workflows

De integratiesuite start Jesse met tijdelijke SQLite-opslag, gebruikt een echte lokale qwen2.5 0.5B Q4_K_M via llama.cpp en bestuurt de interface via Chromium. FFmpeg met libflite rendert echte WAV-audio. Voor de optionele beeldtest wordt een draaiende ComfyUI met SD 1.5 gebruikt.

Uitgevoerd op Linux x86-64, Python 3.12 en Chromium. Zeven integratietests slaagden voor streaming chat, zichtbare cursor en documentdownload, WAV-download, bewaren en verwijderen van notities, weigeren van verzoeken van vreemde origins, centrale stop en beeldgeneratie vanaf de chat. De chatopdracht opende de afbeeldingentab, vulde de prompt in, startte ComfyUI en bracht een echte PNG van 512×512 terug naar de chat. De eerste CPU-generatie duurde ongeveer twee minuten. Deze test controleert de technische workflow en bestandsafmetingen. De kwaliteit van het beeld hangt af van de prompt en het model.

Dezelfde zeven tests slaagden met Ollama 0.40.19 en Qwen3.5 0.8B. Die variant controleert ook dat Jesse een visuele beoordeling van de gegenereerde PNG in de chat plaatst. Een afzonderlijke test met een PNG-bijlage controleerde of het lokale model de kleur van de vuurtoren kon herkennen.

De drie PowerShell-scripts zijn syntactisch gecontroleerd. Windows-specifieke uitvoering, GPU-versnelling en de spraakengine van Windows moeten nog op Windows worden getest.

```sh
python -m pip install playwright
playwright install chromium
JESSE_TEST_LLAMA_PORT=18081 python -m unittest discover -s tests -p integration.py -v
JESSE_TEST_LLAMA_PORT=18081 JESSE_TEST_IMAGE=1 python -m unittest discover -s tests -p integration.py -v
JESSE_TEST_OLLAMA=1 JESSE_TEST_IMAGE=1 python -m unittest discover -s tests -p integration.py -v
```
