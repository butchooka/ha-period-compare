# Period Compare for Home Assistant

**English** · [Deutsch](README.de.md)

How much solar power did you produce this year, compared with last year until the same day? What will it be at the end of the year? Period Compare answers this for any sensor with long-term statistics, and the answers are real entities. Use them in automations, templates, and every card.

![Dashboard with native cards: this year, this month, and a look back](docs/images/dashboard.en.png)

## Features

- **Periods:** today, yesterday, week, month, quarter, year, billing year, and rolling 7, 30, or 365 days. Only what you select is created.
- **Comparisons:** with the previous period, with the same period of the previous year, or with the average of all previous years. Running periods are compared up to the same day and hour. Each comparison has the other value, the change, and the change in percent.
- **Forecast** for the running week, month, quarter, or year. You can enter the date of a change, for example new solar panels. The time before and after it is then calculated separately.
- **Counters and measurements:** counters such as energy, gas, or water are added up. Measurements such as temperature get an average, a minimum, and a maximum.
- **Money:** a fixed price or a price entity. If the entity has long-term statistics, each hour uses the price of that hour.
- **Targets** with the percentage reached.
- **Extremes:** highest and lowest day or month, record day, and record month, each with its date.
- **Same numbers as the energy dashboard,** because both use the same statistics.
- **Errors of the source:** if a device loses its total and gets it back later, these impossible jumps do not count. A message lists them.
- **No growing database:** the sensors have no statistics of their own, and their attributes are not recorded.
- Set up completely in the user interface, with a preview of all values. English and German.

![The three steps of the setup](docs/images/setup.en.png)

## Requirements

- Home Assistant 2026.12 or newer
- A source with long-term statistics. That is every sensor with a state class, and also external statistics.

<!-- ha-marketplace:exclude-start -->
## Installation

[![Open your Home Assistant instance and open a repository in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=butchooka&repository=ha-period-compare&category=integration)

1. Select the button above. Or open **Marketplace** > **Add from link** and enter `https://github.com/butchooka/ha-period-compare`.
2. Select **Install**.

**Manual installation:** copy the folder `custom_components/period_compare` into the folder `custom_components` of your configuration, and restart Home Assistant.
<!-- ha-marketplace:exclude-end -->

## Configuration

[![Open your Home Assistant instance and start setting up a new integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=period_compare)

Go to **Settings** > **Devices & services** > **Add integration**, and select **Period comparison**. Each source becomes an entry of its own, and all its sensors are grouped under one device. They do not show up in the list of helpers.

To add another source, open **Period comparison** in the same place and add an entry.

| Option | Default | Meaning |
| --- | --- | --- |
| Source | | Any long-term statistic |
| Name | Name of the source | Becomes part of all entity IDs |
| Periods | This and last month, this and last year | Each one becomes a sensor |
| Compare with | Previous period, previous year | For years, both are the same and only created once |
| Sensors per comparison | All | Other value, change, change in percent |
| Count the jumps in the statistics | Off | Only if there are any |
| Forecast | On | Only for counters |
| Changes of the installation | None | Date of each change |
| Additional sensors | None | Averages, extremes, and records |
| Billing year | 1 January | Only if a billing year is selected |
| Price | None | Fixed or from an entity |
| Targets | None | One number per period |

You can change everything later: open **Period comparison** under **Devices & services** and select the gear icon of the entry. Sensors you deselect are removed. After replacing a device, select **Reconfigure** in the menu of the entry and choose the new source. All entity IDs stay the same.

### Entity IDs

They follow a fixed pattern in every language:

| Example | Value |
| --- | --- |
| `sensor.solar_year_to_date` | This year until now |
| `sensor.solar_year_to_date_previous_year` | Last year until the same day and hour |
| `sensor.solar_year_to_date_previous_year_change` | Difference |
| `sensor.solar_year_to_date_previous_year_change_percent` | Difference in percent |
| `sensor.solar_year_forecast` | Expected total of this year |
| `sensor.solar_last_month_highest_day` | Best day of last month, date as attribute |

### Example

Send a message on the first day of a month:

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
        Solar last month: {{ states('sensor.solar_last_month', with_unit=True) }},
        {{ states('sensor.solar_last_month_previous_year_change_percent') }} %
        compared with the previous year.
```

### How the forecast works

`so far + rest of last year × (so far ÷ last year until the same day)`

- The factor is based on at least 14 days, so the first days of a year do not decide everything.
- After a change of the installation, last year is split at that date. Each part gets the factor which belongs to it.
- There is no forecast without complete data of the previous year, or within seven days after a change. The attribute `reason` tells you why.
- The attributes `so_far`, `previous_year_rest`, and `factor` let you check the result by hand.

### Keep old prices when the tariff changes

If the price is a number helper, wrap it in a template sensor. Home Assistant then records its history, and earlier periods keep their earlier price:

1. Go to **Settings** > **Devices & services** > **Helpers** > **Create helper** > **Template** > **Sensor**.
2. State: `{{ states('input_number.example_price') | float }}`
3. Unit: for example `EUR/kWh`. State class: **Measurement**.
4. Select the new sensor as the price entity here.

Change the number helper on the day the new price starts. Hours before the first recorded price use that first price.

### Special cases

- **Hours:** the sensors are updated once per hour, as soon as the statistics of that hour exist.
- **Weeks** start on Monday and are compared with the week 52 weeks earlier, so the weekdays match.
- **29 February** has no counterpart in other years. A day which does not exist in a shorter month counts as the end of that month.
- **Data starts later:** if a source did not exist for all of the other period, there is no comparison. The attribute `data_complete` is `false`.
- **Jumps:** an hour with more than 50 kWh or 20 m³ does not count if it is also at least 20 times larger than every normal hour. After a gap in the data, the average per hour is used. **Settings** > **System** > **Repairs** shows which hours these are.
- **Corrected statistics** show up after the next night, or when you reload the entry.

## Known limitations

- The current hour is not included.
- Statistics without a sum or an average, such as wind direction, are not supported.
- A price entity without long-term statistics, such as a number helper, uses its current value for all periods. [A template sensor solves this.](#keep-old-prices-when-the-tariff-changes)

## License

[MIT](LICENSE)
