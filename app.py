"""Local web server. It keeps nothing: school data lives in the browser and in saved files."""
import threading
from pathlib import Path

from fastapi import Body, Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from chat import ChatError, ask_model, blank, chat
from core import InputError, School, check, twelve
from excel import data_to_xlsx, timetable_to_xlsx
from reader import read
from solver import generate

STATIC = Path(__file__).parent / "static"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
app = FastAPI(title="Timetable generator")
# shortcut: one timetable at a time and no upload limits, add a queue and limits before public hosting
solving = threading.Lock()


@app.middleware("http")
async def always_fresh(request: Request, call_next):
    """Browsers may keep files, but must ask first, so an update shows at once."""
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-cache"
    return response


async def body(request: Request):
    return await request.body()


@app.get("/")
def home():
    return FileResponse(STATIC / "index.html")


@app.post("/api/generate")
def api_generate(data: dict = Body(), seconds: int = Body(120)):
    if not solving.acquire(blocking=False):
        raise HTTPException(409, "Another timetable is being generated. Try again when it finishes.")
    try:
        r = generate(data, min(max(seconds, 5), 1800))
        return {**r, "rules": [twelve(x) for x in r["rules"]]} if r.get("rules") else r
    except InputError as e:
        return {"status": "input", "problems": [twelve(p) for p in e.problems]}
    finally:
        solving.release()


@app.post("/api/chat")
def api_chat(message: str = Body(), data: dict = Body(), entries: list | None = Body(None), history: list = Body([]),
             document: bool = Body(False), image: str | None = Body(None),
             now: str = Body("")):
    try:
        return chat(message[:20000], data, entries, history, document, image, now)
    except ChatError as e:
        raise HTTPException(503, str(e))


@app.post("/api/check")
def api_check(data: dict = Body(), entries: list = Body()):
    try:
        return {"issues": [{**x, "message": twelve(x["message"])} for x in check(School(data), entries)]}
    except InputError as e:
        return {"issues": [{"message": twelve(p), "entries": []} for p in e.problems]}


@app.post("/api/read")
def api_read(content: bytes = Depends(body)):
    try:
        return read(content)
    except InputError as e:
        raise HTTPException(400, twelve("\n".join(e.problems)))


@app.post("/api/export")
def api_export(data: dict = Body(), entries: list | None = Body(None)):
    try:
        return Response(data_to_xlsx(data) if entries is None else timetable_to_xlsx(data, entries), media_type=XLSX)
    except InputError as e:
        raise HTTPException(400, twelve("\n".join(e.problems)))


def warm_up():
    """Load the language model at the start: the first load from disk can take minutes."""
    try:
        ask_model("hello", blank())
    except ChatError:
        pass  # the chat itself tells the user what is wrong


app.mount("/static", StaticFiles(directory=STATIC), name="static")

if __name__ == "__main__":
    import uvicorn
    import webbrowser
    threading.Thread(target=warm_up, daemon=True).start()
    threading.Timer(1, webbrowser.open, ["http://127.0.0.1:8000"]).start()
    uvicorn.run(app, host="127.0.0.1", port=8000)
