# Beveiliging

Windows-computeracties verwerken alleen expliciete chatopdrachten. Jesse gebruikt een vaste lijst voor programma’s en mappen, aanvaardt alleen HTTP- en HTTPS-adressen voor het openen van websites en maakt een schermopname uitsluitend na een expliciete opdracht. De opname blijft lokaal en verschijnt als bestand in de chat.

Vanaf de Windows-versie 0.3.0 controleert de desktop-launcher het publieke updatekanaal op GitHub. De launcher accepteert uitsluitend manifesten met een geldige Ed25519-handtekening, haalt het pakket op uit een onveranderlijke repositorycommit en controleert grootte en SHA-256 vóór de start van het installatiebestand. Updates worden alleen toegepast voor numeriek nieuwere versies. De updater verstuurt geen gesprekken of modelgegevens.

Jesse is een lokale toepassing voor één vertrouwde Windows- of Linux-gebruiker. De HTTP-server bindt alleen aan IPv4-loopback. API-verzoeken gebruiken een sessietoken en een gecontroleerde Host- en Origin-header. Er is geen CORS-toegang voor andere websites. Model- en toolinhoud wordt als tekst weergegeven. HTML-downloads ontsnappen modeltekst en worden als bijlage verstuurd.

De modeladapter kan uitsluitend verbinden met Ollama of de geconfigureerde localhost-poort van llama.cpp. De applicatie schakelt HTTP-proxy's en redirects voor deze verbindingen uit en sluit Ollama-catalogusitems met een externe provider of cloudtag uit. Wanneer het Windows-startscript zelf Ollama start, schakelt het Ollama-cloudfuncties uit. De beeldadapter gebruikt de vooraf ingestelde ComfyUI-loopbackpoort en een vaste workflow. Lokale providerprocessen en hun modellen vallen binnen de vertrouwensgrens. Zorg dat ComfyUI alleen lokale ingebouwde nodes heeft voor de bedoelde workflow. Downloads verlopen via de installer, de gekozen modelruntime of handmatige setup.

Het model kan alleen een beschikbare toolnaam en tekst voorstellen. De uitvoerder bepaalt de toegestane functies en bestandsnamen. Bestandsuploads accepteren begrensde TXT-, PNG- en JPEG-invoer. De applicatie voert geen modelgegenereerde shellcommando's of scripts uit.

SQLite en de resultaatbestanden staan in de gegevensmap van de gebruiker. De eerste versie bevat geen kluis of eigen databaseversleuteling. Gebruik de toegangsrechten en schijfversleuteling van het besturingssysteem voor lokale bescherming. De noodstop annuleert Jesse-taken. Een reeds aangeroepen engine kan nog kort doorwerken. Oudere ComfyUI-versies kunnen een lopende generatie buiten Jesse afronden.
