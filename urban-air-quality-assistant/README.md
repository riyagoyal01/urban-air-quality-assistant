# Urban Air Quality Assistant

The Urban Air Quality Assistant is a React and FastAPI application for exploring modelled outdoor air quality and receiving household-specific indoor guidance and practical chat responses.

## Features

- City search and location selection
- Open-Meteo current pollutant readings and hourly PM2.5 data
- Outdoor family recommendations and best-timing calculations
- Household purifier and cooking-fuel preferences
- Context-aware indoor air advice
- AI-powered assistant supporting both **Google Gemini API** (production) and **Local Ollama** (offline development)
- Bounded, session-aware chat history

## Architecture

- `frontend/`: React 19, TypeScript, and Vite user interface
- `backend/main.py`: FastAPI application, validation, and recommendation endpoints
- `backend/tests/`: Backend unit and reliability test suites
- **AI Inference Engine:**
  - **Google Gemini API** (`gemini-3.5-flash-lite` by default): High-performance cloud inference via REST API. Used automatically when `GEMINI_API_KEY` is configured.
  - **Local Ollama** (`qwen3:4b`): Offline local inference fallback when running locally without a cloud key.
- **External Data:** Open-Meteo provides external location and modelled air-quality data.

## Technology Stack

- React 19
- TypeScript
- Vite
- FastAPI
- Pydantic
- HTTPX
- Google Gemini API (`gemini-3.5-flash-lite`)
- Ollama with `qwen3:4b`

## Prerequisites

- Python 3.12 or compatible Python 3 runtime
- Node.js 22 or compatible Node.js runtime
- npm
- **Either** a free Google Gemini API key (from [Google AI Studio](https://aistudio.google.com/apikey)) **or** a local Ollama installation
- Internet access for Open-Meteo and cloud AI requests

## Backend Setup

```powershell
cd urban-air-quality-assistant/backend
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Configure your environment variables in `.env` (see [Environment Variables](#environment-variables)).

Start the backend API:

```powershell
python main.py
```

The default API URL is `http://127.0.0.1:8000`.

## Frontend Setup

```powershell
cd urban-air-quality-assistant/frontend
npm ci
Copy-Item .env.example .env
npm run dev
```

The Vite frontend defaults to `http://localhost:5173`.

## AI Inference Configuration

The assistant automatically routes chat requests based on available environment variables:

### 1. Google Gemini API (Recommended for Production & Cloud Hosting)

1. Get a free API key at [Google AI Studio](https://aistudio.google.com/apikey).
2. Set the key in your environment or `backend/.env`:
   ```env
   GEMINI_API_KEY=your_gemini_api_key_here
   GEMINI_MODEL=gemini-3.5-flash-lite
   GEMINI_TIMEOUT_SECONDS=60
   ```

When `GEMINI_API_KEY` is present, all chat requests automatically use Gemini Cloud.

### 2. Local Ollama (Offline Development)

If `GEMINI_API_KEY` is not set, the backend seamlessly falls back to your local Ollama instance:

1. Install and start Ollama:
   ```powershell
   ollama pull qwen3:4b
   ollama serve
   ```
2. Keep Ollama running on `http://127.0.0.1:11434`.

## Environment Variables

### Backend (`backend/.env.example`)

- `BACKEND_HOST`: FastAPI bind host (default: `127.0.0.1`)
- `BACKEND_PORT`: FastAPI bind port (default: `8000`)
- `CORS_ORIGINS`: Comma-separated allowed frontend origins
- `GEMINI_API_KEY`: Google Gemini API key (enables Gemini cloud inference)
- `GEMINI_MODEL`: Gemini model tag (default: `gemini-3.5-flash-lite`)
- `GEMINI_TIMEOUT_SECONDS`: Gemini request timeout (default: `60`)
- `OLLAMA_HOST`: Local Ollama base URL (default: `http://127.0.0.1:11434`)
- `OLLAMA_MODEL`: Ollama model name (default: `qwen3:4b`)
- `OLLAMA_TIMEOUT_SECONDS`: Ollama request timeout (default: `60`)
- `AIR_QUALITY_URL`: Open-Meteo air-quality endpoint
- `AIR_QUALITY_TIMEOUT_SECONDS`: Air-quality request timeout
- `LOCATION_URL`: Open-Meteo geocoding endpoint
- `LOCATION_TIMEOUT_SECONDS`: Location-request timeout

### Frontend (`frontend/.env.example`)

- `VITE_API_BASE_URL`: FastAPI base URL (e.g. `http://127.0.0.1:8000` or deployed backend URL)

*Note: Frontend variables are bundled into browser code, so never place private API keys in `frontend/.env`.*

## Verification

Check the backend health endpoint:

```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/health"
```

Run backend unit and reliability tests:

```powershell
cd urban-air-quality-assistant/backend
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Run frontend tests, linting, and build verification:

```powershell
cd urban-air-quality-assistant/frontend
npm test
npm run lint
npm run build
```

## Data Limitations

Open-Meteo readings are modelled outdoor estimates, not measurements from an indoor sensor or local ground station. Indoor air quality is not inferred from outdoor concentrations. Missing readings remain missing rather than being replaced with zero or invented values.
