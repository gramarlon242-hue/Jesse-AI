# Architectuur

Jesse gebruikt een Python-proces op loopback, SQLite en een interface zonder externe webassets of JavaScript-buildstap. De Windows-app toont die interface in een eigen WebView2-venster. De Go-launcher start de meegeleverde Python-runtime en koppelt het backendproces aan een Windows-jobobject voor het opruimen bij afsluiten. NSIS bouwt het installatiebestand en registreert de snelkoppelingen en verwijderoptie. [WebView2](https://learn.microsoft.com/microsoft-edge/webview2/)

```mermaid
flowchart LR
    UI["Chat en werkruimtes"] --> API["Lokale HTTP-API"]
    API --> DB["SQLite en bestanden"]
    API --> Worker["Taakuitvoerder"]
    Worker --> Models["Ollama of llama.cpp"]
    Worker --> Tools["Documenten, afbeeldingen, spraak"]
    Tools --> Comfy["Lokale ComfyUI"]
    Tools --> Audio["Systeemspraak of FFmpeg"]
    Worker --> DB
    DB --> API
    API --> UI
```

- De chat stuurt een opdracht naar de taakuitvoerder. Expliciete intenties worden rechtstreeks herkend. Waar een opdracht een ondersteunde uitvoer noemt en de intentie minder duidelijk is, kan een lokaal model een geregistreerde tool kiezen. Een model schrijft waar nodig de toolinvoer.
- Eén taakuitvoerder zorgt voor consistente volgorde en beperkt gelijktijdig modelgebruik. SQLite registreert taken, berichten, notities en activiteit. Lopende taken krijgen na een onverwachte herstart de status Onderbroken en kunnen opnieuw worden ingediend.
- De interface leest activiteit via een eventcursor. Hetzelfde navigatie-, invul- en uitvoeringssignaal is zichtbaar in de activiteit en in de virtuele cursor. Automatische navigatie kan uit, en de gebruiker kan deze tijdens zichtbare uitvoering overnemen.
- Toolinvoer is begrensde tekst. Elke tool schrijft naar een taakgebonden bestand. De beeldtool gebruikt alleen een vastgestelde ComfyUI-graaf met ingebouwde nodes. [ComfyUI API](https://docs.comfy.org/development/comfyui-server/comms_routes)
- De Ollama-adapter gebruikt de chat-API met streaming en houdt een gebruikt model drie minuten klaar. De llama.cpp-adapter gebruikt de OpenAI-compatibele streaminginterface op loopback. [Ollama API](https://docs.ollama.com/api/chat) · [llama.cpp](https://github.com/ggml-org/llama.cpp)
- Het eerste geheugen gebruikt handmatige notities, recente conversatiecontext en woordoverlap voor relevante notities. Embeddings vergen een aparte index en een eigen verwijderingspad.

## Runtime- en modelkeuze

| Toepassing | Keuze | Onderbouwing |
| --- | --- | --- |
| Chat en beeldinvoer | Ollama met Qwen3.5 0.8B of 4B | De installatie kiest op RAM en vrije opslag. De modellen zijn verkrijgbaar voor lokale uitvoering. Een kleiner model bespaart tijd en geheugen, met minder betrouwbare redeneer- en toolkeuzes. [Ollama modelcatalogus](https://ollama.com/library/qwen3.5) · [Qwen3.5 4B](https://huggingface.co/Qwen/Qwen3.5-4B) |
| CPU-compatibiliteit | llama.cpp met GGUF | Ondersteunt lokale uitvoering op CPU en verschillende GPU-backends. Voor de smoke- en integratietests draait Qwen2.5 0.5B Q4_K_M op CPU. [llama.cpp](https://github.com/ggml-org/llama.cpp) · [Modelkaart](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF) |
| Afbeeldingen | ComfyUI met SD 1.5 | Een compactere, gedocumenteerde graaf draait op 512×512 en kan op CPU worden getest. Controleer de CreativeML Open RAIL-M-voorwaarden voor distributie en commercieel gebruik. [Modelkaart en licentie](https://huggingface.co/stable-diffusion-v1-5/stable-diffusion-v1-5) |
| Spraak | Windows System.Speech / Linux libflite | Gebruikt een lokaal geïnstalleerde stem. Voor natuurlijkere spraak kan een latere adapter Kokoro ondersteunen. [System.Speech](https://learn.microsoft.com/dotnet/api/system.speech.synthesis.speechsynthesizer) · [Kokoro](https://huggingface.co/hexgrad/Kokoro-82M) |
| Video | Kandidaten voor volgende iteratie | Wan 2.2 heeft lokale workflows en Apache-2.0-gewichten. GPU-geheugen en doorlooptijd moeten per profiel worden gemeten. [Wan2.2](https://github.com/Wan-Video/Wan2.2) |
| Transcriptie | Kandidaat voor volgende iteratie | Faster-Whisper ondersteunt CPU-int8 en GPU-uitvoering. Meet snelheid en Nederlandse herkenning voor standaardinstellingen. [Faster-Whisper](https://github.com/SYSTRAN/faster-whisper) |
