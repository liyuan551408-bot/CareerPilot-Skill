<p align="center">
  <img src="images/career-pilot-logo.png" alt="CareerPilot Logo" width="128" height="128" />
</p>

<h1 align="center">CareerPilot — AI Agent Skill (v2.0.0)</h1>

<p align="center">
  <strong>Evidence-first CV-to-job matching, skill gap analysis, and work-rights/hours eligibility checks for Claude Code, Codex, Cursor, and Agensi.</strong>
</p>

---

## Two Editions of CareerPilot

| Edition | Repository | Best For | Stack |
|---|---|---|---|
| **Agent Skill Edition** *(this repo)* | [`CareerPilot-Skill`](https://github.com/liyuan551408-bot/CareerPilot-Skill) | Running directly inside AI coding/work agents (Claude Code, Codex, Cursor, Agensi) | `SKILL.md` + Hybrid AI verification + zero-dependency Python 3.10+ stdlib engine |
| **Full-Stack Web App Edition** | [`NZCareerPilot-EN`](https://github.com/liyuan551408-bot/NZCareerPilot-EN) | Self-hosted web platform with Job Seeker, Employer & Admin workspaces | ASP.NET Core (.NET 10) + React/TypeScript + Supabase Auth & PostgreSQL |

---

## Why CareerPilot?

Most AI "resume matchers" output an opaque score and miss critical dealbreakers. CareerPilot uses a **Hybrid AI + deterministic Python architecture**:

1. **Verbatim Evidence Mapping**: Links every job requirement to exact CV/resume passages — separating proven skills, transferable experience, missing evidence, and real contradictions.
2. **Independent Verification Gate**: Re-checks claims (`HostSemanticVerifier`) and mandatory job-description coverage before scoring so the model cannot hallucinate matches or skip omitted requirements.
3. **Deterministic Local Engine (Python 3.10+ stdlib only)**: Zero third-party runtime packages and zero external API keys required. Computes date/tenure interval unions, weekly/shift hour limits (e.g., student term-time caps), visa/sponsorship conflicts, exact C#-parity scores (`ROUND_HALF_EVEN`), and multi-job ranking.
4. **Global + Regional Conventions**: Built for job seekers worldwide, with dedicated conventions for the **US, UK, Australia, Canada, and New Zealand**, bilingual **English / Simplified Chinese** guidance, CV tailoring, cover letters, mock interviews, and optional public job search adapters (SEEK, Google Jobs, Indeed, LinkedIn, Y Combinator, Google SERP) with explicit per-call cost approval and zero private CV upload.

---

## Quick Install

### Option 1: Agensi Marketplace
Available on [Agensi.io](https://www.agensi.io) (**CareerPilot — CV-to-Job Matcher & Gap Analyzer**, Free).

### Option 2: Install Directly from GitHub (Claude Code / Codex / Cursor)

Clone into your agent's skills directory so `SKILL.md` sits directly inside `career-pilot/`:

```bash
# Claude Code
git clone https://github.com/liyuan551408-bot/CareerPilot-Skill.git ~/.claude/skills/career-pilot

# Codex / Open Agent Skills hosts
git clone https://github.com/liyuan551408-bot/CareerPilot-Skill.git ~/.agents/skills/career-pilot
```

Start a new session and ask your agent:
> *"Compare my CV against this Software Engineer job ad. Show which requirements my evidence proves, where the gaps are, and any visa, sponsorship, or weekly-hours blockers to clarify before applying."*

---

## Verify Locally (Zero Dependencies)

Requires **Python 3.10+** (standard library only):

```bash
python -I -S -B scripts/hybrid.py --single < examples/sample-hybrid.json
```

---

## Repository Layout

```text
CareerPilot-Skill/
├── SKILL.md                    # Agent skill entrypoint & routing guardrails
├── scripts/
│   ├── hybrid.py               # Standalone Hybrid AI scoring, verification & ranking engine
│   ├── semantic.py             # Unified structured fact & coverage compiler
│   ├── compare_jobs.py         # Deterministic multi-job scorer & ranker (C# parity)
│   └── listings.py             # Public listing normaliser, privacy filter & spend-cap check
├── references/                 # 14 domain guides (CV, JD, scoring, semantics, locale, privacy, Agensi tools)
├── assets/                     # Report, comparison, cover letter & learning plan templates
├── examples/                   # Sample CV, job ad, hybrid JSON packet & output
└── images/                     # Skill logo (512x512 PNG)
```

---

## Privacy & Limits

- Local Python scripts perform **no network requests**, use **no `eval`/`exec`/`subprocess`**, and store **no persistent profile**.
- Optional external job-search tools send only minimal public search queries (role title, city/country) after explicit quote approval — never your CV, contact info, or immigration details.
- Match scores measure documented requirement coverage, not hiring probability, ATS pass rates, or legal/immigration advice.
