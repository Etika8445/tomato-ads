from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from agent.engine import ask
from dashboards import router

app = FastAPI(title="Tomato Ads analyst")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
app.include_router(router)

# Tells the /docs page that this endpoint takes a JSON body, so "Try it out" gets an editable box.
ASK_BODY = {"required": True, "content": {"application/json": {
    "schema": {"type": "object", "properties": {"question": {"type": "string"}}, "required": ["question"]},
    "example": {"question": "What was total ad spend?"}}}}

@app.post("/api/ask", openapi_extra={"requestBody": ASK_BODY})
async def api_ask(request: Request):
    try:
        body = await request.json()
        question = body.get("question", "") if isinstance(body, dict) else ""
    except Exception:
        question = ""
    r = ask(question)
    # contract: answer, value, sql. chart is an extra field for the UI.
    return {"answer": r["answer"], "value": r["value"], "sql": r["sql"], "chart": r.get("chart")}

@app.get("/api/ask")
def ask_help():
    return {"message": "Send a POST request with JSON {\"question\": \"...\"} to this URL. "
                       "Interactive docs: /docs"}

@app.get("/api/health")
def health():
    return {"status": "ok"}

@app.get("/")
def home():
    return FileResponse("static/ads.html")

app.mount("/static", StaticFiles(directory="static"), name="static")