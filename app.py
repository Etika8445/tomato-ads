from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from agent.engine import ask
from dashboards import router

app = FastAPI(title="Tomato Ads analyst")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
app.include_router(router)

@app.post("/api/ask")
async def api_ask(request: Request):
    try:
        body = await request.json()
        question = body.get("question", "") if isinstance(body, dict) else ""
    except Exception:
        question = ""
    r = ask(question)
    return {"answer": r["answer"], "value": r["value"], "sql": r["sql"], "chart": r.get("chart")}

@app.get("/api/health")
def health():
    return {"status": "ok"}

@app.get("/")
def home():
    return FileResponse("static/ads.html")

app.mount("/static", StaticFiles(directory="static"), name="static")