Sluit Jesse volledig af, ook via het pictogram in het systeemvak, en voer **JesseAI-Setup-x64.exe** onder Assets uit. Gesprekken, geheugen en modellen blijven behouden.

**Eenmalige overstap:** gebruik je 0.7.19 of ouder, installeer deze herstelversie één keer handmatig. Die oude apps kunnen de nieuwe ondertekening niet herkennen. Vanaf de herstelversie worden volgende updates weer automatisch opgehaald; ze worden na sluiten geïnstalleerd. Met **Opnieuw starten** controleert Jesse meteen op een update en opent hij opnieuw.

GitHub Actions bouwt en ondertekent nieuwe versies automatisch. Jesse controleert het certificaat, de vaste release-workflow op main, de repository-identiteit, het transparantielog en de inhoud van de update. Een losse geheime ondertekeningssleutel is niet meer nodig. De installer zelf heeft geen Microsoft Authenticode-certificaat.

De complete wijzigingen staan in [CHANGELOG.md](https://github.com/gramarlon242-hue/Jesse-AI/blob/main/CHANGELOG.md).
