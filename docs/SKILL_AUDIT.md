# Skill dictionary audit

Date: 2026-11-22. Scope: the 44 regex patterns in `dbt/seeds/skills.csv` that `int_posting_skills` matches
against each data-role description. Skill names and categories did not change, so downstream models and
reports keep working. 26 of the 44 patterns changed.

**Read this first:** every label in this audit came from LLM reviewers (9 independent agents), not from a
human. The numbers are estimates. They are good for spotting where a pattern goes wrong. They are not a
measured error rate.

## Result

Headline numbers use only the labeled postings that are still data roles (see Scope below).

| | Old patterns | New patterns |
|---|---|---|
| Precision on judged samples | 85.5% (526 of 615) | 95.1% (525 of 552 that still match) |
| Recall on 54 labeled postings | 78.4% (228 of 291 skill mentions) | 95.2% (277 of 291) |
| Posting-level precision on the same 54 | 90.5% (24 unlabeled matches) | 92.6% (22 unlabeled matches) |
| Posting and skill pairs in the warehouse (13,539 postings) | 68,385 | 73,461 |

The same numbers on every labeled posting, including the ones the mart no longer counts:

| | Old patterns | New patterns |
|---|---|---|
| Precision on judged samples | 85.3% (563 of 660) | 94.9% (562 of 592 that still match) |
| Recall on 80 labeled postings | 75.8% (241 of 318) | 92.5% (294 of 318) |
| Posting-level precision on the same 80 | 89.9% (27 unlabeled matches) | 93.0% (22 unlabeled matches) |

Both precision and recall went up. The recall gain is partly in-sample (see Limits).

## Scope

The labeled postings were drawn when the mart counted 17,625 data-role postings with descriptions. After
that, `int_postings.sql` started to drop AI-training, rater and annotation gigs from `is_data_role`. The mart
now counts 13,539 data-role postings with descriptions.

26 of the 80 recall postings are now non-data roles. Examples: "AI Trainer - German - Germany", "Remote Study
Participants - AI & Research (Guadalajara)", "AI Training Contributor - Khmer - Remote". They hold 27 of the
318 labeled pairs, and 19 of the 37 LLMs / GenAI pairs. 15 of the 262 precision-sample postings are also now
non-data roles.

These postings no longer affect any count in the mart, so the headline numbers leave them out.
`scripts/skill_audit.py` reads `is_data_role` from the warehouse (read-only) and prints both sets. The
second table is there for comparison with the first version of this audit. On all 80 postings, new recall is
lower (92.5%) than on the 54 (95.2%). The gap comes from three LLMs / GenAI terms that were dropped (see
below). Those terms found 10 labeled pairs, and all 10 are in out-of-scope gig postings.

## Method

**Precision.** For each of the 44 skills, 15 postings the old pattern matched were drawn at random from the
17,625 data-role postings of the first build. Each sample is a window of about 300 characters around the
match (`audit/precision_samples.json` stores the posting ID, offset and length of each window). Judges
marked each one as a real requirement or a false positive and proposed a better pattern (`audit/precision_labels.json`). That is 660 judged matches, 615 of them in
postings that are still data roles.

- Old precision is true positives over the judged samples.
- New precision is measured only on the judged samples the new pattern still matches. New matches that the
  old pattern did not find were never judged here. The posting-level number below covers them.

**Recall.** 80 data-role postings were drawn at random. A labeler listed every one of the 44 skills each
posting really asks for, and quoted phrases the regex missed (`audit/recall_labels.json`). That gives 318
labeled posting and skill pairs, 291 of them in the 54 postings still in scope. Recall is the share of those
pairs the pattern finds in the full, lowercased description. The labelers were shown text cut at 6,000
characters, but several labels cite text past that point, so the audit matches against the full description,
as dbt does.

**Posting-level precision.** On the same postings, any match the labeler did not list counts against the
pattern. This is the only check that covers matches the new patterns add.

**Matching.** `scripts/skill_audit.py` uses Python `re` with `re.ASCII` on lowercased text, which gives the
same `\b` and `\w` behavior as DuckDB's RE2. On the 13,539 current data-role postings, Python and DuckDB
returned the same match count for every one of the 44 old and 44 new patterns. Every pattern also compiles in
DuckDB, and `dbt build` passes all 28 nodes (1 seed, 8 models, 19 tests).

**Review rules for each proposed pattern.** A change was kept only if it is RE2-safe (no lookarounds), has
no commas (the seed is a plain CSV), and keeps the judged true positives. Then each change was checked on the
full corpus: old versus new posting counts, plus random samples of the postings it loses and gains. The
recall misses were used to widen patterns with synonyms.

Description text is not redistributed; it is rebuilt locally from the snapshot. `scripts/skill_audit.py` reads
the labeled postings from `data/raw/descriptions/*.parquet` with DuckDB, caches them in `audit/local/`
(gitignored), and checks each one against `audit/description_hashes.json`.

Run it again with:

```powershell
.venv\Scripts\python scripts\skill_audit.py             # table and overall numbers
.venv\Scripts\python scripts\skill_audit.py --corpus    # add old vs new posting counts (reads the warehouse)
.venv\Scripts\python scripts\skill_audit.py --markdown --corpus --json   # this table, plus audit/skill_audit_results.json
```

## Per skill

Only labeled postings that are still data roles. Precision: true positives over judged samples (old) and
over judged samples still matched (new). Recall: found over labeled postings among the 54. Postings: data-role
postings matched in the 2026-11-22 warehouse (13,539 postings).

| Skill | Changed | Precision old | Precision new | Judged TPs lost | Recall old | Recall new | Postings old | Postings new |
|---|---|---|---|---|---|---|---|---|
| Python |  | 100% (14/14) | 100% (14/14) | 0 | 100% (23/23) | 100% (23/23) | 6,791 | 6,791 |
| SQL | yes | 100% (15/15) | 100% (15/15) | 0 | 92% (11/12) | 100% (12/12) | 3,884 | 4,180 |
| R | yes | 67% (10/15) | 100% (10/10) | 0 | 33% (1/3) | 100% (3/3) | 117 | 671 |
| Scala |  | 100% (15/15) | 100% (15/15) | 0 | 100% (1/1) | 100% (1/1) | 206 | 206 |
| Excel | yes | 87% (13/15) | 100% (13/13) | 0 | 100% (6/6) | 100% (6/6) | 1,942 | 1,645 |
| Tableau |  | 100% (13/13) | 100% (13/13) | 0 | 100% (2/2) | 100% (2/2) | 927 | 927 |
| Power BI | yes | 100% (13/13) | 100% (13/13) | 0 | 67% (2/3) | 100% (3/3) | 858 | 890 |
| Looker |  | 100% (15/15) | 100% (15/15) | 0 | 100% (1/1) | 100% (1/1) | 514 | 514 |
| Dashboards | yes | 87% (13/15) | 100% (13/13) | 0 | 89% (8/9) | 100% (9/9) | 1,939 | 1,912 |
| AWS |  | 100% (13/13) | 100% (13/13) | 0 | 100% (11/11) | 100% (11/11) | 2,128 | 2,128 |
| GCP / BigQuery | yes | 92% (12/13) | 92% (12/13) | 0 | 88% (7/8) | 100% (8/8) | 1,847 | 1,904 |
| Azure |  | 93% (14/15) | 93% (14/15) | 0 | 100% (6/6) | 100% (6/6) | 1,368 | 1,368 |
| Snowflake |  | 93% (14/15) | 93% (14/15) | 0 | 100% (1/1) | 100% (1/1) | 865 | 865 |
| Databricks |  | 87% (13/15) | 87% (13/15) | 0 | 100% (2/2) | 100% (2/2) | 891 | 891 |
| Spark | yes | 87% (13/15) | 100% (13/13) | 0 | 100% (4/4) | 100% (4/4) | 1,023 | 900 |
| dbt |  | 100% (15/15) | 100% (15/15) | 0 | 100% (3/3) | 100% (3/3) | 664 | 664 |
| Airflow |  | 100% (15/15) | 100% (15/15) | 0 | 100% (2/2) | 100% (2/2) | 645 | 645 |
| ETL / pipelines | yes | 100% (14/14) | 100% (14/14) | 0 | 69% (9/13) | 85% (11/13) | 2,393 | 2,799 |
| Kafka |  | 100% (15/15) | 100% (15/15) | 0 | 100% (2/2) | 100% (2/2) | 394 | 394 |
| Data quality | yes | 100% (15/15) | 100% (15/15) | 0 | 40% (4/10) | 80% (8/10) | 1,577 | 2,156 |
| Docker / Kubernetes | yes | 100% (15/15) | 100% (15/15) | 0 | 67% (4/6) | 100% (6/6) | 1,326 | 1,439 |
| Model deployment | yes | 77% (10/13) | 100% (9/9) | 1 | 58% (7/12) | 100% (12/12) | 2,214 | 3,284 |
| Statistics | yes | 92% (12/13) | 92% (12/13) | 0 | 91% (10/11) | 100% (11/11) | 2,606 | 2,618 |
| A/B testing |  | 100% (15/15) | 100% (15/15) | 0 | 100% (2/2) | 100% (2/2) | 475 | 475 |
| Experimentation | yes | 40% (6/15) | 100% (6/6) | 0 | 75% (6/8) | 75% (6/8) | 1,581 | 663 |
| Causal inference | yes | 93% (14/15) | 100% (14/14) | 0 | 80% (4/5) | 100% (5/5) | 463 | 511 |
| Forecasting |  | 87% (13/15) | 87% (13/15) | 0 | 100% (7/7) | 100% (7/7) | 1,681 | 1,681 |
| Machine learning | yes | 78% (7/9) | 78% (7/9) | 0 | 57% (12/21) | 95% (20/21) | 3,632 | 5,401 |
| Deep learning | yes | 100% (13/13) | 100% (13/13) | 0 | 62% (5/8) | 100% (8/8) | 1,032 | 1,234 |
| PyTorch |  | 92% (11/12) | 92% (11/12) | 0 | 100% (4/4) | 100% (4/4) | 1,406 | 1,406 |
| TensorFlow |  | 100% (11/11) | 100% (11/11) | 0 | 100% (2/2) | 100% (2/2) | 712 | 712 |
| scikit-learn |  | 100% (11/11) | 100% (11/11) | 0 | 100% (3/3) | 100% (3/3) | 358 | 358 |
| NLP | yes | 87% (13/15) | 87% (13/15) | 0 | 67% (2/3) | 100% (3/3) | 673 | 808 |
| LLMs / GenAI | yes | 82% (9/11) | 82% (9/11) | 0 | 67% (12/18) | 94% (17/18) | 3,938 | 5,045 |
| Computer vision | yes | 40% (6/15) | 86% (6/7) | 0 | 75% (3/4) | 100% (4/4) | 647 | 560 |
| Optimization | yes | 13% (2/15) | 100% (2/2) | 0 | 100% (2/2) | 50% (1/2) | 294 | 252 |
| Product analytics | yes | 40% (6/15) | 100% (6/6) | 0 | 25% (1/4) | 75% (3/4) | 1,174 | 782 |
| Marketing analytics | yes | 90% (9/10) | 100% (9/9) | 0 | 0% (0/1) | 100% (1/1) | 949 | 702 |
| Pricing |  | 87% (13/15) | 87% (13/15) | 0 | 100% (2/2) | 100% (2/2) | 870 | 870 |
| Supply chain | yes | 57% (8/14) | 80% (8/10) | 0 | 100% (4/4) | 100% (4/4) | 1,424 | 909 |
| Finance | yes | 79% (11/14) | 92% (11/12) | 0 | 64% (7/11) | 100% (11/11) | 2,813 | 3,278 |
| Salesforce |  | 80% (12/15) | 80% (12/15) | 0 | n/a (0/0) | n/a (0/0) | 634 | 634 |
| Git | yes | 71% (10/14) | 77% (10/13) | 0 | 67% (2/3) | 100% (3/3) | 1,097 | 1,374 |
| Stakeholders | yes | 100% (15/15) | 100% (15/15) | 0 | 75% (21/28) | 86% (24/28) | 5,413 | 6,015 |

The one judged true positive lost (Model deployment, `ashby:929b2cb4`) is a window that said "confidence in
production releases". The full posting still matches the new pattern through "model deployment". Of the 62
in-scope false-positive windows the new patterns drop, 6 postings still match somewhere else in their text.

## Biggest fixes

**Optimization (precision 13% to 100% on the judged set).** 13 of 15 matches were "operations research" in
a list of accepted degrees, for example "a doctorate in statistics, economics, computer science, applied
mathematics, operations research, or a related discipline". The new pattern needs optimization work: an
optimization problem, model or solver; linear, integer or convex programming; solver names such as Gurobi,
CPLEX or Pyomo; portfolio, route or pricing optimization. Recall fell from 2 of 2 to 1 of 2: the old
pattern found the missed posting only through "operations research" in its degree list, and its real
mention ("optimization or marketplace modeling") is too specific to write a general rule for.

**Marketing analytics (949 to 702 postings).** On the first build, 391 postings matched only because of a
Prolific URL parameter, `campaign_code=...`. All 391 are Prolific study listings, and 382 of them are now
non-data roles. 9 remain in scope. Bare "attribution" also hit PnL attribution, cloud cost attribution and
SHAP feature attribution. "Campaign" and "attribution" now need a marketing word next to them or in the same
clause. Marketing mix, MMM and "marketing effectiveness" were added.

**Experimentation (precision 40% to 100%, 1,581 to 663 postings).** Most hits were culture text ("a culture
of relentless experimentation"), ML lifecycle steps, or flight tests. The pattern now needs a business or
statistical qualifier: product, growth or online experimentation; experimentation platforms or methodology;
experiment design; randomized controlled trials; rigorous or controlled experiments.

**Product analytics (precision 40% to 100%, 1,174 to 782 postings).** Bare "retention" hit data-retention
privacy notices and account-management retention. Bare "cohort" hit intern cohorts. Retention now has to be
a product metric (user retention, retention rate, retention cohort). Mixpanel, Amplitude, product usage,
product metrics and DAU/MAU were added.

**R (117 to 671 postings).** The old pattern hit "R&D" and subreddit names like "r/singularity", and it
missed the most common phrasing, "Python or R" and "Python, R, SQL". Of the 23 postings it no longer matches,
all 23 were noise. The 577 new ones are mostly language lists.

**LLMs / GenAI (recall 67% to 94% on the 54 postings, 3,938 to 5,045 postings).** The old pattern missed
"language models", "ChatGPT", "AI agents", "RAG", "prompt engineering" and "Claude Code". The 1,108 postings
gained come mostly from "AI agents" (555), "Claude Code" (229), "ChatGPT" (116), "RAG" (73) and "language
models" (96). The one in-scope miss is an Applied AI Engineer posting that says "models, agents, retrieval,
tools" without an LLM word. Three terms were tested and dropped because they mostly hit company text, not
skills: "agentic" ("the era of the agentic enterprise"), "OpenAI" (employer name) and bare "Claude".

The first version of this audit also added "AI-generated", "Copilot" and "model responses". They were added
for AI-training gigs ("side-by-side evaluations of AI-generated text"), which the recall labeler counted as
LLM work. Those gigs are now non-data roles, so the reason for the terms is gone. They were removed. On the
current corpus they matched 263 postings that nothing else in the pattern matches. A sample of 10 found
using Microsoft Copilot tools (5, such as "Microsoft Copilot or other M365 AI features"), reviewing or using
AI-generated content or code (3), and two gig postings that slipped past the title filter (a freelance Tamil
"AI Data Specialist" and a Malay annotation QC role). Only one, an AI Architect role about Copilot Studio, was
arguably GenAI work. The removal costs 0 of the 18 in-scope LLMs / GenAI recall pairs, and removes 1
unlabeled match among the 54 postings. On the out-of-scope gigs it costs 10 of 19 pairs.

**Machine learning (recall 57% to 95% on the 54 postings).** The old pattern required the words "machine
learning" and missed the abbreviation. `\bml\b`, "machine-learning" and "reinforcement learning" were added.

**Model deployment (precision 77% to 100%).** Bare "in production" matched "exposure to dust and fumes in
production areas" and the inside of "maintain production". "In production" now needs a model, ML, LLM, AI or
inference word within six words before it in the same sentence. Productionize, prototype to production,
production-grade ML or AI, model serving and monitoring, and MLflow, Kubeflow and SageMaker were added.

**Computer vision (precision 40% to 86%).** 6 of 9 false positives were one Anduril company sentence
repeated on ERP, pricing and flight roles. "Computer vision" now needs a skill or work word before it in the
sentence, or a noun after it (algorithms, models, systems). CV tasks such as object detection, segmentation,
OpenCV and VLMs were added.

**Excel and Spark.** Both were matching verbs: "everyone can excel", "spark meaningful connections". They now
match only next to tool words, such as "Microsoft Excel", "Excel skills", "SQL, Excel", "PySpark", "Spark
SQL", "Python or Spark". The corpus check of lost postings found a few real mentions ("Salesforce and Excel",
"Spark framework", "like Spark"), and rules for them were added back. "Spark Capital", a VC firm, is still
excluded.

**Other widening from the recall misses.** SQL: PostgreSQL, MySQL. Power BI: Power Query, DAX (Microsoft
Fabric was tried and dropped: it is a data platform, not Power BI). GCP: Vertex AI, Dataproc, GKE, Google
Professional certifications. Docker / Kubernetes: containerization and containerized services, EKS, AKS,
OpenShift. Data quality: data integrity, data validation, data cleaning. ETL: data ingestion, data
integration, feature or streaming pipelines, Fivetran, Informatica. Git: version control, source control,
GitOps, Bitbucket, and "GitHub Copilot" no longer counts as Git. Deep learning: transformer models, GNNs,
CNNs, LSTMs. NLP: speech recognition, sentiment analysis, NLU, spaCy; bare "natural language" (as in "ask
questions in natural language") no longer counts. Causal inference: uplift models, difference-in-differences,
propensity scores, synthetic control. Stakeholders: non-technical audiences, executive audiences, business
partners. Finance: trading firms, financial markets and products, fintech, capital markets, while department
lists like "sales, finance, and legal" no longer count. A few Korean and Chinese terms were added where a
labeled posting used them (통계 and 统计 for statistics, 대시보드 for dashboards, 이해관계자 for stakeholders,
机器学习 for machine learning, 金融 for finance).

Gains that are not covered by any judged sample were checked by drawing random examples of each new phrase
from the corpus. That check was done by the agent that edited the patterns. It is a sanity check, not a
label set.

## Second review pass

The first pass adopted the judges' proposals and widened patterns from the recall misses. A second pass
read random samples of the postings each changed pattern gains and loses on the full corpus (8 to 20 per
skill), and made these changes. Counts are on the current 13,539 postings.

- **Finance.** "Financial planning" alone matched benefits text ("access to financial planning tools and a
  financial concierge"). It now needs analysis, budgeting or forecasting next to it, as in "financial planning
  and analysis". "Commerce/finance" and "statistics, finance" degree phrasing was added.
- **Power BI.** Microsoft Fabric came out. It matched data-engineering stacks ("Snowflake, Microsoft Fabric,
  BigQuery") that never mention Power BI. 27 postings fewer.
- **Docker / Kubernetes.** Bare "containeriz" matched hardware ("modular systems, containerized,
  palletized"). It now needs containerization or a containerized app, service or workload. 33 postings fewer.
- **Model deployment.** "Agents in production" and "agentic systems in production" were lost when bare "in
  production" went. AI agents now count as an anchor word before "in production". 51 postings more.
- **Excel and Spark.** Real mentions found among the lost postings were added back: "Snowflake, Excel",
  "Excel - higher skills desired", "Spark libraries".
- **Supply chain.** "Inventory analysis" and "inventory analytics" were added.
- **Optimization.** "Optimization or marketplace" was removed. It matched exactly one posting, the labeled
  one it was written for. This costs 1 recall pair and is the honest result.

What the spot checks found in the gains that remain:

- **LLMs / GenAI (1,108 postings gained).** Mostly "AI agents", "Claude Code" and "use AI tools such as
  ChatGPT". Some "AI agents" hits are company text ("automating workflows with AI agents"). The AI-training
  terms are gone (see above).
- **Machine learning (1,769 gained).** All 20 sampled gains from `\bml\b` were real ML mentions ("ML
  engineers", "AI/ML solutions", "ML frameworks such as PyTorch").
- **Model deployment (1,465 gained, 395 lost, 1,070 more net).** About 15 of 20 sampled gains were real.
  Misses include "forward-deployed delivery model" and "deployment and maintenance of vehicle models".
- **Data quality (579 gained).** About 10 of 12 were real. "Data integrity" also matches company text ("we
  help organizations uphold data integrity").
- **R (577 gained), SQL (296), ETL (406), Deep learning (202), Git (342), Causal inference (93).** All sampled
  gains were real mentions. A few electrical-engineering roles mention power "transformers", which Deep
  learning now matches.
- **Stakeholders (602 gained).** Gains are "non-technical audiences", "business partners" and "executive
  leadership". These are stakeholder communication, but less specific than the word "stakeholder".

## Known false positives that remain

RE2 has no lookbehind, so company "about us" text that uses the same words as a real requirement cannot be
removed with a regex. This affects GCP ("a leader in Google Cloud Platform"), Azure, Snowflake and Salesforce
(partner and customer lists), Databricks (as an employer name), PyTorch ("founded by the team behind
PyTorch"), LLMs / GenAI ("the leading 3D generative AI company", "automating workflows with AI agents"),
Machine learning (company blurbs) and Forecasting ("own the forecast" in sales roles). Finance still matches
"experience in finance is not required". Supply chain still matches "supply chain" used as a stakeholder
group. A fix for these needs a step before matching that drops the company boilerplate section, not a better
regex.

## Limits

- **LLM labels.** Judges and labeler were LLM agents. They did not always agree. The recall labeler counted
  department lists ("legal, privacy, finance") as Finance and ML lifecycle steps ("design, experimentation,
  validation") as Experimentation. The precision judges called both false positives. This audit follows the
  precision judges, so 2 Experimentation labels stay unmatched on purpose.
- **Smaller in-scope samples.** Dropping the gig postings leaves 54 recall postings (291 pairs) and 615
  judged windows. LLMs / GenAI has 18 in-scope recall pairs, down from 37.
- **15 samples per skill.** One judged sample is about 7 points of precision. Treat a per-skill precision as
  a rough band, not a number to compare at the 1% level.
- **54 postings for recall.** Most skills have fewer than 10 labeled postings, and Salesforce has none.
  Per-skill recall is mostly anecdotal. The overall number (291 pairs) is the useful one.
- **In-sample recall.** The new patterns were widened using the misses quoted for these same 80 postings, so
  95.2% overstates recall on unseen postings. A fresh labeled sample is needed for an unbiased number.
- **Windows, not postings.** Precision samples are about 300 characters around one match. A posting can match
  the same skill in several places, and only one place was judged.
- **Ties to the 2026-11-22 corpus.** Posting counts will change as snapshots add postings, and as the
  `is_data_role` rules change.
- **Cost.** `int_posting_skills` took 44 seconds in the last build. The bounded word windows in Model
  deployment and Product analytics are the slowest patterns.

## Files

| File | What it holds |
|---|---|
| `audit/precision_samples.json` | 15 sampled matches per skill (posting ID, window offset and length, matched phrase), with the old pattern |
| `audit/precision_labels.json` | judge verdicts, false-positive IDs and proposed patterns per skill |
| `audit/recall_labels.json` | true skills and missed phrases for each of the 80 postings |
| `audit/description_hashes.json` | SHA-1 of each labeled posting's lowercased description, to detect drift in the rebuilt text |
| `audit/skill_audit_results.json` | output of `scripts/skill_audit.py --corpus --json`: in-scope numbers (`overall`), every labeled posting (`overall_all_labeled`), per-skill rows |
| `scripts/skill_audit.py` | recomputes every number on this page |
