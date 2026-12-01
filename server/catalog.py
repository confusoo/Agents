import base64
import json
import os
import re
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import yaml
from fastapi import APIRouter, Header, HTTPException
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/catalog")
sessions = {}
seed = json.loads(Path(__file__).with_name("catalog_seed.json").read_text())


@contextmanager
def database():
    path = Path(os.getenv("AGENT_EXCHANGE_CATALOG", Path.home() / ".agent-exchange" / "catalog.sqlite3"))
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    try:
        with db:
            db.execute("CREATE TABLE IF NOT EXISTS products (id TEXT PRIMARY KEY, owner TEXT, live TEXT, working TEXT, history TEXT NOT NULL DEFAULT '[]')")
            db.execute("CREATE TABLE IF NOT EXISTS releases (id TEXT, version TEXT, listing TEXT NOT NULL, PRIMARY KEY(id, version))")
            db.execute("BEGIN IMMEDIATE")
            for item in seed:
                db.execute("INSERT OR IGNORE INTO products(id,owner,live) VALUES(?,?,?)",
                           (item["id"], "demo-seed", json.dumps(item)))
            db.execute("INSERT OR IGNORE INTO releases SELECT id, json_extract(live, '$.version'), live FROM products WHERE live IS NOT NULL")
            yield db
    finally:
        db.close()


class Listing(BaseModel):
    type: str = Field(pattern="^(Skill|Agent)$")
    name: str = Field(min_length=1, max_length=120)
    tagline: str = Field(default="", max_length=180)
    description: str = Field(default="", max_length=10000)
    team: str = Field(default="", max_length=120)
    version: str = Field(default="1.0.0", max_length=40)
    instructions: str = Field(default="", max_length=40000)
    tags: list[str] = Field(default_factory=list, max_length=12)
    screenshots: list[dict[str, str]] = Field(default_factory=list, max_length=6)
    examples: list[dict[str, str]] = Field(default_factory=list, max_length=5)
    frontmatter: dict = Field(default_factory=dict)


class Change(BaseModel):
    action: str
    revision: int = 0
    listing: Listing | None = None
    comment: str = Field(default="", max_length=4000)


def actor(token, role=None):
    account = sessions.get(token or "")
    if not account or (role and account != role):
        raise HTTPException(403, "Switch to the appropriate demo account.")
    return account


@router.post("/session/{role}")
def session(role: str):
    if os.getenv("AGENT_EXCHANGE_DEMO_ACCOUNTS", "1") != "1" or role not in {"contributor", "reviewer"}:
        raise HTTPException(403, "Demo accounts are unavailable.")
    token = secrets.token_urlsafe(32)
    sessions[token] = role
    return {"token": token}


def clean(listing):
    data = listing.model_dump()
    for key in ("name", "team", "tagline", "description", "instructions", "version"):
        data[key] = data[key].strip()
    data["tags"] = list(dict.fromkeys(tag.strip() for tag in data["tags"] if tag.strip()))
    if any(len(tag) > 60 for tag in data["tags"]):
        raise HTTPException(422, "Keep each tag under 61 characters.")
    if not data["name"]:
        raise HTTPException(422, "Enter a product name.")
    for shot in data["screenshots"]:
        url = shot.get("url", "")
        for prefix, magic in (("image/png", b"\x89PNG\r\n\x1a\n"), ("image/jpeg", b"\xff\xd8\xff"), ("image/webp", b"RIFF")):
            if url.startswith(f"data:{prefix};base64,"):
                try:
                    image = base64.b64decode(url.split(",", 1)[1], validate=True)
                    if len(image) <= 2_000_000 and image.startswith(magic) and (prefix != "image/webp" or image[8:12] == b"WEBP"):
                        break
                except ValueError:
                    pass
        else:
            raise HTTPException(422, "Use PNG, JPEG or WebP screenshots up to 2 MB.")
    return data


@router.get("")
def catalog():
    with database() as db:
        return [json.loads(row["live"]) for row in db.execute("SELECT live FROM products WHERE live IS NOT NULL")]


@router.get("/workspace")
def workspace(x_demo_token: str | None = Header(default=None)):
    account = actor(x_demo_token)
    with database() as db:
        rows = db.execute("SELECT * FROM products WHERE owner=?", (account,)) if account == "contributor" else db.execute("SELECT * FROM products WHERE working IS NOT NULL")
        products = []
        for row in rows:
            working = json.loads(row["working"]) if row["working"] else None
            if account == "reviewer" and working["status"] != "In review":
                continue
            products.append({"id": row["id"], "working": working, "live": json.loads(row["live"]) if row["live"] else None, "history": json.loads(row["history"])})
        return products


@router.post("/draft")
def create(listing: Listing, x_demo_token: str | None = Header(default=None)):
    owner = actor(x_demo_token, "contributor")
    data = clean(listing)
    slug = re.sub(r"[^a-z0-9]+", "-", data["name"].lower()).strip("-")[:40].rstrip("-") or "product"
    id = f"{slug}-{uuid4().hex[:8]}"
    working = dict(data, status="Draft", revision=1)
    with database() as db:
        db.execute("INSERT INTO products(id,owner,working) VALUES(?,?,?)", (id, owner, json.dumps(working)))
    return {"id": id, "working": working}


@router.post("/product/{id}")
def change(id: str, request: Change, x_demo_token: str | None = Header(default=None)):
    action = request.action
    owner = actor(x_demo_token, "reviewer" if action in {"publish", "request-changes"} else "contributor")
    with database() as db:
        row = db.execute("SELECT * FROM products WHERE id=?", (id,)).fetchone()
        if not row or (owner == "contributor" and row["owner"] != owner):
            raise HTTPException(404, "Product not found.")
        working = json.loads(row["working"]) if row["working"] else None
        live = json.loads(row["live"]) if row["live"] else None
        history = json.loads(row["history"])
        if request.revision != (working["revision"] if working else 0):
            raise HTTPException(409, "This draft changed. Reopen it before making another change.")
        if action == "new-version" and live and not working:
            working = dict(Listing.model_validate(live).model_dump(), version="", status="Draft", revision=live.get("revision", 0))
        elif action in {"save", "submit"} and request.listing and working and working["status"] in {"Draft", "Changes requested"}:
            data = clean(request.listing)
            if data["type"] != working["type"]:
                raise HTTPException(422, "Product type is fixed after the first save.")
            working.update(data)
            if action == "submit":
                missing = [key for key in ("tagline", "description", "team", "instructions") if not working[key]]
                if missing:
                    raise HTTPException(422, "Complete " + ", ".join(missing) + " before submitting.")
                if any(not example.get(key, "").strip() for example in working["examples"] for key in ("title", "input", "result")):
                    raise HTTPException(422, "Complete the name, input and expected output of each example.")
                version = working["version"]
                if not re.fullmatch(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)", version):
                    raise HTTPException(422, "Enter a version such as 1.0.0.")
                if live and tuple(map(int,version.split("."))) <= tuple(map(int,live["version"].split("."))):
                    raise HTTPException(422, "Use a version higher than the published release.")
                working["status"] = "In review"
        elif working and working["status"] == "In review" and action in {"publish", "request-changes", "withdraw"}:
            if action == "publish":
                live = dict(Listing.model_validate(working).model_dump(), id=id, updated=datetime.now(timezone.utc).date().isoformat())
                db.execute("INSERT INTO releases VALUES(?,?,?)", (id, live["version"], json.dumps(live)))
            elif action == "withdraw":
                working["status"] = "Draft"
            else:
                if not request.comment.strip():
                    raise HTTPException(422, "Enter feedback for the author.")
                working["status"] = "Changes requested"
        else:
            raise HTTPException(409, "This action is unavailable for the current status.")
        working["revision"] += 1
        if action != "save":
            history.append({"action": action, "version": working["version"], "comment": request.comment.strip(), "at": datetime.now(timezone.utc).isoformat()})
        if action == "publish":
            live["revision"] = working["revision"]
            working = None
        db.execute("UPDATE products SET live=?,working=?,history=? WHERE id=?", (
            json.dumps(live) if live else None, json.dumps(working) if working else None, json.dumps(history), id))
        return {"id": id, "live": live, "working": working, "history": history}


@router.post("/import")
def import_markdown(body: dict, x_demo_token: str | None = Header(default=None)):
    actor(x_demo_token, "contributor")
    content = body.get("content", "")
    if not isinstance(content, str) or len(content) > 50000:
        raise HTTPException(422, "Use a Markdown file up to 50,000 characters.")
    match = re.match(r"^---\r?\n(.*?)\r?\n---\s*\r?\n(.*)$", content.lstrip("\ufeff"), re.S)
    try:
        metadata = yaml.safe_load(match[1]) if match else {}
        metadata = metadata or {}
        if not isinstance(metadata, dict):
            raise ValueError()
        supported = {"name", "description", "compatibility", "mode", "metadata", "model", "temperature", "tools", "permission", "hidden", "color", "steps"}
        kept = {key: value for key, value in metadata.items() if isinstance(key, str) and key in supported}
        json.dumps(kept, allow_nan=False)
    except (ValueError, TypeError, yaml.YAMLError):
        raise HTTPException(422, "The Markdown front matter is invalid or contains unsupported values.")
    return {"instructions": match[2] if match else content, "frontmatter": kept,
            "name": str(kept.get("name", "")), "tagline": str(kept.get("description", "")),
            "ignored": [str(key) for key in metadata if key not in kept]}


def package(data, id):
    metadata = dict(data.get("frontmatter", {}), description=data["tagline"])
    metadata.pop("name", None)
    if data["type"] == "Skill":
        metadata.update(name=id)
        metadata.setdefault("compatibility", "OpenCode")
    else:
        metadata.setdefault("mode", "primary")
    content = "---\n" + yaml.safe_dump(metadata, allow_unicode=True, sort_keys=False) + "---\n\n" + data["instructions"] + "\n"
    version = data["version"] if re.fullmatch(r"[a-zA-Z0-9.]+", data["version"]) else "draft"
    return PlainTextResponse(content, headers={"Content-Disposition": f'attachment; filename="{id}-{version}.md"'})


@router.get("/download/{id}")
def download(id: str, version: str | None = None):
    with database() as db:
        row = (
            db.execute("SELECT listing AS live FROM releases WHERE id=? AND version=?", (id, version)).fetchone()
            if version else db.execute("SELECT live FROM products WHERE id=?", (id,)).fetchone()
        )
        data = json.loads(row["live"]) if row and row["live"] else None
        if not data or (version and version != data["version"]):
            raise HTTPException(404, "Published release not found.")
        return package(data, id)


@router.get("/draft/{id}/download")
def draft_download(id: str, x_demo_token: str | None = Header(default=None)):
    account = actor(x_demo_token)
    with database() as db:
        row = db.execute("SELECT owner,working FROM products WHERE id=?", (id,)).fetchone()
        data = json.loads(row["working"]) if row and row["working"] else None
        if not data or (row["owner"] != account and not (account == "reviewer" and data["status"] == "In review")):
            raise HTTPException(404, "Draft not found.")
        return package(data, id)
