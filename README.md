# Urban Air Quality Assistant

The Urban Air Quality Assistant is a modern, responsive web application for exploring modelled outdoor air quality, receiving household-specific indoor air quality guidance, and chatting with an intelligent assistant powered by the Google Gemini API.

## Live Deployment

- **Frontend Application (Vercel):** [https://urban-air-quality-assistant-zeta.vercel.app/](https://urban-air-quality-assistant-zeta.vercel.app/)
- **Backend API (Render):** [https://urban-air-quality-assistant-api.onrender.com/](https://urban-air-quality-assistant-api.onrender.com/)

---

## Features

- **City Search & Geocoding:** Search and select cities worldwide with coordinate validation.
- **Real-Time Air Quality:** Live pollutant readings (PM2.5, PM10, NO2, O3, SO2, CO) and 48-hour hourly forecasts via Open-Meteo.
- **Family & Health Recommendations:** Tailored advice for children, elderly, and individuals with respiratory conditions.
- **Household Context:** Customized recommendations based on indoor air purifiers, fuel types (LPG, electricity, solid fuels), and ventilation conditions.
- **Intelligent Air Quality Assistant:** Conversational AI powered by the **Google Gemini API** (`gemini-3.5-flash-lite`) providing concise, safe, and context-grounded answers.
- **Best Outdoor Timing:** Automated hourly forecast analysis identifying the cleanest windows for outdoor exercise or taking children out.
- **Session-Bounded Chat:** Preserves context within the selected city while guarding against stale data.

---

## Architecture & Technology Stack

- **Frontend:** React 19, TypeScript, Vite, CSS Modules / responsive layout, deployed on **Vercel**.
- **Backend:** FastAPI, Pydantic, HTTPX, deployed on **Render**.
- **AI Inference:** **Google Gemini API** (`gemini-3.5-flash-lite`) for fast, cloud-based conversational responses. (Optional local Ollama fallback for offline development).
- **External Data:** Open-Meteo Air Quality & Geocoding APIs.

---

## Production Configuration

### Backend (Render)
Configure the following environment variables in the Render Dashboard:

| Variable | Description | Example / Recommended Value |
| :--- | :--- | :--- |
| `GEMINI_API_KEY` | Google AI Studio API key | `AQ.Ab8RN6...` |
| `GEMINI_MODEL` | Gemini model tag | `gemini-3.5-flash-lite` |
| `GEMINI_TIMEOUT_SECONDS` | API request timeout | `60` |
| `CORS_ORIGINS` | Allowed frontend origins | `https://urban-air-quality-assistant-zeta.vercel.app` |

### Frontend (Vercel)
Configure the backend connection in Vercel project settings:

| Variable | Description | Value |
| :--- | :--- | :--- |
| `VITE_API_BASE_URL` | Deployed backend API base URL | `https://urban-air-quality-assistant-api.onrender.com` |

---

## Local Development Setup

### 1. Prerequisites
- Python 3.12 or compatible Python 3 runtime
- Node.js 22 or compatible Node.js runtime
- npm
- Free Google Gemini API key from [Google AI Studio](https://aistudio.google.com/apikey)

### 2. Backend Setup
```powershell
cd urban-air-quality-assistant/backend
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Add your `GEMINI_API_KEY` in `backend/.env`:
```env
GEMINI_API_KEY=your_gemini_api_key_here
GEMINI_MODEL=gemini-3.5-flash-lite
```

Start the API:
```powershell
python main.py
```
Backend runs at `http://127.0.0.1:8000`.

### 3. Frontend Setup
```powershell
cd urban-air-quality-assistant/frontend
npm ci
Copy-Item .env.example .env
npm run dev
```
Frontend runs at `http://localhost:5173`.

---

## Verification & Testing

### Backend Tests
```powershell
cd urban-air-quality-assistant/backend
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

### Frontend Tests, Lint & Build
```powershell
cd urban-air-quality-assistant/frontend
npm test
npm run lint
npm run build
```

---

## Data Limitations

Open-Meteo readings are modelled outdoor estimates, not measurements from an indoor sensor or local ground station. Indoor air quality is not inferred from outdoor concentrations. Missing readings remain missing rather than being replaced with zero or invented values.

---

## License

MIT. See [LICENSE](LICENSE).
