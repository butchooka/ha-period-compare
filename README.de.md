# Zeitraumvergleich für Home Assistant

[English](README.md) · **Deutsch**

Wie viel Solarstrom gab es dieses Jahr, verglichen mit dem Vorjahr bis zum selben Tag? Und wie viel wird es am Jahresende sein? Zeitraumvergleich beantwortet das für jeden Sensor mit Langzeitstatistik, und zwar als echte Entitäten. Sie funktionieren in Automationen, Templates und jeder Karte.

![Dashboard mit nativen Karten: dieses Jahr, dieser Monat und ein Rückblick](docs/images/dashboard.de.png)

## Funktionen

- **Zeiträume:** heute, gestern, Woche, Monat, Quartal, Jahr, Abrechnungsjahr und rollierend 7, 30 oder 365 Tage. Nur Ausgewähltes wird angelegt.
- **Vergleiche:** mit der Vorperiode, mit demselben Zeitraum im Vorjahr oder mit dem Mittel aller früheren Jahre. Laufende Zeiträume werden bis zum selben Tag und zur selben Stunde verglichen. Zu jedem Vergleich gibt es den anderen Wert, die Änderung und die Änderung in Prozent.
- **Prognose** für die laufende Woche, den Monat, das Quartal oder das Jahr. Änderungen an der Anlage lassen sich mit Datum eintragen, zum Beispiel neue Solarmodule. Die Zeit davor und danach wird dann getrennt berechnet.
- **Zähler und Messwerte:** Zähler wie Strom, Gas oder Wasser werden addiert. Messwerte wie eine Temperatur bekommen Mittelwert, Minimum und Maximum.
- **Geldwert:** fester Preis oder Preis-Entität. Hat die Entität eine Langzeitstatistik, zählt für jede Stunde der damalige Preis.
- **Zielwerte** mit Zielerreichung in Prozent.
- **Extremwerte:** höchster und niedrigster Tag oder Monat, Rekordtag und Rekordmonat, jeweils mit Datum.
- **Dieselben Zahlen wie das Energie-Dashboard,** weil beide dieselbe Statistik verwenden.
- **Fehler der Quelle:** Verliert ein Gerät seinen Gesamtwert und bekommt ihn später wieder, zählen diese unmöglichen Sprünge nicht mit. Ein Hinweis nennt sie.
- **Keine wachsende Datenbank:** Die Sensoren haben keine eigene Statistik, ihre Attribute werden nicht aufgezeichnet.
- Einrichtung vollständig über die Oberfläche, mit Vorschau aller Werte. Deutsch und Englisch.

![Die drei Schritte der Einrichtung](docs/images/setup.de.png)

## Voraussetzungen

- Home Assistant 2026.12 oder neuer
- Eine Quelle mit Langzeitstatistik. Das ist jeder Sensor mit Zustandsklasse, auch externe Statistiken sind möglich.

<!-- ha-marketplace:exclude-start -->
## Installation

[![Home Assistant öffnen und das Repository im Marketplace anzeigen.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=butchooka&repository=ha-period-compare&category=integration)

1. Den Knopf oben anklicken. Oder **Marketplace** > **Über Link hinzufügen** öffnen und `https://github.com/butchooka/ha-period-compare` eingeben.
2. **Installieren** wählen.

**Manuell:** Den Ordner `custom_components/period_compare` in den Ordner `custom_components` der eigenen Konfiguration kopieren und Home Assistant neu starten.
<!-- ha-marketplace:exclude-end -->

## Konfiguration

[![Home Assistant öffnen und die Einrichtung starten.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=period_compare)

**Einstellungen** > **Geräte & Dienste** > **Integration hinzufügen** öffnen und **Zeitraumvergleich** wählen. Jede Quelle wird ein eigener Eintrag, alle ihre Sensoren liegen gesammelt unter einem Gerät. In der Helferliste erscheinen sie nicht.

Für eine weitere Quelle an derselben Stelle **Zeitraumvergleich** öffnen und einen Eintrag hinzufügen.

| Option | Standard | Bedeutung |
| --- | --- | --- |
| Quelle | | Jede Langzeitstatistik |
| Name | Name der Quelle | Wird Teil aller Entitäts-IDs |
| Zeiträume | Dieser und letzter Monat, dieses und letztes Jahr | Jeder wird ein Sensor |
| Vergleichen mit | Vorperiode, Vorjahr | Bei Jahren ist beides dasselbe und wird nur einmal angelegt |
| Sensoren je Vergleich | Alle | Anderer Wert, Änderung, Änderung in Prozent |
| Sprünge in der Statistik mitzählen | Aus | Nur wenn es welche gibt |
| Prognose | Ein | Nur bei Zählern |
| Änderungen an der Anlage | Keine | Datum jeder Änderung |
| Zusätzliche Sensoren | Keine | Durchschnitte, Extremwerte und Rekorde |
| Abrechnungsjahr | 1. Januar | Nur wenn ein Abrechnungsjahr ausgewählt ist |
| Preis | Keiner | Fest oder aus einer Entität |
| Zielwerte | Keine | Eine Zahl je Zeitraum |

Alles lässt sich später ändern: unter **Geräte & Dienste** den **Zeitraumvergleich** öffnen und das Zahnrad des Eintrags wählen. Abgewählte Sensoren werden entfernt. Nach einem Gerätewechsel im Menü des Eintrags **Neu konfigurieren** wählen und die neue Quelle angeben. Alle Entitäts-IDs bleiben gleich.

### Entitäts-IDs

Sie folgen in jeder Sprache demselben Schema:

| Beispiel | Wert |
| --- | --- |
| `sensor.solar_year_to_date` | Dieses Jahr bis jetzt |
| `sensor.solar_year_to_date_previous_year` | Vorjahr bis zum selben Tag und zur selben Stunde |
| `sensor.solar_year_to_date_previous_year_change` | Unterschied |
| `sensor.solar_year_to_date_previous_year_change_percent` | Unterschied in Prozent |
| `sensor.solar_year_forecast` | Erwartete Summe dieses Jahres |
| `sensor.solar_last_month_highest_day` | Bester Tag des letzten Monats, Datum als Attribut |

### Beispiel

Nachricht am ersten Tag jedes Monats:

```yaml
triggers:
  - trigger: time
    at: "07:00:00"
conditions:
  - condition: template
    value_template: "{{ now().day == 1 }}"
actions:
  - action: notify.send_message
    target:
      entity_id: notify.example_phone
    data:
      message: >
        Solar im letzten Monat: {{ states('sensor.solar_last_month', with_unit=True) }},
        {{ states('sensor.solar_last_month_previous_year_change_percent') }} %
        gegenüber dem Vorjahr.
```

### So funktioniert die Prognose

`bisher + Rest des Vorjahres × (bisher ÷ Vorjahr bis zum selben Tag)`

- Der Faktor beruht auf mindestens 14 Tagen, damit die ersten Tage eines Jahres nicht alles entscheiden.
- Nach einer Änderung an der Anlage wird das Vorjahr an diesem Datum geteilt. Jeder Teil bekommt den Faktor, der zu ihm passt.
- Ohne vollständige Vorjahresdaten und in den ersten sieben Tagen nach einer Änderung gibt es keine Prognose. Das Attribut `reason` nennt den Grund.
- Über die Attribute `so_far`, `previous_year_rest` und `factor` lässt sich das Ergebnis von Hand nachrechnen.

### Alte Preise bei einem Tarifwechsel behalten

Ist der Preis ein Zahlen-Helfer, hilft ein Template-Sensor davor. Home Assistant zeichnet dann den Verlauf auf, und frühere Zeiträume behalten ihren damaligen Preis:

1. **Einstellungen** > **Geräte & Dienste** > **Helfer** > **Helfer erstellen** > **Template** > **Sensor** öffnen.
2. Zustand: `{{ states('input_number.example_price') | float }}`
3. Maßeinheit: zum Beispiel `EUR/kWh`. Zustandsklasse: **Messung**.
4. Den neuen Sensor hier als Preis-Entität auswählen.

Den Zahlen-Helfer an dem Tag ändern, ab dem der neue Preis gilt. Für Stunden vor dem ersten aufgezeichneten Preis gilt dieser erste Preis.

### Sonderfälle

- **Stunden:** Die Sensoren werden einmal je Stunde aktualisiert, sobald die Statistik dieser Stunde vorliegt.
- **Wochen** beginnen am Montag und werden mit der Woche 52 Wochen früher verglichen, damit die Wochentage zusammenpassen.
- **Der 29. Februar** hat in anderen Jahren kein Gegenstück. Ein Tag, den es in einem kürzeren Monat nicht gibt, zählt als dessen Ende.
- **Daten beginnen später:** Gab es eine Quelle nicht während des ganzen anderen Zeitraums, gibt es keinen Vergleich. Das Attribut `data_complete` ist dann `false`.
- **Sprünge:** Eine Stunde mit mehr als 50 kWh oder 20 m³ zählt nicht mit, wenn sie außerdem mindestens 20-mal so groß ist wie jede normale Stunde. Nach einer Datenlücke gilt der Durchschnitt je Stunde. Welche Stunden das sind, steht unter **Einstellungen** > **System** > **Reparaturen**.
- **Korrigierte Statistik** erscheint nach der nächsten Nacht oder nach dem Neuladen des Eintrags.

## Bekannte Einschränkungen

- Die laufende Stunde ist nicht enthalten.
- Statistiken ohne Summe oder Mittelwert, zum Beispiel eine Windrichtung, werden nicht unterstützt.
- Eine Preis-Entität ohne Langzeitstatistik, zum Beispiel ein Zahlen-Helfer, gilt mit ihrem aktuellen Wert für alle Zeiträume. [Ein Template-Sensor löst das.](#alte-preise-bei-einem-tarifwechsel-behalten)

## Lizenz

[MIT](LICENSE)
