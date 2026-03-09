# LinkML Platform

Cloud-native SaaS platform for collaborative authoring, validation, and governance of [LinkML](https://linkml.io/) semantic data models. Built with **FastAPI**, **SQLAlchemy (async)**, **Celery**, and **LinkML**.

---

## Table of Contents

- [LinkML Platform](#linkml-platform)
  - [Table of Contents](#table-of-contents)
  - [Prerequisites](#prerequisites)
  - [Quick Start](#quick-start)
  - [Configuration](#configuration)
  - [Running the App](#running-the-app)
    - [Development Server](#development-server)
    - [Production](#production)
  - [Running Tests](#running-tests)
  - [API Documentation](#api-documentation)
  - [Project Structure](#project-structure)
  - [Background Workers](#background-workers)
  - [Architecture](#architecture)
    - [High-Level System Overview](#high-level-system-overview)
    - [Request Lifecycle](#request-lifecycle)
    - [Data Model](#data-model)

---

## Prerequisites

| Tool       | Version | Purpose                         |
| ---------- | ------- | ------------------------------- |
| Python     | ≥ 3.11  | Runtime                         |
| PostgreSQL | ≥ 15    | Primary database                |
| Redis      | ≥ 7     | Caching & Celery message broker |
| Git        | any     | Version control                 |

> **Optional:** AWS credentials (for S3 artifact storage, Neptune graph DB, KMS encryption) and a SPARQL endpoint (for semantic search).

---

## Quick Start

```bash
# 1. Clone the repository
git clone <repo-url> && cd linkml-platform

# 2. Create and activate a virtual environment
python3 -m venv venv
source venv/bin/activate        # macOS / Linux
# venv\Scripts\activate         # Windows

# 3. Install dependencies
pip install -r requirements.txt

# 4. Set up environment variables
cp .env.example .env
# Edit .env with your database credentials, Redis URL, etc.

# 5. Start PostgreSQL & Redis (if not already running)
# Using Homebrew on macOS:
brew services start postgresql
brew services start redis

# 6. Create the database
createdb linkml_platform

# 7. Run the development server
uvicorn app.main:app --reload
```

The API will be available at **http://localhost:8000**.

---

## Configuration

All configuration is driven by environment variables (or a `.env` file).  
See [`.env.example`](.env.example) for the full list. Key variables:

| Variable                 | Default                                                                 | Description                              |
| ------------------------ | ----------------------------------------------------------------------- | ---------------------------------------- |
| `DATABASE_URL`           | `postgresql+asyncpg://postgres:postgres@localhost:5432/linkml_platform` | Async PostgreSQL connection string       |
| `REDIS_URL`              | `redis://localhost:6379/0`                                              | Redis connection for caching             |
| `CELERY_BROKER_URL`      | `redis://localhost:6379/1`                                              | Celery task broker                       |
| `JWT_SECRET_KEY`         | `CHANGE-ME-IN-PRODUCTION`                                               | Secret for signing JWT tokens            |
| `DEBUG`                  | `true`                                                                  | Enable debug mode & console logging      |
| `LOG_LEVEL`              | `INFO`                                                                  | Structured log level                     |
| `ENABLE_WEBSOCKETS`      | `true`                                                                  | Enable real-time collaboration endpoint  |
| `ENABLE_SEMANTIC_SEARCH` | `false`                                                                 | Enable sentence-transformer–based search |

---

## Running the App

### Development Server

```bash
# With auto-reload (recommended for development)
uvicorn app.main:app --reload

# Specify host and port
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

### Production

```bash
# Run with multiple workers
uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 4
```

---

## Running Tests

```bash
# Run all tests
pytest

# Run with verbose output
pytest -v

# Run a specific test file
pytest tests/test_semantic_diff.py

# Run with coverage
pytest --cov=app --cov-report=html
```

---

## API Documentation

Once the server is running, interactive API docs are available at:

| URL                          | Format              |
| ---------------------------- | ------------------- |
| http://localhost:8000/docs   | Swagger UI          |
| http://localhost:8000/redoc  | ReDoc               |
| http://localhost:8000/health | Health check (JSON) |

---

## Project Structure

```
linkml-platform/
├── app/
│   ├── main.py              # FastAPI app factory & entry point
│   ├── config.py            # Pydantic Settings (env-driven config)
│   ├── dependencies.py      # Dependency injection helpers
│   ├── middleware/           # Audit logging & tenant resolution
│   ├── models/              # SQLAlchemy ORM models
│   ├── routers/             # API route handlers
│   │   ├── schemas.py       #   Schema CRUD & versioning
│   │   ├── validation.py    #   LinkML validation
│   │   ├── generators.py    #   Code / artifact generation
│   │   ├── diff.py          #   Semantic diff
│   │   ├── gitops.py        #   Git integration & sync
│   │   ├── governance.py    #   Approval workflows
│   │   ├── registry.py      #   Schema registry & discovery
│   │   └── admin.py         #   Tenant & user administration
│   ├── schemas/             # Pydantic request/response models
│   ├── services/            # Business logic layer
│   └── workers/             # Celery async task definitions
├── tests/                   # Pytest test suite
├── .env.example             # Environment variable template
├── requirements.txt         # Python dependencies
└── .gitignore
```

---

## Background Workers

Some operations (code generation, Git sync, validation of large schemas) run asynchronously via **Celery**.

```bash
# Start a Celery worker (in a separate terminal)
celery -A app.workers worker --loglevel=info
```

> Make sure Redis is running before starting the worker.

---

## Architecture

### High-Level System Overview

```mermaid
graph TB
    subgraph Clients["Clients"]
        Browser["Browser / Swagger UI"]
        CLI["CLI / SDK"]
        WS["WebSocket Client"]
    end

    subgraph Platform["LinkML Platform (FastAPI)"]
        direction TB

        subgraph MW["Middleware Layer"]
            CORS["CORS"]
            TM["Tenant Middleware"]
            AM["Audit Middleware"]
        end

        subgraph Auth["Auth & DI"]
            JWT["JWT Verification"]
            DI["Dependency Injection"]
        end

        subgraph API["API Routers (/api/v1)"]
            R_SCH["Schemas"]
            R_VAL["Validation"]
            R_GEN["Generators"]
            R_DIFF["Diff"]
            R_GIT["GitOps"]
            R_GOV["Governance"]
            R_REG["Registry"]
            R_ADM["Admin"]
        end

        subgraph SVC["Service Layer"]
            S_ENG["LinkML Engine"]
            S_DIFF["Semantic Diff"]
            S_GIT["GitOps Service"]
            S_GOV["Governance Service"]
            S_REG["Registry Service"]
            S_WS["WebSocket Manager"]
        end
    end

    subgraph Workers["Celery Workers"]
        W_GEN["generate_artifact"]
        W_LINT["lint_schema"]
    end

    subgraph Data["Data Stores"]
        PG[("PostgreSQL")]
        RD[("Redis")]
    end

    subgraph External["External Services"]
        GH["GitHub / GitLab"]
        S3["AWS S3"]
        NEP["AWS Neptune"]
        SPQ["SPARQL Endpoint"]
    end

    Browser & CLI --> MW
    WS --> S_WS
    MW --> Auth --> API
    API --> SVC
    SVC --> PG
    SVC --> RD
    SVC --> GH
    S_REG --> S3
    S_REG --> SPQ
    S_REG --> NEP
    API -.-> Workers
    Workers --> RD
    Workers --> S_ENG
```

### Request Lifecycle

```mermaid
sequenceDiagram
    participant C as Client
    participant CORS as CORS Middleware
    participant TM as Tenant Middleware
    participant AM as Audit Middleware
    participant JWT as JWT Verification
    participant R as Router
    participant S as Service Layer
    participant DB as PostgreSQL
    participant RD as Redis / Celery

    C->>CORS: HTTP Request
    CORS->>TM: Forward
    TM->>TM: Extract tenant_id (JWT / Header)
    TM->>AM: Set request.state.tenant_id
    AM->>AM: Log request metadata
    AM->>R: Forward to matched route
    R->>JWT: Verify Bearer token
    JWT-->>R: Claims / user_id
    R->>S: Call service method
    S->>DB: Async query (tenant-scoped)
    DB-->>S: Results
    alt Long-running task
        S->>RD: Dispatch Celery task
        RD-->>S: Task ID
    end
    S-->>R: Response data
    R-->>C: JSON Response
```


### Data Model

```mermaid
erDiagram
    Tenant ||--o{ User : has
    Tenant ||--o{ SchemaProject : owns
    SchemaProject ||--o{ SchemaBranch : contains
    SchemaBranch ||--o{ SchemaVersion : tracks
    SchemaVersion ||--o{ GeneratorJob : produces
    SchemaBranch ||--o{ PullRequest : source
    SchemaBranch ||--o{ PullRequest : target
    PullRequest ||--o{ Review : receives
    User ||--o{ UserRole : assigned
    UserRole }o--|| Role : references

    Tenant {
        uuid id PK
        string name
        string slug
    }
    User {
        uuid id PK
        uuid tenant_id FK
        string email
        string display_name
    }
    SchemaProject {
        uuid id PK
        uuid tenant_id FK
        string name
        string description
    }
    SchemaBranch {
        uuid id PK
        uuid project_id FK
        string name
        boolean is_default
    }
    SchemaVersion {
        uuid id PK
        uuid branch_id FK
        string version
        text yaml_content
        string ast_hash
        enum status
    }
    PullRequest {
        uuid id PK
        uuid source_branch_id FK
        uuid target_branch_id FK
        string title
        text diff_summary
        enum status
    }
    GeneratorJob {
        uuid id PK
        uuid version_id FK
        enum target
        enum status
        text output
    }
    Role {
        uuid id PK
        string name
        enum scope
    }
```
