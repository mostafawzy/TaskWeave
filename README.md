# Dynamic DAG-Based Autonomous Coding Agent (Phase 1: Foundation)

This repository contains **Phase 1 — Foundation** of the Dynamic DAG-Based Autonomous Coding Agent platform.

No autonomous planning, DAG execution, agent runtime, or NTI website tasks are implemented in this phase.

## Windows Setup (PowerShell)

```powershell
cd H:\DAG\dynamic-coding-agent

# 1. Create virtual environment
python -m venv .venv

# 2. Activate virtual environment
.\.venv\Scripts\Activate.ps1

# 3. Install package and dev dependencies
python -m pip install --upgrade pip
pip install -e ".[dev]"

# 4. Run automated tests (no API key or internet required)
pytest

# 5. Initialize local SQLite database
python scripts/init_db.py

# 6. Optional: configure .env and run the NVIDIA NIM smoke test
Copy-Item .env.example .env
# Edit .env to set NVIDIA_API_KEY, NVIDIA_BASE_URL, and NVIDIA_MODEL
python scripts/smoke_test_nvidia.py
```

## Documentation

- [Architecture](docs/architecture.md)
- [Components](docs/components.md)
- [Data Models](docs/data_models.md)
- [LLM Provider Strategy](docs/llm_provider_strategy.md)
- [Planning Engine](docs/planning_engine.md)
- [Agent Factory & Runtime](docs/agent_factory.md)
- [Model Intelligence & Routing](docs/model_intelligence.md)
- [Orchestration Engine](docs/orchestration_engine.md)
- [Implementation Roadmap](docs/implementation_roadmap.md)
