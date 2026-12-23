# TODO

## Ziele

- Zeiträume, Vergleiche und Prognose als echte Entitäten, ohne die Datenbank wachsen zu lassen
- Dieselben Zahlen wie im Energie-Dashboard

## Als Nächstes

- Test in einer echten Instanz mit mehreren Quellen: Werte mit dem Energie-Dashboard vergleichen
- Nach dem Test: Version 0.1.0 mit Datum in beide Changelogs eintragen und als GitHub-Release veröffentlichen
- Auf GitHub Beschreibung und Topics setzen, damit die Marketplace-Prüfung besteht

## Ideen

- Weniger Sensoren je Quelle: Vergleichswerte wahlweise nur als Attribute des Zeitraums
- Hinweis bei der Einrichtung, wenn die Preis-Entität keine Langzeitstatistik hat
- Preisliste mit „gültig ab“, um einen vergessenen Tarifwechsel nachzutragen
- Wochenbeginn am Sonntag
- Mehrere Quellen in einem Durchgang anlegen
- Vergleich mit einem frei gewählten Zeitraum

## Offene Fragen

- Reichen 14 Tage als Mindestbasis für den Prognosefaktor, oder soll das einstellbar sein?
