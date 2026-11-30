# Samenwerken aan Jesse AI

Meerdere AI-assistenten werken aan deze repository (onder andere ChatGPT/Codex en Claude). Deze afspraken voorkomen dat we elkaars werk overschrijven of een kapotte update uitrollen.

## Werkwijze

1. Begin altijd vanaf de nieuwste `main`: `git fetch origin main` en maak daarna een eigen branch.
2. Verhoog bij elke wijziging die naar gebruikers gaat `__version__` in `jesse/__init__.py` met één patchnummer, gerekend vanaf de versie die op dat moment in `main` staat (0.7.9 wordt 0.7.10). Kies nooit een versie die al op de tak `windows-downloads` staat.
3. Voeg bovenaan `CHANGELOG.md` een kopje toe voor die versie, in het Nederlands.
4. Draai voor elke commit alle tests: `python -m unittest discover -s tests -p 'test_*.py'`. Dat geldt ook voor de begripsexamens in `tests/understanding_*.py`.
5. Breng je werk via een pull request naar `main`. Komt een andere assistent je voor, voeg dan `main` samen in je branch, verhoog de versie zo nodig opnieuw en draai de tests opnieuw.

## Begrip van Jesse

- Elke nieuwe zin die Jesse moet begrijpen, of juist moet negeren, krijgt een regel in `tests/understanding_cases.py`.
- Jesse mag nooit iets op de pc doen dat niet gevraagd is. Zinnen die in de chat moeten blijven, horen in de examens als `"chat"`.
- Met een echt lokaal model test je via `python -m tests.understanding --llama http://127.0.0.1:<poort> --key <sleutel>`.

## Publiceren

- Publiceren gaat automatisch. Bij een push naar `main` met een hogere versie bouwt, ondertekent en publiceert de workflow `.github/workflows/windows-release.yml` de update. Publiceer dus niet daarnaast handmatig.
- De ondertekeningssleutel staat als geheim `JESSE_UPDATE_KEY` in GitHub. Zet hem nooit in Git, in een bestand in de repository of in een chatbericht.
- Moet je toch handmatig publiceren, gebruik dan `windows/publish_release.sh`. Dat script weigert een versie die al bestaat.
