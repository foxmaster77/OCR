# PHARMA OCR — Intelligent Invoice & Inventory Management

Local-first pharmacy purchase invoice digitization and inventory verification system built for departmental use.

## Tech Stack
- **Backend:** Python 3.12, FastAPI, SQLAlchemy, SQLite
- **OCR & Document Processing:** PaddleOCR, PP-StructureV3, pdfplumber, OpenCV, pypdfium2
- **Exports:** OpenPyXL (`.xlsx`), CSV
- **Frontend:** React, Vite, TypeScript, Tailwind CSS, Recharts, Framer Motion

## Project Structure
```text
PHARMA-OCR/
├── backend/
│   ├── app/
│   │   ├── api/            # FastAPI routers
│   │   ├── core/           # Config, database, logging
│   │   ├── models/         # SQLAlchemy ORM models
│   │   ├── schemas/        # Pydantic schemas
│   │   └── services/       # Modular ingestion, OCR, parser, validation, inventory, export
│   ├── tests/              # Pytest suite
│   └── requirements.txt
├── frontend/               # React + Vite + TypeScript + Tailwind UI
├── IMPLEMENTATION_PLAN.md
├── PROJECT_RULES.md
└── PROGRESS.md
```

## Quick Start (Development)
### Backend
```powershell
.\.venv\Scripts\uvicorn app.main:app --app-dir backend --reload --port 8000
```

### Frontend
```powershell
cd frontend
npm install
npm run dev
```
