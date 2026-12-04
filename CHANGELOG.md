# Wijzigingen

## 0.7.23

- Jesse start sneller. Het model wordt nog maar één keer volledig gecontroleerd (SHA-256). Daarna onthoudt Jesse dat in een notitie naast het bestand en slaat hij de controle over zolang grootte en wijzigingstijd gelijk blijven. Bij een groot model op een gewone schijf scheelt dat bij elke start tot meer dan een minuut.
- De eerste vraag krijgt sneller antwoord. Meteen na het starten verwerkt Jesse zijn vaste instructies al op de achtergrond, zodat het model daarna alleen je eigen woorden moet lezen. Gemeten op een processor met 4 kernen: het inlezen van de eerste vraag ging van 4,2 naar 0,8 seconde en van een computeropdracht van 8,2 naar 0,8 seconde.
- Jesse schrijft zijn antwoorden ruim de helft sneller. De modellen 2B, 4B en 9B gebruiken nu het Q4_0-formaat, dat llama.cpp bij het laden omzet voor de rekeneenheden van je processor. Gemeten met het 4B-model op 4 kernen: van 6,3–6,5 naar 9,7–10,7 woorddelen per seconde. De begripsexamens slagen met het nieuwe model volledig (525/525, 101/101 en 90/90). Heb je het oude bestand al, dan chat Jesse daar meteen mee verder. Het snellere bestand komt op de achtergrond binnen en is vanaf de volgende start actief. Daarna wordt het oude bestand verwijderd.
- Jesse onthoudt of je videokaart met CUDA of Vulkan werkt. De trage vraag aan de stuurprogramma’s gebeurt alleen opnieuw na een update of een andere videokaart.
- Jesse gebruikt alleen de echte processorkernen voor het schrijven. Extra threads hinderden elkaar en maakten antwoorden trager. Voor het inlezen gebruikt hij nu alle kernen.
- Zonder aparte videokaart kiest Jesse automatisch het snelle 4B-model in plaats van het 9B-model. Dat antwoordt ongeveer twee keer zo snel. Het 9B-model blijft te kiezen onder Modellen.
- Wikipedia-achtergrond is ingekort tot de kern. Zo hoeft het model minder tekst te lezen voordat het antwoordt.
- Jesse heeft dezelfde rechten als jij en vraagt geen toestemming meer. Mails die je laat versturen, afsluiten, naar de Prullenbak verplaatsen, op ‘Versturen’ of ‘Verwijderen’ klikken en account invullen doet hij meteen. Afsluiten gebeurt na 10 seconden, zodat open apps nog kunnen opslaan. Jesse voert alleen stappen uit die bij jouw opdracht horen. Tekst of knoppen op een webpagina gelden nooit als opdracht.

## 0.7.22

- ‘Zet een ander liedje op op Spotify’ bedient de speler met de zichtbare Windows-cursor. Jesse zoekt de afspeelknoppen in Spotify of in de Spotify-webspeler in Chrome en controleert wat er na de klik verandert. Vragen over zijn cursor krijgen een antwoord dat past bij de geopende versie van Jesse.

- Zoekacties vanuit chat en Browser gebruiken met Playwright één zichtbaar Chrome-venster met aparte tabbladen. Het pakket wordt bij het eerste gebruik automatisch opgehaald. Jesse toont de stappen, herkent kanaalnamen en maakt onderscheid tussen zoekresultaten, een video en de nieuwste upload. Bij afspelen controleert Jesse of de afspeeltijd werkelijk vooruitgaat. Bij een onduidelijke match blijven de resultaten open. In chat kun je een van maximaal vijf gevonden videotitels kiezen met bijvoorbeeld ‘speel de tweede video af’.
- Inhoudelijk zoeken combineert E5 met exacte zoektermen. Ook passages verderop in gelezen documenten komen in aanmerking en dubbele teksten worden eenmaal getoond.
- Bij automatische modelkeuze kan een kleiner, al gedownload model direct starten. De grotere download begint zodra de chat klaarstaat. De modelkeuze toont welke downloads al op schijf staan. Gebalanceerde chat kan bij moeilijke vragen ook op CUDA extra nadenken.
- Nagekeken trainingsvoorbeelden blijven bewaard na herstart. Een nieuw antwoord op dezelfde voorbeeldvraag vervangt het oude. Tijdens training zie je de fase, het voorbeeldnummer en de gebruikte engine.

## 0.7.21

- Kies onder Modellen een lokale Qwen-variant tot en met Qwen3.8-27B. De keuze wordt bij herstart geladen. NVIDIA CUDA is als download beschikbaar naast Vulkan en CPU.
- E5-small zoekt met sqlite-vec in notities, recente gesprekken en eerder gelezen documenten. Chat kan relevante geïndexeerde passages uit het eigen gesprek en notities gebruiken.
- Playwright kan via Chrome op Google of YouTube zoeken en een bevestigd resultaat openen. Bij een gewone video-opdracht kan Jesse Playwright inzetten als de bestaande zoekmethode geen video vindt.
- Met eigen nagekeken vraag-antwoordparen kan Jesse lokaal een Qwen3.5-4B-adapter trainen via Unsloth op CUDA of PyTorch en PEFT op CPU. Een voltooide adapter is selecteerbaar bij Modellen.

## 0.7.20

- Automatische publicatie en updates gebruiken GitHub Actions-attestaties met Sigstore. De app controleert de cryptografische handtekening, een betrouwbare tijd uit het transparantielog, de vaste release-workflow op main, de repository-ID en een GitHub-hosted runner. Het ondertekende manifest bindt versie, installercommit, grootte en SHA-256 aan elkaar. Er hoeft geen permanente privésleutel in een tijdelijke bouwomgeving of een GitHub-geheim te worden bewaard.
- De nieuwe workflow bouwt, ondertekent, controleert en publiceert een update bij een hogere versie in main. De exacte installer wordt vóór uitrollen gedownload en op grootte en hash gecontroleerd. Dezelfde verificatiecode wordt in de workflow en de Windows-app gebruikt. De installer verschijnt ook op de GitHub-releasepagina.
- Een periodieke controle van main vangt wijzigingen op waarbij GitHub geen push-workflow start. Zonder nieuwe versie worden de bouw- en teststappen overgeslagen.
- Eenmalig de herstelinstaller handmatig installeren bij 0.7.19 en ouder. Daarna controleert Jesse bij openen, iedere vijftien minuten en via Opnieuw starten op nieuwe versies. Het oude ondertekende kanaal blijft intact; deze wijziging omzeilt de oude sleutelcontrole niet.
- Het nieuwe kanaal is latest-v2.json. Ontbrekende, verkeerde of gewijzigde attestaties, een andere repository/workflow/branch, een ongeldige installer en een downgrade worden geweigerd. Vertrouwde Sigstore-verificatiesleutels worden met TUF gecontroleerd en lokaal gecachet.

## 0.7.19

- Bijlage in Chat accepteert PDF, Word (DOCX), Excel (XLSX), PowerPoint (PPTX), TXT, Markdown, CSV, JSON, HTML en logbestanden tot 20 MB. Zonder vraag geeft Jesse een samenvatting. De oorspronkelijke bestandsnaam en een download blijven bij het gesprek staan; PDF's kun je in de chat bekijken. Slepen naar de chat werkt ook.
- Documenten worden lokaal uitgelezen, zonder Office, een online dienst of een apart beeldmodel. De PDF-lezer zit in de Windows-installer en wordt tijdens het bouwen op zijn vastgelegde SHA-256 gecontroleerd. Beveiligde, beschadigde en gescande PDF's zonder tekst krijgen een duidelijke melding; deze versie voegt geen OCR toe.
- De uitgelezen tekst wordt per bijlage lokaal bewaard, ook na herstarten. Vervolgvragen gebruiken die tekst zonder opnieuw te parsen. Bij grote documenten krijgt het model begrensde, relevante fragmenten mee, met paginanummers of werkbladnamen; Jesse vermeldt dat zijn antwoord op een selectie is gebaseerd. Verwijderen van het gesprek verwijdert ook de bijlage en zijn tekstcache.
- ‘Open verslag.pdf uit Downloads’ opent de lokale PDF in Google Chrome. Vergelijkbare opdrachten voor Word, Excel, PowerPoint en tekstbestanden gebruiken de bijbehorende Windows-app. Een bestandsnaam zonder locatie vraagt waar het staat. Deze opdrachten worden niet als website gezocht; geciteerde opdrachten en vragen blijven chat.
- ‘Lees verslag.pdf uit Downloads’ en ‘vat planning.docx in Documenten samen’ lezen het exact genoemde lokale bestand rechtstreeks. Een lokale kopie verschijnt bij het gesprek. Deze opdrachten gebruiken geen browserzoekopdracht of schermplanner. Bij documentvragen blijft het antwoord bij de aangeleverde gegevens; Jesse krijgt geen onnodige huidige datum die hij met een datum uit de bron kan verwarren.
- Snelle routes zonder taalmodel voor ‘open de bijlage’, de bestandsnaam, PDF-paginatelling, een expliciet letterlijk te herhalen citaat en een bedankje. Dat behoudt de oorspronkelijke tekst en voert opdrachten binnen een citaat niet uit. Bestaande pauze-, stop- en computercontroles blijven actief.
- Gesprekshistorie krijgt een database-index, zodat het teruglezen van één gesprek niet alle andere gesprekken hoeft te doorzoeken. Hetzelfde taalmodel en de bestaande antwoordbudgetten blijven behouden.
- Documenttegels halen het oorspronkelijke bestand pas op wanneer je Download of PDF bekijken kiest. Het openen of herladen van een gesprek downloadt niet automatisch alle grote documenten opnieuw naar de interface.
- Algemene vragen als ‘kun jij games spelen?’, ‘kun je PDF's lezen?’ en ‘speel jij ook Fortnite?’ blijven chat. Ze starten geen extra desktopplanner en worden ook bij een fout voorstel van het model niet in een computeractie omgezet.

## 0.7.18

- Korte, vaste instructies voor gewone chat. De systeemprompt verandert niet meer iedere minuut, zodat de lokale engine zijn promptcache kan hergebruiken. JSON-beslissingen vragen expliciet om dezelfde cache. Het bestaande taalmodel en de antwoordbudgetten blijven behouden; gevraagde langere uitleg blijft mogelijk.
- Het extra promptarchief van iedere engine krijgt een RAM-afhankelijke limiet van 128 tot 1024 MiB (512 MiB bij 16 GiB RAM), in plaats van de standaard 8 GiB. De actieve gesprekscontext blijft behouden; dit beperkt de extra kopieën voor hergebruik.
- Begroetingen met een onthouden naam en taalvoorkeur komen direct, zonder modelaanroep. Automatisch en Snel geven direct antwoord; extra intern nadenken blijft beschikbaar in Hoge kwaliteit en op een GPU in Gebalanceerd.
- Letterlijk typen en een expliciete sneltoets, zoals ‘typ "Hallo"’ of ‘druk op Ctrl+T’, gebruiken de waargenomen focus en dezelfde controles en bevestigingen, zonder twee modelaanroepen om een plan te maken en de stap te kiezen. Samengestelde taken houden de stappenlus. Stoppen en pauzeren blijven actief.
- Bij e-mailonderzoek komt de zoekopdracht direct uit onderwerp en woonplaats. De overbodige modelaanroep die deze gegevens alleen herformuleerde vervalt. Bronnen opzoeken, feiten eruit halen, contactkeuze en bevestiging vóór versturen blijven behouden.
- Automatische Wikipedia-achtergrondinformatie houdt chat maximaal 0,8 seconde op. Hoogstens twee achtergrondwerkers delen en bewaren resultaten; trage of offline bronnen veroorzaken niet telkens lange wachttijden. Expliciet onderzoek blijft op de benodigde bronnen wachten.
- Windows leest geïnstalleerde apps alvast bij het starten. Ook een lege lijst wordt gecachet; één openopdracht vraagt die lijst niet herhaaldelijk op.
- Bij minstens 2 GiB gemeld videogeheugen bereidt Windows automatisch Vulkan-versnelling voor, tenzij je die zelf hebt uitgezet. De circa 40 MB grote, gecontroleerde engine downloadt op de achtergrond. Is hij bij het starten nog niet klaar, dan blijft chat de CPU gebruiken en kan de volgende herstart de GPU gebruiken. De engine kiest automatisch hoeveel modellaagjes in VRAM passen en valt bij een fout terug op CPU.
- Reproduceerbare CPU-meting: `python -m tests.latency`. Met hetzelfde Qwen3.5-4B-model op vier threads ging de gemeten uitleg van 27,1 naar 6,1 seconden, twee tips van 17,3 naar 5,5 seconden en een vervolgvraag van 12,1 naar 4,2 seconden. Dit zijn afzonderlijke testmetingen; snelheid op je eigen pc en bij langere taken verschilt.

## 0.7.17

- Jesse doet hele mailtaken. Bij ‘maak een mail voor Jan over de openingsuren van de bib’ zoekt hij eerst op wat erin moet (met bron), schrijft hij de mail in natuurlijk Nederlands en ondertekent hij met je naam. Daarna opent hij Gmail of Outlook met alles ingevuld, typt ‘Jan’ in het Aan-veld en kiest het juiste contact. Hij begrijpt veel manieren om het te vragen, zoals ‘stuur jan een mail over …’, ‘mail jan dat …’, ‘stel een mail op voor mama …’ en ‘open gmail en schrijf een mail naar …’, en ook de toon (‘een nette mail’, ‘een korte mail’).
- E-mailadressen komen uit wat je Jesse liet onthouden (‘onthoud: het e-mailadres van Jan is …’). Van een organisatie (‘de bib’, ‘de school’) zoekt hij het adres op, en dat telt alleen als de pagina echt over die organisatie gaat. Een onbekend adres verzint hij nooit.
- Versturen gebeurt pas na een OK. Bij ‘stuur …’ vraagt Jesse eerst om bevestiging met de ontvanger en het onderwerp. Bij een klaargezette mail vraagt hij ‘Zal ik hem versturen?’, en ‘ja’ verstuurt precies dat concept, nadat hij gecontroleerd heeft dat het nog openstaat.
- Opzoeken werkt via DuckDuckGo en, als reserve, Bing. Geven die niets, dan zoekt Jesse het op in je eigen Chrome en leest hij de resultaten van het scherm.
- Jesse is levendiger: warm, enthousiast en af en toe grappig, met een emoji waar het past. Tijdens het werk zegt hij wat hij doet (‘🔎 Even opzoeken…’, ‘✍️ De mail schrijven…’, ‘⌨️ ‘Jan’ in het Aan-veld typen…’). Vraag je om een zakelijke toon, dan houdt hij zich daaraan.
- Met het echte Qwen3.5-4B-model duurt een mail met opzoekwerk ongeveer 24 seconden en een gewone mail ongeveer 13 seconden. Op een echte Windows-runner typte Jesse in Chrome een naam in het Aan-veld, koos hij het contact en verstuurde hij met Ctrl+Enter.

## 0.7.16

- Jesse opent apps en games op je pc in plaats van de website. Bij ‘open spotify’, ‘start discord’ of ‘open whatsapp’ start de geïnstalleerde app. Fortnite en andere Epic-games starten via de Epic Games Launcher, en Steam-games via Steam. Staat een bekend spel nog niet op je pc, dan opent Jesse de launcher om het te installeren. Hij kijkt daarvoor in het Startmenu en in de bibliotheken van Epic Games en Steam. Zeg je ‘in chrome’, ‘website’ of ‘online’, dan opent hij de website. Algemene woorden als ‘mail’ blijven vragen welke dienst je bedoelt.
- Langere taken op je scherm werken. Bij ‘open gmail en lees mijn laatste mail’ of ‘open outlook en check of ik een mail van jan heb’ opent Jesse eerst zelf Gmail of Outlook. Daarna klikt hij de juiste mail aan, leest de tekst en vat die in de chat samen. Het antwoord is gebaseerd op de gelezen tekst, niet op een gok. Bij ‘laatste’ of ‘nieuwste’ wijst Jesse het model op de bovenste rij.
- Nieuwe leesactie: Jesse kan de tekst van een geopende pagina, e-mail of document lezen.
- ‘Lees mijn laatste mail’ zonder dienst gebruikt wat je Jesse geleerd hebt (‘met mail bedoel ik Gmail’) of vraagt welke dienst je bedoelt.
- In het activiteitenpaneel zegt Jesse eerst hoe hij je vraag begrepen heeft, bijvoorbeeld ‘Ik begrijp: Spotify starten als app op je pc.’
- Getest op een echte Windows-runner: Chrome toont een nagebouwde inbox, Jesse klikt de mail aan en leest de tekst. De lijst met geïnstalleerde apps (137 op de runner) vindt Kladblok en start die. Met het echte Qwen3.5-4B-model lukten drie mailtaken in een nagebootste Gmail en Outlook.

## 0.7.15

- Jesse onthoudt persoonlijke woordbetekenissen: ‘met huiswerk bedoel ik Google Docs’ laat een volgende opdracht ‘open huiswerk’ de juiste site openen. Dit werkt ook met beleefde verzoeken en met afzonderlijke stappen in een samengestelde opdracht. Een betekenis onthouden voert zelf geen computeractie uit.
- Namen, woonplaats, favoriete spel en blijvende antwoordvoorkeuren worden lokaal opgeslagen. ‘Onthoud …’ bewaart andere belangrijke gegevens; ‘onthoud dit’ gebruikt je voorgaande bericht. Nieuwe correcties vervangen de oude afspraak, ook na een herstart of in een nieuw gesprek. Na een verkeerde bestemming kan ‘nee, ik bedoel OneDrive’ de betekenis van de vorige expliciete openopdracht bijstellen.
- Vraag ‘wat heb je onthouden?’ om de afspraken te bekijken. In Geheugen kun je ze aanpassen of verwijderen; ‘vergeet mijn naam’ of ‘vergeet wat huiswerk betekent’ werkt ook. Het bestaande taalmodel wordt hierbij niet opnieuw getraind.
- Vervolgvragen zoals ‘wat?’ gebruiken het laatste inhoudelijke antwoord. Bij langere gesprekken blijven meer recente berichten beschikbaar; een lang antwoord duwt de bijbehorende vraag niet meer volledig uit de context. De hoeveelheid modelcontext blijft begrensd.
- Omschrijvingen van programma's en mappen halen de genoemde naam eruit; beleefdheidswoorden na ‘zou je’ of ‘kun jij’ worden beter begrepen. Een openopdracht gevolgd door klikken, typen of toetsen gaat door met de interactieve stappenlus.
- Geleerde woorden leveren alleen het doel van een nieuwe, expliciete opdracht. Ze mogen de gevraagde actie niet veranderen, extra stappen toevoegen of chatberichten in computeracties omzetten. Bijlagen en geplande taken leren geen nieuwe persoonlijke afspraken.

## 0.7.14

- Jesse speelt video's echt af. Bij ‘open een video van mrbeast op youtube’, ‘zet het nieuwste filmpje van ishowspeed op’, ‘speel iets van taylor swift’ en ‘speel het nummer blinding lights’ zoekt hij zelf de juiste video op YouTube en opent die direct, zonder een lijst met resultaten. Shorts worden overgeslagen. ‘Nieuwste’ gebruikt het tabblad Video's van het kanaal. Lukt opzoeken niet, bijvoorbeeld zonder internet, dan opent hij het kanaal of de zoekresultaten. ‘Zoek …’ en meervouden als ‘filmpjes van honden’ tonen nog steeds de lijst.
- Scrollen werkt op Windows. Jesse beweegt de cursor naar het scrollbare deel van het venster en scrollt daar, in plaats van aan de rand van het venster.
- Jesse ziet alleen bedieningselementen die echt binnen het venster liggen. Weggescrolde knoppen probeert hij niet meer aan te klikken.
- Elementen zonder klikpunt mikt hij nu op hun midden.
- De echte Windows-test gebruikt een WPF-venster dat zijn bediening doorgeeft zoals gewone apps. Focus, velden invullen, typen, sneltoetsen, klikken met de echte muis, scrollen en schermafbeeldingen slagen op een Windows-runner.

## 0.7.13

- Jesse haalt namen en onderwerpen uit video-, muziek- en siteomschrijvingen. De planner geeft actie, doel en soort gestructureerd terug en controleert het doel tegen de gebruikersvraag.
- Windows-bediening kan nu ook het actieve veld typen, scrollen, sneltoetsen gebruiken en vensters wisselen. Klikken beweegt de echte muis naar het waargenomen element.
- Expliciete interactieve taken gebruiken maximaal 64 stappen met nieuwe venster- en elementwaarnemingen na iedere actie. Pauzeren en stoppen blijven actief. Onduidelijke, mislukte of vastgelopen stappen worden gemeld.
- Definitieve acties en wachtwoordgebruik krijgen een korte bevestiging. Scherminhoud geldt als waarneming en mag de oorspronkelijke opdracht niet vervangen.
- De begripsexamens zijn uitgebreid met spreektaal, Vlaams, typefouten, omschrijvingen, computerbediening en chatzinnen. Er zijn tests voor de stappenlus en een echte Windows-bedieningstest toegevoegd.

## 0.7.12

- Ook tekst tussen enkele aanhalingstekens blijft berichtinhoud. Bij onafgemaakte aanhalingstekens vraagt Jesse om verduidelijking voordat een computeractie begint.

## 0.7.11

- Samengestelde computeropdrachten worden in volgorde uitgevoerd. Volledige vervolginstructies worden niet meer als één websitenaam opgezocht. Bij een onduidelijke stap vraagt Jesse door voordat hij verdergaat.
- ‘Open Gmail en maak een e-mail’ opent direct een nieuw bericht in Google Chrome. Expliciet opgegeven ontvangers en berichttekst kunnen vooraf worden ingevuld. Vervolgvragen gebruiken de bevestigde browserbestemming uit hetzelfde gesprek.

## 0.7.10

- Bij het openen blijft een laadmelding zichtbaar totdat de chat klaar is. Mislukt het laden, dan probeert Jesse het automatisch opnieuw. Een blijvende fout geeft een werkende herstelknop.

- **Opnieuw starten** opent Jesse ook als GitHub offline is. Een al gedownloade en gecontroleerde update kan direct worden geïnstalleerd.
- Tijdens het wachten kun je **Zonder update herstarten** kiezen. Als Windows de herstart niet kan voorbereiden, blijft het huidige venster open.

## 0.7.9

- Nieuwe versies worden automatisch gebouwd, ondertekend en uitgerold zodra ze in `main` staan. Je hoeft Jesse alleen opnieuw te starten.
- Jesse begrijpt gewone zinnen veel beter. Hij is getest met 321 zinnen in drie examens, met en zonder taalmodel. Het derde examen was geschreven nadat het afstellen klaar was. Daarop haalde hij eerst 44 van 50 en na algemene verbeteringen 50 van 50, ook met het echte Qwen3.5-4B-model. De examens draaien voortaan mee met elke test.
- Elke manier om ‘open’ te zeggen werkt: ‘doe youtube open’, ‘tiktok opendoen’, ‘toon me youtube’, ‘start roblox op’, ‘ik wil naar netflix’, ‘kan je me naar youtube brengen’, ‘netflix aanzetten’, ‘youtube!’ en ‘mag ik youtube’. Beleefdheidswoorden (‘aub’, ‘even’, ‘alsjeblieft’) en aanspreekvormen (‘hey jesse’, ‘allee’, ‘yo’) maken niet meer uit. Ook een typfout in ‘open’ (‘opne’) wordt herkend.
- ‘de site van colruyt’, ‘de app van spotify’, ‘de youtube van mrbeast’, ‘mrbeast zn kanaal’ en ‘mijn downloads map’ openen de juiste bestemming. Muziek en video’s werken zonder het woord YouTube: ‘speel een liedje van Drake’, ‘zet muziek van Coldplay op’, ‘speel het nummer Blinding Lights’, ‘ik wil filmpjes van honden zien’.
- Jesse doet niets als je niets vraagt. Uitspraken (‘ik speel graag minecraft’, ‘mijn zus is verslaafd aan tiktok’), andere vragen (‘wat moet ik kijken op netflix?’), dingen in huis (‘open de deur’, ‘zet de tv aan’, ‘start de auto’), timers, spelletjes met Jesse zelf en uitdrukkingen (‘zet je beste beentje voor’) blijven in de chat.
- ‘Verwijder de laatste zin’, ‘wis dat’ en ‘verwijder dit gesprek’ sturen niets meer naar de Prullenbak. Daarvoor moet het duidelijk om een bestand gaan, zoals ‘verwijder verslag.pdf uit downloads’. Windows vraagt daarna nog steeds om bevestiging.
- Bij een onbekende naam die alleen het taalmodel als website ziet, of die met ‘de’ of ‘het’ begint, vraagt Jesse eerst: ‘Bedoel je dat ik … moet opzoeken en openen?’. Zeg ‘ja’ om hem te openen of ‘zoek maar’ voor zoekresultaten.

## 0.7.8

- Op een pc met minstens 16 GB werkgeheugen en 8 processorthreads gebruikt Jesse het slimmere Qwen3.5-9B (circa 5,7 GB). Wie al het 4B-model heeft, blijft daarmee chatten. Het 9B-model downloadt ondertussen op de achtergrond en Jesse gebruikt het vanaf de volgende start.
- Bij vragen als ‘wie is MrBeast?’ of ‘wat is Minecraft?’ zoekt Jesse eerst gratis de feiten op Wikipedia op. Het antwoord vermeldt de bron. Zonder internet antwoordt hij zoals voorheen.
- Bij moeilijke vragen, zoals uitleg, rekenwerk of code, denkt Jesse eerst na voordat hij antwoordt. Dat gebeurt met een Vulkan-grafische kaart of in de modus Hoge kwaliteit. Op alleen een processor zou dat minutenlang duren.
- Jesse volgt het gesprek: na ‘wie is IShowSpeed?’ opent ‘open zijn kanaal’ het juiste YouTube-kanaal. Als Jesse zelf iets aanbiedt (‘Wil je dat ik zijn kanaal open?’), voert ‘ja’ dat ook uit.
- ‘Zoek naar …’, ‘google …’ en ‘kan je … opzoeken?’ openen zoekresultaten. ‘Wat kan je allemaal?’ geeft een eerlijk overzicht. Jesse stelt geen functies meer voor die hij niet heeft en vertelt meteen een mop als je erom vraagt.
- Een voorgesteld webadres gebruikt Jesse alleen als het bij je vraag past en de pagina de naam echt noemt. ‘Open mijn bank’ opent dus niet zomaar een willekeurige winkel.
- ‘Open’ met een onbekende naam opent de echte bestemming in plaats van Google-zoekresultaten. ‘Open MrBeast’ opent zijn YouTube-kanaal. Jesse kent nu ruim zestig populaire sites, games en makers, zoals Netflix, TikTok, ChatGPT, Fortnite en IShowSpeed. Voor andere namen stelt het lokale taalmodel een adres voor. Jesse gebruikt dat adres pas als de site echt antwoordt en onthoudt het daarna. Lukt dat niet, dan opent hij direct de beste zoektreffer.
- Jesse begrijpt gewone zinnen beter, zoals ‘ik wil mrbeast kijken’, ‘zet Netflix aan’, ‘laat me TikTok zien’, ‘zoek katten op YouTube’ en ‘ik heb zin in een potje Fortnite’. Het taalmodel mag alleen namen gebruiken die je zelf hebt genoemd.
- Jesse heeft een vrolijkere persoonlijkheid en wisselt zijn antwoorden af. Vaste meldingen hebben meerdere varianten en dezelfde zin komt nooit twee keer achter elkaar. Chatantwoorden zijn iets creatiever.

## 0.7.7

- Webopdrachten uit Chat openen Google Chrome. ‘Open mijn browser’ opent Google en bij ‘open’ met een onbekende naam zoekt Jesse meteen op Google. Een lokale app kun je kiezen met ‘open de app’ en de naam uit het Startmenu.
- De grotere Jesse-cursor wijst de Chrome-werkbalk aan en herkent het proces achter een Chrome-venster. Hij wacht maximaal vijftien seconden op een trage browserstart en blijft na het aanwijzen ongeveer drie seconden zichtbaar.
- Ook de Windows-startoptie voor de broncode opent de werkruimte in Chrome. De wachtwoordkluis heeft aparte knoppen om een website in Chrome te openen en om een inlogformulier in Jesse in te vullen.

## 0.7.6

- Korte namen als ‘drive’, ‘docs’ en ‘maps’ openen de bijbehorende dienst rechtstreeks in Chrome. Deze opdrachten werken ook tijdens het laden van het taalmodel.
- Bij ‘open mail’, ‘open agenda’ en kleine typefouten stelt Jesse een gerichte vraag. Je kunt antwoorden met een naam of nummer en een verkeerde bestemming direct corrigeren met bijvoorbeeld ‘nee, ik bedoel OneDrive’.
- Voor onbekende namen kan Jesse op verzoek Google openen met de opgegeven zoekterm. Bij een lokale schijf of een expliciet gevraagde Windows-app zoekt Jesse op de pc.

## 0.7.5

- De Jesse-cursor verschijnt ook boven andere Windows-vensters bij het openen van programma’s en websites en bij zichtbare klik- en schrijfacties.
- De optie **Jesse-cursor buiten de app tonen** staat standaard aan en wordt lokaal bewaard.

## 0.7.4

- Chat begrijpt onder meer ‘open Roblox op Google’, ‘nee Roblox openen op Google’ en ‘jij doet het voor mij’. Bij een indirecte opdracht kan het lokale model een bestaande open- of zoekactie selecteren.
- Tijd, datum, eenvoudige begroetingen en enkele vragen over de pc krijgen rechtstreeks antwoord.
- Chat kan lokale mappen bekijken, gangbare documenten openen, vensters tonen en benoemde knoppen bedienen. Afsluiten van de pc en verplaatsen naar de Prullenbak vragen bevestiging.
- De titelbalk begint bij de bovenrand. Gebruikersberichten zijn visueel onderscheiden en vetgedrukte tekst en inline code worden opgemaakt.

## 0.7.3

- Grote model-, media- en appdownloads via Jesse gebruiken kleinere delen en maximaal twaalf gelijktijdige bereikverzoeken. Downloads uit oudere versies kunnen worden hervat.
- Foto en compacte chat delen dezelfde modeldownload. Chatberichten wachten op het lokale model terwijl het wordt gedownload.

## 0.7.2

- Jesse opent ook als het oude Windows-signaal nog bestaat. Een tweede start opent het bestaande venster of wacht tot de vorige sessie is afgesloten.
- De installer en de launcher gebruiken dezelfde vergrendeling, zodat Jesse wacht als de installatie nog bezig is.

## 0.7.1

- Jesse kiest een lokaal Qwen3.5-taalmodel op basis van beschikbaar geheugen en schijfruimte.
- Rekensommen en narekeningen gebruiken exacte rekenkunde. Browseropdrachten kunnen verwijzen naar het vorige geopende adres in hetzelfde gesprek.
- Bij een expliciete vraag over de eerdere foto kan Jesse die foto opnieuw bekijken. Fouten bij het starten van het fotomodel worden afzonderlijk gemeld.

## 0.7.0

- **Opnieuw starten** controleert op updates, werkt Jesse indien nodig bij en opent de app opnieuw.
- Jesse heropent het laatst gebruikte gesprek. De herstartknop controleert rechtstreeks op een verse update.
- ‘Open Create a Creature’ opent Roblox-zoekresultaten in Chrome. Onduidelijke korte vervolgvragen krijgen verduidelijking in de chat.

## 0.6.9

- Eigen Jesse-logo voor het venster, de taakbalk, de installer en Chat.
- Websites openen in Google Chrome. Herkende Roblox-spellen starten in Roblox.
- PNG- en JPEG-foto’s blijven zichtbaar in het gesprek. Jesse bekijkt ze met een aanvullend lokaal beeldmodel.
- Drie bewegende bolletjes tonen dat Jesse leest of nadenkt. De chat krijgt ruimte voor een vollediger antwoord.

## 0.6.8

- Jesse tekent zijn eigen titelbalk met slepen, minimaliseren, maximaliseren en sluiten.
- Op Windows staan gesprekken links en zijn de overige schermen samengebracht onder **Werkruimte**.
- Afbeeldingen en andere toolresultaten verschijnen direct in Chat. Een compacte statusregel toont de voortgang zonder automatische schermwissels.

## 0.6.7

- ‘Ga naar Roblox en speel Steal a Creature’ gaat rechtstreeks naar de Windows-actie voor dat spel. Als Windows Roblox niet kan openen, opent Jesse de officiële spelpagina.
- Andere expliciete Roblox-spelnamen worden opgezocht op Roblox.

## 0.6.6

- Onduidelijke korte vervolgvragen krijgen een verduidelijkingsvraag in de Nederlandse chat.
- Apps kan VoiceStudio, AppFlowy, OpenWhispr en Cap achter elkaar installeren en toont de status per app.

## 0.6.5

- Apps-tabblad voor OpenHiggsfield, VoiceStudio, OpenSEO, AppFlowy, OpenWhispr, OpenProject, Cal.diy, Chatwoot en Cap.
- Chat kan de apps direct openen. Zelfgehoste webadressen blijven lokaal bewaard.
- Computer kan de Windows-aanwijzer naar het gekozen element bewegen. Esc annuleert de actie tijdens de beweging.

## 0.6.4

- ‘Ga naar Roblox’ opent de website via Windows, ook terwijl het taalmodel nog opstart.
- Jesse downloadt standaard het 1,6 GB grote DreamShaper LCM-beeldmodel. Een eerder volledig opgehaald Stable Diffusion-model blijft bruikbaar.
- De stand Snel maakt kleinere afbeeldingen met minder rekenstappen. Snel en Automatisch gebruiken de meegeleverde TAESD-decoder.
- Een Windows-afbeeldingsopdracht blijft in het huidige scherm. De activiteit toont één actuele regel tijdens het downloaden en maken.

## 0.6.3

- De actuele versie van Jesse AI staat altijd linksonder in het venster.
- De Windows-installer laat oudere Jesse-snelkoppelingen naar de geïnstalleerde desktopapp doorverwijzen.
- Een oude taakfout blijft bij die taak wanneer je van gesprek wisselt.

## 0.6.2

- De Windows-installer bevat de Stable Diffusion-engine. Jesse gebruikt deze ook als er een andere beeldserver draait.
- De eerste afbeeldingsopdracht downloadt het model automatisch met maximaal vier verbindingen en toont de voortgang bij de taak.

## 0.6.1

- Jesse downloadt het chatmodel in maximaal vier delen tegelijk. De app toont snelheid en geschatte resterende tijd.
- Bij hervatten blijven het bestaande gedeeltelijke bestand en eerder ontvangen delen beschikbaar.

## 0.6.0

- Browser, Windows UI Automation met markering en een DPAPI-wachtwoordkluis.
- Beheer van gecontroleerde downloads voor Stable Diffusion, Whisper, FFmpeg, semantische zoekmodellen en Vulkan.
- Video, instrumentale WAV, transcriptie, PDF en Office-export.
- Projecten, semantisch geheugen, meerstapsworkflows, planning en herstel, systeemvak, WASI-plugins en automatische back-ups.

## 0.5.0

- Enter verstuurt een chatbericht. Shift+Enter voegt een nieuwe regel toe.
- Qwen2.5 0.5B is het standaardmodel op Windows. Jesse stuurt minder oude gesprekscontext mee en toont antwoordtekst sneller zodra die binnenkomt.
- De Windows-app kan ondersteunde programma’s, mappen en websites openen en een screenshot van het hoofdscherm maken.

## 0.4.0

- Jesse start zijn eigen meegeleverde lokale taalmodelengine op Windows.
- Bij de eerste start haalt Jesse automatisch een Qwen-model op, met een kleinere variant voor pc's met minder geheugen of opslagruimte.
- Chat toont de voortgang en wordt beschikbaar zodra het lokale model klaar is.

## 0.3.0

- Jesse controleert op gepubliceerde Windows-updates en installeert een gedownloade update bij het afsluiten.
- Het updatekanaal verifieert een Ed25519-handtekening, de versie, de bestandsgrootte en SHA-256.

## 0.2.1

- Windows gebruikt een vrije lokale poort als de standaardpoort is bezet.
- Een actieve oudere Jesse-sessie levert een aparte melding op als die de gegevensmap bezet houdt.
- Betere opstartdiagnostiek en minder afhankelijkheid van Windows-hardwaredetectie en procesgroepen.

## 0.2.0

- Windows x64-installer met eigen appvenster, meegeleverde Python-runtime en snelkoppelingen.
- Lokaal model instellen vanuit Jesse AI, inclusief Ollama-installatie en downloadstatus.
- Verwijderen via Windows-instellingen met behoud van lokale gebruikersgegevens.

## 0.1.0

- Lokale streaming chat en automatische model- en toolselectie.
- Activiteitenpaneel met pauze, hervatten en centrale stop.
- Zichtbare interne cursor en synchronisatie van navigatie en toolinvoer.
- Documenten, afbeeldingen en spraak via lokale adapters.
- Gesprekken, notities, export en resultaatbestanden.
- Windows-installatiescripts met lichte en grotere modelprofielen.
