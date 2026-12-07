# pbir_to_pbix_legacy

Convert a Power BI report stored in the enhanced PBIR format back to a legacy-layout `.pbix` for Power BI Report Server.

## Description

A `.pbix` can contain either the enhanced PBIR report definition (`Report/definition/`) or the legacy report layout (`Report/Layout`). Our Report Server accepted the embedded data model but failed when it tried to read the enhanced report layout.

Microsoft documents how to recover a copy from before the format change. If you have that copy, start there. This experimental converter is an option when you only have the enhanced PBIR version.

[Microsoft Learn: Convert existing reports to PBIR and recover backups](https://learn.microsoft.com/en-us/power-bi/developer/projects/projects-report#convert-existing-report-to-pbir)

The original script was generated using GLM-3.5-Flash max. It reconstructs the legacy report layout from the PBIR JSON files and repackages it as a `.pbix`.

## Usage

You need Python 3. The script uses the Python standard library.

1. **Make a copy** of the original `.pbix` and change the copy's extension to `.zip`. On Windows, enable **View > Show > File name extensions** in File Explorer so the copy ends in `.zip`.
2. Right-click the ZIP and choose **Extract All**. Extract the **entire archive**. The folder you pass to the script must contain `[Content_Types].xml`, `Report/definition/report.json`, and, for reports with an embedded model, `DataModel`. Use the folder containing those items directly.
3. Run the converter. Give it a new output filename. It refuses to overwrite an existing file.

   ```text
   python3 pbir_to_legacy.py <extracted_pbix_folder> <new_output.pbix>
   ```

   We used the following PowerShell command from Downloads after extracting a ZIP copy of `CapexSpendAnalysis.pbix` into the `CapexSpendAnalysis` folder:

   ```powershell
   python3 .\pbir_to_legacy.py .\CapexSpendAnalysis .\CapexSpendAnalysis-RS-fixed.pbix
   ```

   If Windows uses the Python launcher, substitute `py -3` for `python3`.

4. Open the new `.pbix` in **Power BI Desktop for Report Server** using the release that matches your server. Compare the report with the original before uploading it to the Report Server web portal.

The output contains a reconstructed `Report/Layout` and the original `DataModel` when present. To inspect the output, open a ZIP copy of it in File Explorer.

## Changes in this fork

- **Resolve nested table references.** Recursively collect `SourceRef` entries from visual fields and sort expressions before assigning query aliases. This fixes the `KeyError` we hit while converting a visual in `CapexSpendAnalysis`.
- **Preserve embedded data models.** Copy `DataModel` into the new PBIX when the source contains one.
- **Package the report on Windows without a fixed temp folder.** Write the legacy layout and content types directly into the ZIP, use forward slashes in archive paths, and exclude the enhanced `Report/definition/` directory.
- **Protect the output.** Check that the input points to an extracted PBIR report, refuse to overwrite existing output, and remove an incomplete output if packaging fails.

## Limitations

This is an experimental converter. It omits **page-level filters and custom visual interactions**. Restore those in Power BI Desktop for Report Server as needed. Compare totals, filters, bookmarks, and drillthrough against the original before sharing the converted report. A successful upload confirms the server accepts the package. Comparing the reports confirms whether the conversion preserved the behavior you need.
