# What entry-level data jobs ask for: first findings

Snapshot of 2026-11-22. One day of data, so nothing here is a trend. Every number comes from `analysis/findings.py` (saved in `analysis/findings_numbers.json`).

**What was analyzed.** 221,476 postings from 2,308 companies. After the fixes below, 8,976 postings in four role families: Analytics, Data science, ML / AI and Data engineering. 7,205 of them have a description. Entry level means entry-level and intern titles together: 883 postings, or 9.8% of the four families.

## Headline findings

**1. Each role family wants a different first skill** (entry-level and intern postings with a description; figure 1).

- Analytics (n=138): SQL 54%, Python 51%, Excel 47%, stakeholder work 46%, dashboards 38%, Power BI 30%, Tableau 28%.
- Data engineering (n=42): SQL 88%, Python 74%, ETL and pipelines 71%, data quality 52%, dbt 31%.
- ML / AI (n=332): Python 83%, machine learning 79%, LLMs and GenAI 60%, PyTorch 49%, model deployment 37%.
- Data science (n=236): Python 85%, statistics 72%, finance 68%. The finance share is a warning sign. 153 of the 236 (65%) are quant trading or research titles, and 96% of those mention finance. The 83 other data science postings ask for Python 82%, statistics 75%, machine learning 67%, SQL 64% and R 37%.

These lists pick the most telling skills from each family's top ten; figure 1 has the full order.

![Entry-level skills by family](figures/fig1_entry_skills_by_family.png)

**2. Entry-level postings lean on tools. Senior postings lean on cloud, production and people** (figure 2). This compares the share of entry-level postings (n=748) that mention a skill with the share of senior postings (n=3,697). Senior shares are re-weighted to the same mix of role families. Only skills with at least 30 postings on each side count (34 of 44 skills).

- More common in entry-level postings: Excel 2.48x (13.4% vs 5.4%), NLP 1.79x, computer vision 1.67x, PyTorch 1.59x (23.1% vs 14.5%), finance 1.58x (mostly the quant internships), Power BI 1.44x.
- More common in senior postings: experimentation 0.32x (4.1% vs 13.1%), Azure 0.45x, stakeholder work 0.47x (25.0% vs 53.7%, so senior postings ask for it 2.15 times as often), Docker and Kubernetes 0.49x, model deployment 0.54x (20.1% vs 36.9%), AWS 0.57x.
- About the same: machine learning 0.99x (56.7% vs 57.2%). SQL is 0.77x (34.0% vs 44.1%).

![Entry vs senior skills](figures/fig2_entry_vs_senior_skills.png)

**3. "SQL plus Excel" and "SQL plus dbt" are two different jobs** (all 7,205 described postings; figure 3). SQL appears in 2,649 postings (36.8%). Of those, 10.1% also ask for Excel and 19.1% ask for dbt. Only 11 postings ask for both Excel and dbt (Excel: 439 postings, dbt: 537).

- Next to Excel, SQL comes with BI tools. SQL+Excel postings (n=256) against SQL+dbt postings (n=494): Power BI 44.9% vs 12.2%, Tableau 48.8% vs 24.3%, R 26.6% vs 9.1%.
- Next to dbt, SQL comes with a cloud stack: Snowflake 52.2% vs 9.0%, Airflow 44.7% vs 1.6%, AWS 45.6% vs 9.4%, Git 38.1% vs 6.6%.
- The strongest pairs overall (at least 100 postings) are Power BI with Tableau (311 postings, 8.6 times more often than chance), Looker with Tableau (8.3x), and causal inference with experimentation (6.8x).

![SQL with Excel vs dbt](figures/fig3_sql_excel_vs_dbt.png)

**4. Entry-level demand is spread thin, and the biggest posters hire interns** (figure 4). There are 826 open entry-level and intern postings at 377 companies. The top 10 companies hold only 16.3% of them.

- Bosch Group leads with 21 (20 of them interns), then Waymo with 20 (all interns) and Jump Trading with 16 (all interns).
- Quant firms make up 5 of the top 12: Jump Trading, IMC, Tower Research Capital, DV Trading and Point72.
- Among the top 15, NielsenIQ (10) and Celonis (7) post the most full-time entry-level roles.

![Top companies](figures/fig4_top_companies_entry.png)

**5. Postings that closed had been up a median of 47 days** (figure 5). 441 postings with a posted date closed between the 2026-11-18 and 2026-11-22 collector runs.

- The middle half had been up 16 to 83 days. 23.6% had been up 14 days or less, and 37.4% 30 days or less.
- The entry-level and intern ones had been up a median of 35 days (n=57).
- Open postings are a median of 64 days old (n=8,525).

This describes the age of postings at closing. It is not the chance that a posting closes: only 4.9% of the 8,958 postings with a posted date closed in this window, and only 1.2% closed within 14 days of posting. Real closure odds need several weeks of snapshots and a survival estimate that counts still-open postings.

![Posting lifetime](figures/fig5_posting_lifetime.png)

**6. Entry-level roles are rarely remote** (figure 6). 21.9% of the 8,976 postings are flagged remote.

- Entry-level and intern postings: 8.4% (n=883). Senior postings: 25.9% (n=4,561), 3.09 times as much.
- Entry-level data science is almost never remote: 2.0% (n=251). Quant firms hire on site.
- Across all 18,349 data roles (including the Other data group, aggregators and duplicate copies) the remote share is 25.1%.

![Remote share](figures/fig6_remote_share.png)

## Update 2026-11-30: weekly skill share and posting survival

Two new marts, `mart_weekly_skill_share` and `mart_posting_survival`, use all eight daily snapshots (2026-11-22 to 2026-11-29). This is early. The collector has tracked first and last seen dates since 2026-11-18, about twelve days. The eight snapshots hold only four distinct collector states: 2026-11-23 is a copy of 2026-11-22, and 2026-11-26 to 2026-11-29 are copies of one run. Numbers come from the marts. The skill shares cover the four role families (Other data left out, as above); the survival table shows all five. Aggregators and duplicate copies are not removed in the marts.

**Weekly skill share: two ISO weeks, and the change between them is mostly new companies.** A posting counts in a week if its first-seen to last-seen span (UTC dates) overlaps the week or a snapshot that week shows it open. The week of 2026-11-16 has 8,775 open, described postings in the four families; 642 of them closed before that week's only snapshot (2026-11-22) and are counted through their span. The week of 2026-11-23 has 11,937. 8,143 postings are in both weeks, 632 are only in the first (all closed), and 3,794 are only in the second. 3,252 of those 3,794 (86%) come from companies that were not in the 2026-11-22 snapshot. Treat the shifts below mostly as a change in coverage, not in what employers ask for.

- Analytics (n=1,486 then 2,588): Excel 26.2% to 31.1%, Power BI 25.6% to 30.6%, Tableau 27.7% to 32.1%, SQL 64.4% to 58.0%.
- Data engineering (n=866 then 1,203): dbt 39.4% to 31.6%. SQL stayed at 84.2% and 83.0%.
- ML / AI (n=4,995 then 6,170) barely moved: Python 68.3% to 69.8%, machine learning 69.4% to 72.6%, LLMs and GenAI 62.6% to 62.1%.
- Data science (n=1,428 then 1,976): statistics 71.5% to 71.9%. Finance fell from 45.7% to 38.7%.

**Posting survival: no median yet.** Kaplan-Meier estimate over 32,528 data-role postings (all five families), with 2,775 closures and 29,753 postings still open and right-censored on the last day the collector saw them. The clock starts when the collector first saw a posting, so for postings that were already up on 2026-11-18 it measures remaining time, not age. Days are UTC calendar dates. Follow-up reaches 7 days.

| Role family | Postings | Closed | Still open after 7 days, S(7) | Median days |
|---|---|---|---|---|
| All data roles | 32,528 | 2,775 | 88.0% | not reached |
| Data engineering | 2,042 | 218 | 85.1% | not reached |
| Analytics | 4,649 | 418 | 85.3% | not reached |
| Other data | 13,998 | 1,174 | 87.7% | not reached |
| ML / AI | 8,809 | 755 | 89.2% | not reached |
| Data science | 3,030 | 210 | 90.4% | not reached |

- About 12% of tracked postings close within a week of being first seen. Survival never gets near 50%, so the median is null in every group. It will take several more weeks before a median exists.
- More than half the closures (1,577 of 2,775) are at day 0. 1,437 of them were first and last seen open on 2026-11-18 (the first day of tracking) and gone by the next collector run, early on 2026-11-22 UTC. Those had already been up for an unknown time, which is the left truncation described above. So far closures fall only on days 0, 2, 4 and 6.
- A closure is dated at the last day the posting was seen open, so times run short by up to the gap between collector runs (one to three days so far).
- The SQL estimate matches a plain numpy product-limit calculation on synthetic data (`tests/test_survival_sql.py`).

## Method

- **Data.** The warehouse in `data/warehouse.duckdb`, opened read-only. Postings come from the daily snapshot. Skills come from `int_posting_skills` (44 regex patterns, audited in `docs/SKILL_AUDIT.md`).
- **Classification check and fixes.** Before trusting role family and seniority, samples of titles were read. Three flaws would have distorted the results, so `dbt/models/intermediate/int_postings.sql` was changed. The "before" numbers come from the frozen first version of the rules in `analysis/int_postings_v1.sql`.
  - 4,166 "data roles" (18.5% of 22,515) were AI-training, rating and annotation gigs, such as "Biology - Graduates - AI Training". They were 568 of the 701 ML / AI postings titled entry level (81%, not counting internships), or 568 of 1,070 entry-level and intern ML / AI postings (53%). They are no longer data roles.
  - Analytics took any title with "analyst" in it. 5,224 tax, security, credit and similar analyst titles now go to Other data. An Analytics title now needs a data word: data, analytics, BI, insight, reporting, SQL and so on.
  - ML / AI took any title with "AI" in it. 1,720 titles such as "Product Manager, AI Agents" now go to Other data. An AI title now also needs an engineer, scientist, research, developer, architect or model word.
  - Smaller fixes: French and German internship words (stage, Werkstudent, Praktikum) now count as intern. "University Grad" and "Early-Career" titles now count as entry level.
- **Check after the fixes.** A fixed sample of 120 titles (60 entry-level or intern, 60 others) was labeled in `analysis/classification_labels.csv`. The labels were made by an LLM reviewer, not a human, and they measure precision only.
  - Role family: 109 of 120 right (90.8% raw). Weighted to the real mix, where entry level is about 9% of postings, that is about 89%. Errors include lab "Research Scientist" roles sent to ML / AI and some non-data titles.
  - Seniority: 117 of 120 right (97.5% raw, about 95% weighted). All 3 errors are "II" titles that the collector marks as senior.
- **Cleanup for the analysis.** Postings from four job aggregators are dropped: Jobgether, Jobs for Humanity, LinkedIn Job Wrapping and Hire Hangar (782 postings). They repost other employers' jobs, and their copies expire fast. Copies of one job are collapsed: 1,272 postings with the same company and description, or the same company and title when there is no description, such as one role listed in 200 cities.
- **Entry vs senior.** Senior shares are re-weighted to the family mix of entry-level postings. Without that, a skill could look "entry-level" only because entry roles lean toward ML / AI. Ratios are the entry share over the senior share.
- **Lifetime.** Days from the board's posted date to the last day the collector saw the posting, as in `mart_posting_lifetime`.

## Limits

- **One snapshot.** History starts 2026-11-18. No trend claims are possible yet.
- **Lifetime is thin.** All 441 closures fall between two collector runs, so this is one slice. "Posted date" also means different things on different boards: the median is 62 days on Greenhouse (n=213) but 27 on SmartRecruiters (n=109) and 31 on Ashby (n=100).
- **Small groups.** Entry-level data engineering has only 42 described postings. Treat its shares as rough.
- **Coverage.** Only the companies the collector tracks (2,308 distinct names, including some board variants of one employer), mostly tech and finance companies on these job boards.
- **Skill matching is regex.** The audit (`docs/SKILL_AUDIT.md`) measured about 93% posting-level precision with LLM-made labels. Recall rose from 78% to 95% on the 54 labeled postings that are still data roles, but those are the same postings used to tune the patterns, so the gain is partly in-sample. Company "about us" text that names a tool still counts as a mention.
- **Remote** is whatever each job board says.
