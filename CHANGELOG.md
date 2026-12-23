# Changelog

**English** · [Deutsch](CHANGELOG.de.md)

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

First version for testing, planned as 0.1.0.

### Added

- Sensors for 15 periods, from today to the last 365 days, calculated from long-term statistics
- Comparisons with the previous period, the previous year, and the average of all previous years
- Forecast for running periods, with separate treatment of changes to the installation
- Monetary values from a fixed price or a price entity, including its history
- Targets, averages per day, highest and lowest days and months, and records
- Setup, options, and change of the source in the user interface, with a preview of all values
- Impossible jumps of a counter do not count, and a repair issue lists them
- Listed as an integration with one entry and one device per source, so the sensors do not fill the list of helpers
- Repair issue when the source disappears or no longer fits
- English and German
