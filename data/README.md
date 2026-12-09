# MIA synthetic development dataset

This dataset is intended for prototype development, demonstration and automated testing.

All resident profiles, names, room numbers, voice preferences, activity schedules, locations, menus and personal appointments are fictional.

The activity catalogue is informed by aggregated qualitative user research. Individual research findings and participant references are maintained separately and are not distributed with this dataset.

## Dataset contents

- `residents.json`: 3 synthetic resident profiles.
- `activities.json`: 38 shared and personal activities.
- `meals.json`: 14 meal entries.
- `dialogue_examples.json`: 8 synthetic dialogue examples.

Weekday integers follow the Python convention (Monday=0).

The importer materializes one seven-day period. Recurring schedules are not yet implemented.

Profile interests and test scenarios are development metadata. Dialogue target intents may describe planned functionality.

No real resident records, transcripts, device credentials or clinical data are included.