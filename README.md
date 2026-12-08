<div align="center">

<p>
  <a href="README.en.md"><b>🇺🇸 English</b></a> ·
  <b>🇨🇳 简体中文</b> ·
  <a href="docs/agent-reference.md"><b>🧠 Agent Reference</b></a> ·
  <a href="docs/overview.md"><b>📖 完整技术指南</b></a> ·
  <a href="docs/ai-integration.md"><b>🤖 双轨 AI 桥接</b></a> ·
  <a href="https://colab.research.google.com/github/wysking/quantitera/blob/main/demo.ipynb"><b>🚀 Colab 在线体验</b></a> ·
  <a href="https://hub.xerj.org/corpus/wysking--quantitera"><b>🔎 XERJ Corpus Hub</b></a>
</p>

<img src="docs/assets/hero-banner.svg" alt="QuantItera — Autonomous Iterative Quantitative Research Engine" width="100%" />

<h3>Evidence-First Quantitative Research Engine · 开放式自主迭代量化研究引擎</h3>
<p><b>Discover. Reason. Validate. Evolve.</b></p>

<p>
  <a href="https://hub.xerj.org/corpus/wysking--quantitera"><img src="https://img.shields.io/badge/XERJ_Corpus_Hub-wysking--quantitera-0F172A?style=for-the-badge" alt="XERJ Corpus Hub" /></a>
  <a href="https://colab.research.google.com/github/wysking/quantitera/blob/main/demo.ipynb"><img src="https://img.shields.io/badge/Open_in_Colab-F9AB00?style=for-the-badge&logo=googlecolab&logoColor=white" alt="Open In Colab" /></a>
  <a href="docs/ai-integration.md"><img src="https://img.shields.io/badge/AI_Workflow-ChatGPT_%26_Gemini_Bridge-6366F1?style=for-the-badge&logo=googlegemini&logoColor=white" alt="ChatGPT & Gemini Bridge" /></a>
  <a href="pyproject.toml"><img src="https://img.shields.io/badge/Python-3.12%2B-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.12+" /></a>
  <a href="https://github.com/wysking/quantitera/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/wysking/quantitera/ci.yml?branch=main&label=CI&style=for-the-badge&logo=githubactions&logoColor=white" alt="CI Status" /></a>
  <a href="https://github.com/wysking/quantitera/releases"><img src="https://img.shields.io/github/v/release/wysking/quantitera?style=for-the-badge&color=14B8A6" alt="Release" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-0EA5E9?style=for-the-badge" alt="License: MIT" /></a>
</p>

<blockquote>
  <b>Why QuantItera:</b> Most ad-hoc AI research chats and backtest scripts generate opinions without keeping an immutable ledger, enforcing point-in-time availability boundaries, or verifying predictions at maturity. <b>QuantItera</b> turns timestamped judgements, prior expectations, and scoped maturity checks into a deterministic, auditable feedback loop in pure Python.
  <br /><br />
  <b>核心痛点：</b>普通 AI 投研对话与传统回测脚本往往只管输出观点或拟合历史参数，缺乏不可变事前账本、点时间可获知边界与到期自动核验。<b>QuantItera</b> 用纯 Python 将事前判断、预期对照、到期复盘与经验回流连接成可审计闭环。
</blockquote>

<img src="docs/assets/demo.png" alt="QuantItera real CLI and research report output from examples/research_demo.py" width="100%" />

</div>

---

## ⚡ 5-Minute Runnable Quickstart（无需 API Key）

Run the synthetic end-to-end closed loop (prior expectations → mechanism cards → maturity validation → next-round feedback → private model integration) or bootstrap a blank private workspace in under 5 minutes:

```sh
git clone https://github.com/wysking/quantitera.git && cd quantitera
python -m pip install -e .

# 1) Run the complete synthetic closed-loop tutorial (no API key or private data required)
python -m examples.research_demo --workspace ../quantitera-tutorial

# 2) Run the synthetic cash-flow-adjusted live portfolio TWR scorecard demo
python -m examples.performance_demo --workspace ../quantitera-performance-demo

# 3) Or initialize and inspect your own clean private workspace via CLI
python -m research_engine init --workspace ../my-research
python -m research_engine refresh --workspace ../my-research
python -m research_engine discuss --workspace ../my-research --asset my_asset
python -m research_engine performance --workspace ../my-research
```

> [!TIP]
> Complete architecture walkthrough & 10-step guide: **[English Technical Guide (docs/overview.en.md)](docs/overview.en.md)** · **[中文完整技术指南 (docs/overview.md)](docs/overview.md)** · **[Agent Reference (docs/agent-reference.md)](docs/agent-reference.md)**

---

## 🏗️ Core Architecture（Public Engine vs. Private Workspace）

```mermaid
flowchart TB
    subgraph Engine["Public Engine (research_engine/)"]
        direction TB
        CLI["CLI & Staged Processor (__main__.py / processor.py)"]
        Ledger["Append-Only Ledger & Knowledge (workspace.py / knowledge.py)"]
        Guards["Point-in-Time Evidence, Priors & Mechanisms (evidence.py / expectations.py / mechanisms.py / conflicts.py)"]
        Review["Scoped Maturity Review & Feedback (reviews.py / review_cycle.py / market_data.py / identity.py)"]
        Score["Dual Scorecards (performance.py / live_performance.py)"]
        Hook["Optional Provider Interface (integration.py)"]

        CLI --> Ledger
        Guards --> Ledger
        Ledger --> Review
        Review --> Ledger
        Review --> Score
        Ledger --> Hook
    end

    subgraph Workspace["User Private Workspace (quantitera init)"]
        direction LR
        Inbox["inbox/*.json (requests)"] -->|"atomic staging"| CLI
        CLI -->|"SHA-256 receipts"| Outbox["outbox/*.json"]
        Inputs["inputs/market.json & live_performance.json"] --> Review
        Inputs --> Score
        Private["Optional Private Models (provider)"] <--> Hook
        Ledger --> Exports["exports/ (current_state, mechanisms, review_queue, reports)"]
        Score --> Exports
    end

    Exports -->|"discuss injects asset + all feedback"| Agent["Researcher / AI Assistant (Gemini / ChatGPT / MCP)"]
    Agent -->|"save_decision / record_evidence / record_review"| Inbox
```

---

## 🔥 Why QuantItera vs. Traditional Alternatives

| Dimension | Traditional Backtest Scripts | Ad-Hoc AI Research Chats | **QuantItera Closed-Loop Engine** |
| :--- | :--- | :--- | :--- |
| **Point-in-Time Guards** | ⚠️ Easy to leak future revisions or closes | ❌ No availability or capture cutoffs | ✅ **Enforces `published_at`, `source_captured_at`, `available_at`, and bar availability** ([`evidence.py`](research_engine/evidence.py), [`market_data.py`](research_engine/market_data.py)) |
| **Ex-Ante Expectations** | ❌ Often fits parameters ex-post | ❌ Conflates price action with prior consensus | ✅ **Requires pre-event priors matching target/unit/horizon; never averages conflicting sources** ([`expectations.py`](research_engine/expectations.py)) |
| **Maturity Validation** | ⚠️ Backward-looking historical fit only | ❌ Generates opinions and forgets them | ✅ **Automated `review_at` checks (`market` vs. `research`/`policy` queues with `window_sha256`)** ([`review_cycle.py`](research_engine/review_cycle.py)) |
| **Mechanism Attribution** | ❌ Equates price moves with causal proof | ⚠️ Unstructured notes without tracked gaps | ✅ **Content-hash deduplicated mechanism cards; preserves `alternative_explanations` & `evidence_gaps`** ([`mechanisms.py`](research_engine/mechanisms.py), [`conflicts.py`](research_engine/conflicts.py)) |
| **Compounding Memory** | ❌ Past mistakes stay disconnected | ❌ Context lost across chat sessions | ✅ **Asset-scoped `supersedes` & auto-injected `review_feedback` in every `discuss` and `model` run** ([`knowledge.py`](research_engine/knowledge.py), [`integration.py`](research_engine/integration.py)) |
| **Scorecard Hygiene** | ⚠️ Mixes proxies, backtests, and account P&L | ❌ No standardized return accounting | ✅ **Separate Research Scorecard & Cash-Flow-Adjusted Live TWR Scorecard** ([`performance.py`](research_engine/performance.py), [`live_performance.py`](research_engine/live_performance.py)) |

---

## 🧩 4-Stage Self-Evolving Loop (`Discover → Reason → Validate → Evolve`)

<table>
<tr>
<td width="25%" valign="top">

### 1️⃣ Discover
**Primary Evidence & Priors**
Records `event`, `expectation`, and `mechanism_evidence` separately with strict `published_at`, `source_captured_at`, and `available_at` cutoffs (`evidence.py`, `expectations.py`).

</td>
<td width="25%" valign="top">

### 2️⃣ Reason
**Mechanism & Judgement Archive**
Evaluates supporting/counter evidence and competing explanations (`mechanisms.py`, `conflicts.py`), calls optional local models, and appends judgements with `review_at` / `review_spec`.

</td>
<td width="25%" valign="top">

### 3️⃣ Validate
**Automated Maturity Checks**
Verifies full-window returns or level thresholds once registered trading sessions mature (`review_cycle.py`); keeps `research`/`policy` judgements in `awaiting_evaluation` with explicit gaps.

</td>
<td width="25%" valign="top">

### 4️⃣ Evolve
**Feedback & Dual Scorecards**
Every `discuss` advances due reviews first, recalls asset + global (`all`) refutations and hypotheses, and exports **Research** and **Live Portfolio TWR** scorecards (`performance.py`, `live_performance.py`).

</td>
</tr>
</table>

---

## 🧭 What QuantItera Is — and What It Is Not

| **What QuantItera IS** | **What QuantItera IS NOT (Explicit Boundaries)** |
| :--- | :--- |
| ✅ An **immutable, file-backed research ledger** (`data/events/`) with staged atomic request processing (`inbox/` → `outbox/`). | ❌ **Not a trading execution or brokerage engine** — `execution_allowed` is hardcoded to `False` across every command, receipt, and provider output. |
| ✅ A **lookahead-bias and source-boundary guard** enforcing point-in-time `available_at`, SHA-256 content hashes, and non-averaged prior comparisons. | ❌ **Not a point-in-time backtesting simulator or alpha generator** — `point_in_time_backtest_allowed` is `False` and `causal_status` never infers causality from price moves. |
| ✅ A **knowledge supersession & maturity review orchestrator** linking prior expectations, scoped checks, and reusable review feedback. | ❌ **Not an exchange-calendar redistribution corpus** — finite source-derived schedule tables live in `quantitera_calendars/`, intentionally separated from the MIT engine and excluded from the XERJ reference subset (see [licenses/README.md](licenses/README.md)). |
| ✅ A **conservative TWR & research scorecard generator** separating research verdicts from cash-flow-adjusted live account performance. | ❌ **Not a market-data scraper or GIPS compliance claim** — users supply `inputs/market.json` or a local `provider`; reports explicitly disclaim GIPS certification. |

---

## 🔎 Query QuantItera with AI Agents (XERJ Corpus Hub)

QuantItera is indexed on the **[XERJ Corpus Hub (`wysking--quantitera`)](https://hub.xerj.org/corpus/wysking--quantitera)**. The Hub indexes the 5 public reference directories (`research_engine/`, `docs/`, `examples/`, `tests/`, `licenses/`) and intentionally excludes `quantitera_calendars/`.

```sh
# Conceptual architecture and invariant lookup
xerj ask "How does QuantItera prevent lookahead bias and silent prior averaging?" --corpus wysking--quantitera

# Exact symbol definition (--def) lookups on core Python contracts
xerj ask --def visible_records --corpus wysking--quantitera
xerj ask --def compare --corpus wysking--quantitera
xerj ask --def build_knowledge_views --corpus wysking--quantitera
xerj ask --def live_portfolio_performance --corpus wysking--quantitera
```

---

## 🤖 Dual-Track AI Integration (ChatGPT & Gemini Google-Native Bridge)

QuantItera ships two production-tested AI integration routes with open-source bridge code and copy-ready instructions (see **[中文桥接指南](docs/ai-integration.md)** · **[English Bridge Guide](docs/ai-integration.en.md)**):

<table>
<tr>
<td width="50%" valign="top">

### 🅰️ Route A: ChatGPT / Claude / Universal MCP
**`GitHub Connector / Remote MCP` ⇄ `Private GitHub Repo`**

- **Best For**: ChatGPT Plus / Pro (Projects + Scheduled Tasks), Claude Desktop, Cursor, and MCP clients.
- **Workflow**:
  1. AI reads [AI_WORKFLOW.md](research_engine/workspace_template/AI_WORKFLOW.md) and `exports/current_state.json` from your private workspace repo.
  2. Commits structured judgements to `inbox/<request_id>.json`.
  3. GitHub Actions serially executes `refresh` and writes `outbox/<request_id>.json` receipts.
- 👉 **[ChatGPT Project & Scheduled Task Templates](docs/ai-integration.md#%EF%B8%8F-方案-achatgptprojects--scheduled-tasks-通用-mcp-配置)**

</td>
<td width="50%" valign="top">

### 🅱️ Route B: Gemini Google-Native Bridge ⭐
**`Google Drive + Gmail` ⇄ `Google Apps Script` ⇄ `GitHub Actions`**

- **Best For**: Gemini (Google AI Pro / Workspace) Skills (Gems) and Scheduled Tasks.
- **Why Recommended**: Uses **first-party Google connectors** (`@Google Drive` + `@Gmail`), avoiding third-party remote MCP disconnections and unattended scheduled-task write failures.
- **Workflow**:
  1. **Downlink Read-Only Mirrors**: Protocols, state, reports, and sync logs mirror to 4 fixed-ID Google Docs (`Quant-1` ~ `Quant-4`) inside `QuantItera-Cloud/`.
  2. **Uplink Delivery & Offline Validation**: Gemini drafts `[QUANT-INBOX] <id>` via `@Gmail` (or writes Drive `Quant-Inbox`), validated every 5 minutes by **[google_bridge/Code.gs](google_bridge/Code.gs)** before pushing to GitHub.
- 👉 **[5-Min Deployment Guide & Gemini Prompts](docs/ai-integration.md#%EF%B8%8F-方案-bgemini-全谷歌原生桥接google-drive--gmail--apps-script)** · **[View `Code.gs`](google_bridge/Code.gs)**

</td>
</tr>
</table>

---

## 📚 Documentation & Live Sample Outputs

<table>
<tr>
<td width="50%" valign="top">

### 📖 Core Reference & Guides
- 🧠 **[Agent & Architect Reference (EN)](docs/agent-reference.md)** · **[Invariants & Boundaries (EN)](docs/invariants-and-boundaries.md)** · **[Glossary (EN)](docs/glossary.md)**
- 📘 **[完整技术指南 (docs/overview.md)](docs/overview.md)** · **[Full Technical Guide (docs/overview.en.md)](docs/overview.en.md)**
- 🤖 **[双轨 AI 接入指南 (docs/ai-integration.md)](docs/ai-integration.md)** · **[English Bridge Guide](docs/ai-integration.en.md)**
- 🚀 **[新用户入门指南 (docs/getting-started.md)](docs/getting-started.md)** · **[自动刷新运维 (docs/automation.md)](docs/automation.md)**
- 🏗️ **[系统架构说明 (docs/architecture.md)](docs/architecture.md)** · **[研究方法论 (docs/research-method.md)](docs/research-method.md)**
- 🔌 **[私有模型接口 (`provider`)](docs/providers.md)** · **[双轨成绩口径 (docs/performance.md)](docs/performance.md)**
- 📦 **[v0.5.0 发布说明](docs/release-v0.5.0.md)** · **[Changelog](CHANGELOG.md)** · **[Contributing](CONTRIBUTING.md)** · **[Provenance & Hub Scope](docs/reuse.md)**

</td>
<td width="50%" valign="top">

### 📊 Synthetic Sample Outputs (`examples/`)
Inspect real structured outputs generated directly from `examples/` without installing:
- 🔬 **[Closed-Loop Research Report (`research_report.md`)](examples/research/research_report.md)**
  *Prior expectation comparison, mechanism support/counter evidence, maturity checks & next-round feedback*
- 🗂️ **[Structured Tutorial Summary (`summary.json`)](examples/research/summary.json)**
  *Model version tracking, `review_feedback`, and idempotency verification*
- 🎯 **[Research Track Record (`research_performance.md`)](examples/research/research_performance.md)**
  *Supported, refuted, and unscored review counts by asset, horizon, and model version*
- 💹 **[Live Portfolio TWR Report (`live_portfolio_performance.md`)](examples/performance/live_portfolio_performance.md)**
  *Cash-flow-adjusted time-weighted return (TWR), embedded fee handling, and benchmark comparison*
- 🌐 **[Optional Shareable Summary (`shareable/`)](examples/performance/shareable/live_portfolio_performance.md)**

</td>
</tr>
</table>

<div align="center">

---

Original engine code & documentation released under the [MIT License](LICENSE) (see [NOTICE.md](NOTICE.md) and [licenses/README.md](licenses/README.md) for calendar provenance) · **Discover. Reason. Validate. Evolve.**

</div>
