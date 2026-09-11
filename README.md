# pbir_to_pbix_legacy
Convert experimental .pbir format back to .pbix legacy.

## Description
When you accidentaly open a report with Power BI Desktop and convert it to the new format, you cannot go back:

https://learn.microsoft.com/en-us/power-bi/developer/projects/projects-report?tabs=v2%2Cdesktop#pbir-considerations-and-limitations

> Once a report is converted from PBIR-Legacy to PBIR, it isn't possible to roll it back. [...].

This script, generated using GLM-3.5-Flash max, attempts to convert it back to the legacy format. It's not perfect, but it may save you some time.

## Usage
1. Extract the report to a folder.
2. `python3 pbir_to_legacy.py </path/to/pbir_dir> <output.pbix>`
