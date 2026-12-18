import json
import re
import sqlite3
from contextlib import closing
from threading import Lock
from uuid import uuid4

import pysbd
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from razdel import sentenize

import engine

app = FastAPI(title="Переводчик с учётом правок")
db_path = engine.BASE / ".runtime/documents.sqlite"
db_path.parent.mkdir(exist_ok=True)
with closing(sqlite3.connect(db_path)) as db, db:
    db.execute("CREATE TABLE IF NOT EXISTS documents (id TEXT PRIMARY KEY, revision INTEGER, body TEXT)")
inference = Lock()


class Source(BaseModel):
    text: str = Field(min_length=1, max_length=6000)


class Selection(BaseModel):
    revision: int = Field(ge=1)
    segment: int = Field(ge=0)
    start: int = Field(ge=0)
    end: int = Field(gt=0)
    selected: str = Field(min_length=1, max_length=5000)


class Suggest(Selection):
    style: str = Field(default="", max_length=400)


class Apply(Selection):
    replacement: str = Field(min_length=1, max_length=5000)


@app.exception_handler(engine.ModelError)
async def unavailable(request, exc):
    return JSONResponse(status_code=503, content={"detail": str(exc)})


def spans(text):
    splitter = pysbd.Segmenter(language="en", clean=False, char_span=True)
    return [[s.start, s.end - len(s.sent) + len(s.sent.rstrip())] for s in splitter.segment(text) if s.sent.strip()]


def public(key, rev, parts, ending):
    return {"id": key, "revision": rev, "ending": ending,
            "segments": [dict(p, sentences=spans(p["target"])) for p in parts]}


def read(key):
    with closing(sqlite3.connect(db_path)) as db:
        row = db.execute("SELECT revision,body FROM documents WHERE id=?", (key,)).fetchone()
    if row is None:
        raise HTTPException(404, "Документ не найден.")
    obj = json.loads(row[1])
    return row[0], obj["segments"], obj["ending"]


def pack(parts, ending):
    return json.dumps({"segments": parts, "ending": ending}, ensure_ascii=False)


@app.post("/api/documents")
def create(req: Source):
    parts, cursor = [], 0
    with inference:
        for paragraph in re.finditer(r"[^\r\n]+", req.text):
            for sentence in sentenize(paragraph.group()):
                a, b = paragraph.start() + sentence.start, paragraph.start() + sentence.stop
                try:
                    target = engine.translate(req.text[a:b])
                except ValueError as exc:
                    raise HTTPException(422, str(exc)) from exc
                parts.append({"gap": req.text[cursor:a], "source": req.text[a:b], "target": target, "locked": 0})
                cursor = b
    if not parts:
        raise HTTPException(422, "Введите русский текст.")
    key, ending = uuid4().hex, req.text[cursor:]
    with closing(sqlite3.connect(db_path)) as db, db:
        db.execute("INSERT INTO documents VALUES (?, 1, ?)", (key, pack(parts, ending)))
    return public(key, 1, parts, ending)


@app.get("/api/documents/{key}")
def get(key: str):
    return public(key, *read(key))


def checked(key, req):
    rev, parts, ending = read(key)
    if rev != req.revision:
        raise HTTPException(409, "Перевод уже обновился. Повторите выделение.")
    if req.segment >= len(parts):
        raise HTTPException(422, "Сегмент отсутствует.")
    text = parts[req.segment]["target"]
    if (req.start >= req.end or req.end > len(text) or text[req.start:req.end] != req.selected
            or not req.selected.strip()
            or not any(a <= req.start and req.end <= b for a, b in spans(text))):
        raise HTTPException(422, "Выделите текст в пределах одного предложения.")
    return rev, parts, ending


@app.post("/api/documents/{key}/suggest")
def suggest(key: str, req: Suggest):
    _, parts, _ = checked(key, req)
    part = parts[req.segment]
    text = part["target"]
    with inference:
        options = engine.suggestions(part["source"], text[:req.start], req.selected, text[req.end:], req.style)
    unique, seen = [], {req.selected.casefold().strip()}
    for word in options:
        if not isinstance(word, str):
            continue
        word = word.strip()
        if (not word or word.casefold() in seen or len(spans(word)) != 1 or "\n" in word
                or not re.search("[A-Za-z]", word) or re.search("[А-Яа-яЁё]", word)
                or len(word.split()) > max(5, len(req.selected.split()) * 3 + 2)):
            continue
        unique.append(word)
        seen.add(word.casefold())
    return {"revision": req.revision, "options": unique[:3]}


@app.post("/api/documents/{key}/apply")
def apply(key: str, req: Apply):
    rev, parts, ending = checked(key, req)
    word = req.replacement.strip()
    if not word or len(spans(word)) != 1:
        raise HTTPException(422, "Замена должна помещаться в одно предложение.")
    current = parts[req.segment]
    old = current["target"]
    protected_end = max(req.end, current["locked"])
    prefix = old[:req.start] + word + old[req.end:protected_end]
    tail = old[protected_end:]
    notice = ""
    with inference:
        new = prefix
        if tail:
            try:
                new = engine.translate(current["source"], prefix)
            except ValueError:
                new = ""
            if not new.startswith(prefix) or (tail.strip() and new == prefix):
                new = prefix + tail
                notice = "Сохранён прежний конец текущей фразы: модель не смогла продолжить точный префикс."
        current.update(target=new, locked=len(prefix))
        for previous in parts[:req.segment]:
            previous["locked"] = len(previous["target"])
        change = {"russian": current["source"], "english": new, "old": req.selected, "approved": word}
        for i in range(req.segment + 1, len(parts)):
            part = parts[i]
            if part["locked"]:
                continue
            updated = engine.contextual_translation(part["source"], part["target"], change)
            if updated.casefold() == new.casefold() and part["source"] != current["source"] and updated != part["target"]:
                notice += " Одно из следующих предложений сохранено в прежней редакции: модель повторила контекст."
            else:
                part["target"] = updated
    with closing(sqlite3.connect(db_path)) as db, db:
        count = db.execute("UPDATE documents SET revision=revision+1,body=? WHERE id=? AND revision=?",
                           (pack(parts, ending), key, rev)).rowcount
        if count != 1:
            raise HTTPException(409, "Другая правка уже сохранена. Обновите перевод.")
    return dict(public(key, rev+1, parts, ending), notice=notice)


app.mount("/", StaticFiles(directory=engine.BASE / "static", html=True), name="editor")
