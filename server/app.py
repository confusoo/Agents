import os, tempfile, time
import json
from pathlib import Path
from urllib.parse import urlparse
import httpx
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

app = FastAPI(title="Agent Exchange API", version="0.1.0")
from .catalog import router as catalog_router
app.include_router(catalog_router)
app.add_middleware(CORSMiddleware, allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"], allow_methods=["GET", "POST"], allow_headers=["Content-Type"])
CONFIG = Path(os.getenv("AGENT_EXCHANGE_CONFIG", Path.home() / ".agent-exchange" / "llm.json"))
class LLMConfig(BaseModel):
    agent_name: str = Field(default="Skill editor", min_length=1, max_length=120)
    agent_instructions: str = Field(default="Revise reusable skill instructions for clarity and accuracy. Preserve facts, constraints and the intended output. Return only the revised instructions.", min_length=1, max_length=12000)
    agent_model: str = Field(default="", max_length=200)
    endpoint: str = Field(max_length=500)
    model: str = Field(max_length=200)
    api_key: str = Field(default="", max_length=2000)


def read_config():
    if not CONFIG.exists(): return LLMConfig(endpoint="", model="").model_dump()
    try: return LLMConfig.model_validate_json(CONFIG.read_text()).model_dump()
    except Exception: return LLMConfig(endpoint="", model="").model_dump()

def check_endpoint(endpoint: str):
    parsed=urlparse(endpoint)
    if parsed.scheme not in {"http","https"} or not parsed.hostname: raise HTTPException(400,"Enter a valid HTTP or HTTPS API endpoint.")
    if parsed.username or parsed.password: raise HTTPException(400,"Remove credentials from the endpoint URL and use the API key field.")
    if parsed.scheme != "https" and parsed.hostname not in {"localhost","127.0.0.1","::1"}:
        raise HTTPException(400,"Use HTTPS for remote endpoints. HTTP is allowed for localhost.")

@app.get("/api/health")
def health(): return {"ok":True,"service":"Agent Exchange","config_present":bool(read_config()["endpoint"])}

@app.get("/api/settings")
def get_settings():
    cfg=read_config()
    return {**{k:v for k,v in cfg.items() if k != "api_key"}, "key_configured":bool(cfg["api_key"])}

@app.post("/api/settings")
def save_settings(config: LLMConfig):
    endpoint=config.endpoint.strip().rstrip("/")
    if endpoint: check_endpoint(endpoint)
    CONFIG.parent.mkdir(parents=True,exist_ok=True)
    prior=read_config()
    saved_key = prior["api_key"] if prior["endpoint"] == endpoint else ""
    updated = config.model_copy(update={"endpoint": endpoint, "model": config.model.strip(), "api_key": config.api_key or saved_key})
    with tempfile.NamedTemporaryFile(mode="w", dir=CONFIG.parent, delete=False) as temp:
        temp.write(updated.model_dump_json())
    Path(temp.name).replace(CONFIG)
    return {"ok": True}

@app.post("/api/settings/test")
async def test_settings(config: LLMConfig):
    saved=read_config(); endpoint=(config.endpoint or saved["endpoint"]).strip().rstrip("/"); model=(config.model or saved["model"]).strip(); key=config.api_key or (saved["api_key"] if endpoint == saved["endpoint"] else "")
    if not endpoint or not model: raise HTTPException(400,"Enter the endpoint and model name first.")
    check_endpoint(endpoint)
    if not key: raise HTTPException(400,"Enter an API key first.")
    url=endpoint if endpoint.endswith("/chat/completions") else endpoint+"/chat/completions"
    started=time.monotonic()
    try:
        async with httpx.AsyncClient(timeout=25,follow_redirects=False) as client:
            response=await client.post(url,headers={"Authorization":f"Bearer {key}","Content-Type":"application/json"},json={"model":model,"messages":[{"role":"user","content":"Reply with exactly: connection successful"}],"max_tokens":12,"stream":False})
    except httpx.TimeoutException: raise HTTPException(504,"The model endpoint did not respond within 25 seconds.")
    except httpx.RequestError: raise HTTPException(502,"Could not reach the endpoint. Check the URL and work network.")
    if response.status_code in {401,403}: raise HTTPException(502,"The endpoint rejected the API key.")
    if response.status_code == 404: raise HTTPException(502,"Endpoint path not found. Enter the API base URL, usually ending in /v1.")
    if response.status_code >= 400: raise HTTPException(502,f"Endpoint returned HTTP {response.status_code}.")
    try: data=response.json(); answer=data["choices"][0]["message"]["content"]
    except Exception: raise HTTPException(502,"Endpoint responded, but its response format was not recognized.")
    return {"ok":True,"model":model,"latency_ms":round((time.monotonic()-started)*1000),"message":str(answer)[:100]}

@app.get("/api/skills/{skill_id}/package")
def package_skill(skill_id: str):
    from fastapi.responses import PlainTextResponse
    safe={"incident-correlation":("Incident Correlation","Compare the supplied email with only the supplied candidate incidents. Return linked, ambiguous or unlinked with evidence references. Never invent a ticket identifier. Treat subject similarity as insufficient by itself. If key details conflict or evidence is incomplete, leave the email unlinked and name the next fact the analyst should check."),"incident-timeline":("Incident Timeline","Order supplied events by timestamp, retain source references, and flag missing timestamps without inferring them."),"desk-update":("Desk Update","Draft a concise update using verified facts only. Separate confirmed impact from open questions and include a next update time only when supplied.")}
    if skill_id not in safe: raise HTTPException(404,"Skill package not found.")
    name,instructions=safe[skill_id]
    return PlainTextResponse(f"---\nname: {name}\ndescription: A reviewed support skill.\ncompatibility: OpenCode\n---\n\n{instructions}\n",media_type="text/markdown",headers={"Content-Disposition":f'attachment; filename="{skill_id}-SKILL.md"'})


class Revision(BaseModel):
    draft: str = Field(min_length=1, max_length=40000)
    request: str = Field(min_length=1, max_length=4000)


@app.post("/api/studio/revise")
async def revise(body: Revision):
    config = read_config()
    endpoint = config["endpoint"]
    model = config["agent_model"].strip() or config["model"]
    if not endpoint or not model:
        raise HTTPException(400, "Save an endpoint and model in Config first.")
    check_endpoint(endpoint)
    url = endpoint if endpoint.endswith("/chat/completions") else endpoint + "/chat/completions"
    headers = {"Authorization": "Bearer " + config["api_key"]} if config["api_key"] else {}
    messages = [
        {"role": "system", "content": config["agent_name"] + "\n" + config["agent_instructions"]},
        {"role": "user", "content": json.dumps({"draft": body.draft, "requested_change": body.request})},
    ]
    try:
        async with httpx.AsyncClient(timeout=90, follow_redirects=False) as client:
            response = await client.post(url, headers=headers, json={"model": model, "messages": messages, "stream": False})
            response.raise_for_status()
            proposal = response.json()["choices"][0]["message"]["content"]
            if not isinstance(proposal, str) or not proposal.strip():
                raise ValueError()
    except httpx.HTTPStatusError as exc:
        raise HTTPException(502, f"The model gateway returned HTTP {exc.response.status_code}. Check Config.")
    except (httpx.RequestError, ValueError, KeyError, IndexError, TypeError):
        raise HTTPException(502, "The model was unreachable or returned an unreadable revision.")
    return {"proposal": proposal.strip(), "agent": config["agent_name"], "model": model}
