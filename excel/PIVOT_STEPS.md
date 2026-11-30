# Add a PivotTable and PivotChart (about 10 minutes)

You will build one PivotTable and one PivotChart on the `Postings` sheet of
`exports/job_market_summary.xlsx`: postings by role family and seniority, with a remote slicer.

## 0. Make your own copy (1 minute)

`analysis/export_bi.py` overwrites `exports/job_market_summary.xlsx` every time it runs.
Open it, then File > Save As > save it somewhere else, for example `Documents\job_market_pivots.xlsx`.
Work in the copy.

## 1. Insert the PivotTable (2 minutes)

1. Go to the `Postings` sheet and click any cell inside the table.
2. Insert > **PivotTable** > From Table/Range.
3. Table/Range should already say `tblPostings`. Leave **New Worksheet** selected. OK.
4. Rename the new sheet `Pivot` (double-click the tab).

Using the table name instead of a range like `A1:M18350` means the pivot picks up new rows if you
paste more data into the table later.

## 2. Lay out the fields (2 minutes)

In the PivotTable Fields pane, drag:

- `role_family` to **Rows**
- `seniority` to **Columns**
- `posting_id` to **Values**. It shows as "Count of posting_id" because the column is text.

Check (2026-11-29 export): the Grand Total in the bottom right is **32,528**. The Analytics row total is **4,649**,
and Analytics / Entry level is **233**.

Optional: Excel sorts seniority alphabetically. To show Intern, Entry level, Mid / unspecified, Senior,
right-click the `Intern` header > Move > Move "Intern" Left.

## 3. Show the mix as percentages (1 minute)

1. Right-click any number in the pivot > **Show Values As** > **% of Row Total**.
2. Each row now adds to 100%. Check: Analytics is 5.0% Entry level, 6.3% Intern, 38.5% Mid / unspecified,
   50.1% Senior. ML / AI is 2.0% Entry level.

To compare, drag `posting_id` into Values a second time and leave that one as a count.

## 4. Add a slicer (2 minutes)

1. Click inside the pivot. PivotTable Analyze > **Insert Slicer** > tick `is_remote` > OK.
2. Click `1` in the slicer to see remote postings only.
   Switch the values back to counts for a moment: the Grand Total is **5,273** and Analytics is **635**.
3. Click the clear-filter icon (funnel with an X) on the slicer to go back to all postings.

`is_remote` is 1 for remote and 0 for not remote. To make that clear, right-click the slicer >
Slicer Settings > Header > Caption: "Remote (1 = yes)".

## 5. Insert the PivotChart (2 minutes)

1. Click inside the pivot. PivotTable Analyze > **PivotChart**.
2. Pick Bar > **100% Stacked Bar** > OK.
3. Click the chart title and type "Seniority mix of data-role postings by role family".
4. The slicer filters the chart too. Click `1` to see the remote mix.

## Result

The pivot is built on the Excel Table, not a fixed range, so it grows with the data. Values shown as
% of row total give the seniority mix per role family. On the 2026-11-29 export only 8.9% of the 32,528
data-role postings are entry level or intern, and data science has the highest share at 15.2%.

## If something looks wrong

- Totals far above 32,528: you counted a column from the `Skill demand` sheet, or built the pivot on a
  range that includes the header twice. Rebuild from `tblPostings`.
- Count of `days_open` is 2,760, not 32,528: that is expected. COUNT skips blanks, and days_open is only
  filled for closed postings.
- The Headline checks sheet shows `#NAME?` in the XLOOKUP rows: your Excel is older than Excel 2021.
  The INDEX/MATCH row gives the same number.
