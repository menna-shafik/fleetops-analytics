# Power BI model

| File | What it is |
|---|---|
| `model/*.csv` | The star schema exported from the warehouse — 5 dimensions, 5 facts, 1 reference table, and the repeat-repair fact computed in SQL |
| `DAX_measures.md` | Every measure, grouped by question, with the reasoning behind the non-obvious ones |
| `BUILD_GUIDE.md` | Load, relate, measure, theme, and lay out the four report pages — 30–45 minutes |
| `theme.json` | Power BI theme using the colour-vision-validated palette from the rest of the project |

Refresh the CSVs after changing anything upstream:

```bash
python -m src.fleetops.pipeline
python scripts/export_powerbi_model.py
```

A `.pbix` is a binary Power BI Desktop artefact and cannot be generated outside
the application, which is why the model and the build steps are version
controlled instead of a binary that would go stale silently.
