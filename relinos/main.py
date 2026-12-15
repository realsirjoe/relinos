import logging
import json 
import html
from urllib.parse import quote
from pathlib import Path
import uuid
import re

from fastapi import FastAPI, HTTPException, Request, Query
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, StrictInt, StrictFloat
from starlette.types import Scope

from relinos.config import debugDirPath, serverName

from relinos.scraping_api import Action, Pagination, ScrapingException, APIException, Routine, getRoutine, searchRoutines, searchExtractions, RoutineParam, getBrowser, returnBrowser, ExtractionMeta, addExtraction, getExtraction, searchExtractions, deleteExtraction, addRoutine, kindStr, deleteRoutine, saveStorage, deleteStorage, sha1, checkDuplicateNames
from relinos.normalize import urlToDomain, keyCounts
from relinos.parse import getCoverageScore, ParseException, JsonType
from relinos.tools import serialize, deserialize

logger = logging.getLogger(__name__)

checkDuplicateNames()

class ActionModel(BaseModel):
    typ: str
    v0: str = ""
    v1: str = ""

typExtraction = "extraction"
typRoutine = "routine"

def parseActions(modelActions: list[ActionModel]|list[tuple[str, str, str]]) -> list[Action]:
    actions = []
    for a in modelActions:
        if isinstance(a, tuple):
            action = Action(a[0], a[1], a[2])
        elif isinstance(a, ActionModel):
            action = Action(a.typ, a.v0, a.v1)
        else:
            raise Exception(f"Could not parse actions, invalid type {type(modelActions)}")
        actions.append(action)

    return actions

def parsePagination(modelPagination: tuple[str, str]|None) -> Pagination|None:
    if modelPagination:
        pagination = Pagination(modelPagination[0], modelPagination[1])
    else:
        pagination = None

    return pagination

class CreateSessionModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    otpEmail: str = ""
    otpEmailPassword: str = ""

    totpUri: str = ""

class GetRequestModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str
    render: bool = False
    actions: list[ActionModel] | list[tuple[str, str, str]] = []
    pagination: tuple[str, str] | None = None

    format: str = "html"
    extraction: str|dict[str, JsonType] = ""

    debug: bool = False
    cache: str = "0s"
    includeMeta: bool = False
    proxy: str = ""

    sessionID: str = ""

class RoutineParamModel(BaseModel):
    description: str = ""
    default: str = ""
    kind: str = kindStr 

    model_config = ConfigDict(extra="forbid")

class AddRoutineRequestModel(GetRequestModel):
    description: str = ""
    params: dict[str, RoutineParamModel] = {}

class RoutineRequestModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    # need to use Strict otherwise bool is valid
    params: dict[str, StrictInt|StrictFloat|str] = {}

    format: str = "html"
    extraction: str|dict[str, JsonType] = ""

    debug: bool = False
    cache: str = "0s"
    includeMeta: bool = False
    proxy: str = ""

    sessionID: str = ""

# When adding an extraction we actually run it to ensure its working. 
# This can be done by specifying a valid /get or a valid /do request body
class AddExtractionViaGetModel(GetRequestModel):
    description: str = ""

class AddExtractionViaDoModel(RoutineRequestModel):
    description: str = ""

# debug files are cached for 1 year since they practically never change once get/getMulti response returned
class CachedStaticFiles(StaticFiles):
    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)

        if response.status_code == 200:
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"

        return response

durationRe = re.compile(r"(\d+)([smhdy])")
def durationToSeconds(duration: str) -> tuple[int, Exception|None]:
    match = durationRe.fullmatch(duration)
    if not match:
        return 0, Exception(f"Cannot convert invalid duration '{duration}' to seconds")

    amount = int(match.group(1))
    unit = match.group(2)
    if unit == "s":
        return amount, None
    elif unit == "m":
        return amount * 60, None
    elif unit == "h":
        return amount * 60 * 60, None
    elif unit == "d": 
        return amount * 60 * 60 * 24, None
    elif unit == "y": 
        return int(amount * 60 * 60 * 24 * 365.24), None

    return 0, Exception(f"Cannot convert invalid duration '{duration}' to seconds")

app = FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
app.mount("/debug/files", CachedStaticFiles(directory=debugDirPath), name="debug")

@app.exception_handler(HTTPException)
async def customExceptionHandler(request: Request, exc: HTTPException) -> Response:
    # use FastAPI's normal behavior
    data = { "detail": exc.detail }
    headers = dict(exc.headers or {})
    if hasattr(request.state, "sessionID"):
        if getattr(request.state, "userDebug", False):
            headers["X-Debug-URL"] = serverName + f"/debug/{sha1(request.state.sessionID)}"

    return JSONResponse(
        status_code=exc.status_code,
        content=data,
        headers=headers,
    )

@app.exception_handler(Exception)
async def globalExceptionHandler(request: Request, exc: Exception) -> Response:
    if isinstance(exc, HTTPException):
        httpExc = exc
    elif isinstance(exc, APIException):
        httpExc = HTTPException(status_code=exc.statusCode, detail=str(exc))
    elif isinstance(exc, (ScrapingException, ParseException)):
        httpExc = HTTPException(status_code=422, detail=str(exc))
    else:
        httpExc = HTTPException(status_code=500, detail="Internal Error")

    return await customExceptionHandler(request, httpExc)

@app.get("/ping")
async def ping() -> JSONResponse:
    return None

@app.post("/sessions")
async def createSession(req: CreateSessionModel|None = None) -> JSONResponse:
    if req and ((req.otpEmail == "") != (req.otpEmailPassword == "")):
        raise HTTPException(status_code=400, detail="otpEmail and otpEmailPassword always must be specified together")

    config = {}
    if req and req.otpEmail:
        config["otpEmail"] = req.otpEmail
        config["otpEmailPassword"] = req.otpEmailPassword

    if req and req.totpUri:
        config["totpUri"] = req.totpUri

    sessionID = str(uuid.uuid4().hex)
    await saveStorage(sessionID, config=config, updateOnly=False)
    return JSONResponse({ "sessionID": sessionID })

@app.delete("/sessions/{sessionID}")
async def deleteSession(request: Request, sessionID: str) -> None:
    deleteStorage(sessionID)

# Practically guessing any uuid4 is impossible ( sessionSignature is derived from uuid4 sessionID )
# Even with 1 billion tries per second it would take vastly longer than the age of the universe.
@app.get("/debug/{sessionSignature}", response_class=HTMLResponse)
async def debugSession(sessionSignature: str) -> HTMLResponse:
    if not sessionSignature.isalnum():
        raise HTTPException(status_code=400, detail="Invalid sessionSignature")

    sessionDir = Path(debugDirPath) / sessionSignature

    if not sessionDir.is_dir():
        return HTMLResponse("Not found", status_code=404)

    files = []
    for path in sorted(sessionDir.iterdir()):
        if path.is_file():
            files.append(
                f'<li><a href="/debug/files/{sessionSignature}/{quote(path.name)}">'
                f'{html.escape(path.name)}</a></li>'
            )

    return HTMLResponse(f"""
    <html>
        <body>
            <h1>Session Signature {sessionSignature}</h1>
            <ul>
                {''.join(files)}
            </ul>
        </body>
    </html>
    """)

@app.get("/search")
async def search(q: str = "") -> Response:
    data = []

    extractions = searchExtractions(term=q)
    # only displays some properties
    for e in extractions:
        data.append({"name": e.name, "description": e.description, "domain": e.domain, "url": e.url, "type": "extraction"})

    for r in searchRoutines(q):
        r["type"] = "routine"
        data.append(r)

    data = sorted(data, key=lambda x: x["name"])
    return JSONResponse(data)

@app.get("/routines")
async def search_routines(q: str = "") -> Response:
    return JSONResponse(searchRoutines(q))

@app.post("/routines/{routineName}")
async def add_routine(request: Request, routineName: str, req: AddRoutineRequestModel, overwrite: bool = Query(False)) -> Response:
    actions = parseActions(req.actions) 
    pagination = parsePagination(req.pagination)

    maxCacheAge, err = durationToSeconds(req.cache)
    if err: raise HTTPException(status_code=400, detail=f"Invalid cache duration '{req.cache}', valid examples '30s', '10m', '1h', '7d', '10y'")

    paramNames = set()
    paramNames.update(Routine.getParamRefs(req.url))
    paramNames.update(Routine.getParamRefs(actions))
    paramNames.update(Routine.getParamRefs(pagination))

    # parsing routine params
    routineParams = {}
    for pName in paramNames:
        pModel = req.params.get(pName, None)
        if pModel == None:
            routineParams[pName] = RoutineParam()
        else:
            routineParams[pName] = RoutineParam(
                description=pModel.description, 
                default=pModel.default, kind=pModel.kind
            )

    if not isinstance(req.extraction, str):
        raise APIException("Routines cannot contain inline extractions. Create the extraction first and reference it by name.")

    routine = Routine(
        name=routineName, description=req.description, params=routineParams, 
        url=req.url, render=req.render, actions=actions, 
        pagination=pagination, extraction=req.extraction
    )

    # this patches the routine to check if transforms are valid
    routine.patch({k:k for k in paramNames})

    addRoutine(routine, overwrite=overwrite)

    return JSONResponse(serialize(routine))

@app.get("/routines/{routineName}", response_class=HTMLResponse)
async def routine_details(request: Request, routineName: str) -> Response:
    routine, success = getRoutine(routineName)
    if not success: raise HTTPException(status_code=404, detail=f"Unknown routine '{routineName}'")
    routineData = serialize(routine)
    routineData["type"] = typRoutine
    return JSONResponse(routineData)

@app.delete("/routines/{routineName}", response_class=HTMLResponse)
async def delete_routine(request: Request, routineName: str) -> None:
    deleteRoutine(routineName)

@app.get("/do", response_class=HTMLResponse)
async def routine(request: Request, req: RoutineRequestModel) -> Response:
    if req.sessionID:
        request.state.sessionID = req.sessionID 
        useStorage = True
    else:
        request.state.sessionID = uuid.uuid4().hex
        useStorage = False

    request.state.userDebug = req.debug

    routine, success = getRoutine(req.name)
    if not success:
        raise HTTPException(status_code=404, detail=f"Unknown routine '{req.name}'")
    assert routine != None

    maxCacheAge, err = durationToSeconds(req.cache)
    if err: raise HTTPException(status_code=400, detail=f"Invalid cache duration '{req.cache}', valid examples '30s', '10m', '1h', '7d', '10y'")

    #TODO this and on /get, gets a browser even if we have a cached version
    browserInfo = None
    if routine.render:
        browserInfo = getBrowser()
        if browserInfo == None:
            raise APIException("All browsers busy")
    try:
        data, contentType, finalUrl, isMultiPage, sessionID = await routine.do(
            params={k: str(v) for k, v in req.params.items()},
            fmt=req.format, 
            extraction=req.extraction, 
            maxCacheAge=maxCacheAge, 
            debug=req.debug, 
            proxy=req.proxy,
            browser=browserInfo,
            sessionID=request.state.sessionID,
            useStorage=useStorage
        )
    except:
        raise 
    finally:
        if browserInfo:
            returnBrowser(browserInfo.id)

    headers = {}
    if req.debug: 
        headers["X-Debug-URL"] = serverName + f"/debug/{sha1(sessionID)}"
    if req.includeMeta:
        return Response(
            json.dumps({
                "contentType": contentType, 
                "finalUrl": finalUrl, 
                "isMultiPage": isMultiPage, 
                "data": data}), 
            media_type="application/json; charset=utf-8",
            headers=headers
        )
    else:
        return Response(data, media_type=contentType, headers=headers)

@app.get("/extractions")
async def search_extractions(q: str = "", domain: str = "") -> Response:
    extractions = searchExtractions(term=q, domain=domain)
    # only displays some properties
    data = []
    for e in extractions:
        data.append({"name": e.name, "description": e.description, "domain": e.domain, "url": e.url})

    return JSONResponse(data)

@app.get("/extractions/{extractionName}", response_class=HTMLResponse)
async def extraction_details(request: Request, extractionName: str) -> Response:
    meta, xpathschema, success = getExtraction(extractionName, "xpathschema.json")

    if not success: raise HTTPException(status_code=404, detail=f"Unknown extraction '{extractionName}'")
    assert isinstance(meta, ExtractionMeta)

    return JSONResponse({
        "name": meta.name,
        "type": typExtraction,
        "description": meta.description,
        "domain": meta.description,
        "url": meta.url,
        "keyCount": meta.keyCount,
        "keyCoverage": meta.keyCoverage,
        "coverageScore": meta.coverageScore,
        "extraction": json.loads(xpathschema)
    })

@app.post("/extractions/{extractionName}")
async def add_extraction(request: Request, extractionName: str, req: AddExtractionViaGetModel|AddExtractionViaDoModel, overwrite: bool = Query(False)) -> None:
    if req.extraction == "":
        raise HTTPException(status_code=422, detail=f"The 'extraction' key is missing, specify an xpathschema")
    if isinstance(req.extraction, str):
        raise HTTPException(status_code=422, detail=f"Must specify a full xpathschema inside 'extraction' not a name")

    if isinstance(req, AddExtractionViaGetModel):
        # interpret as /get
        reqData = GetRequestModel(
            url=req.url, render=req.render, actions=req.actions, pagination=req.pagination, 
            format="json", extraction=req.extraction, debug=False, cache=req.cache, includeMeta=True, proxy=req.proxy, sessionID=req.sessionID
        )
        response = await get(request, reqData)
    else:
        # interpret as /do
        reqData2 = RoutineRequestModel(
            name=req.name, params=req.params, format="json", extraction=req.extraction, 
            debug=False, cache=req.cache, includeMeta=True, proxy=req.proxy, sessionID=req.sessionID
        )
        response = await routine(request, reqData2)
    d = json.loads(bytes(response.body))

    resultData = json.loads(d["data"])
    keyCount, _, keyCoverage = keyCounts(resultData)
    coverageScore, _ = getCoverageScore(resultData)

    extractionMeta = ExtractionMeta(
        name=extractionName, description=req.description, 
        domain=urlToDomain(d["finalUrl"]), url=d["finalUrl"], 
        keyCount=keyCount, keyCoverage=keyCoverage, coverageScore=coverageScore
    )
    addExtraction(extractionMeta, filename="xpathschema.json", fileData=json.dumps(req.extraction, indent=4, ensure_ascii=False), overwrite=overwrite)

@app.delete("/extractions/{extractionName}", response_class=HTMLResponse)
async def delete_extraction(request: Request, extractionName: str) -> None:
    deleteExtraction(extractionName)

@app.post("/import")
async def importFile(request: Request, overwrite: bool = Query(False)) -> None:
    body = await request.body()
    data = json.loads(body)
    typ = data["type"]
    del data["type"] # to not cause problems on deserialization

    if typ == typExtraction:
        extractionMeta = ExtractionMeta(
            name=data["name"], description=data["description"],
            domain=data["domain"], url=data["url"],
            keyCount=data["keyCount"], keyCoverage=data["keyCoverage"], coverageScore=data["coverageScore"]
        )
        extractionData = json.dumps(data["extraction"], indent=4, ensure_ascii=False)
        addExtraction(extractionMeta, filename="xpathschema.json", fileData=extractionData, overwrite=overwrite)
    elif typ == typRoutine:
        routine = deserialize(Routine, data)
        addRoutine(routine, overwrite=overwrite)
    else:
        raise HTTPException(status_code=400, detail=f"Cannot import invalid type {data['type']}")

@app.get("/get", response_class=HTMLResponse)
async def get(request: Request, req: GetRequestModel) -> Response:
    if req.sessionID:
        request.state.sessionID = req.sessionID 
        useStorage = True
    else:
        request.state.sessionID = uuid.uuid4().hex
        useStorage = False
    request.state.userDebug = req.debug

    actions = parseActions(req.actions)
    pagination = parsePagination(req.pagination)
    
    maxCacheAge, err = durationToSeconds(req.cache)
    if err: raise HTTPException(status_code=400, detail=f"Invalid cache duration '{req.cache}', valid examples '30s', '10m', '1h', '7d', '10y'")

    routine = Routine(
        name="", description="", params={}, 
        url=req.url, render=req.render, actions=actions, pagination=pagination
    )
    browserInfo = None
    if req.render:
        browserInfo = getBrowser()
        if browserInfo == None: 
            raise APIException("All browsers busy")
    try:
        data, contentType, finalUrl, isMultiPage, sessionID = await routine.do(
            fmt=req.format, 
            extraction=req.extraction, 
            maxCacheAge=maxCacheAge, 
            debug=req.debug, 
            proxy=req.proxy,
            browser=browserInfo,
            sessionID=request.state.sessionID,
            useStorage=useStorage
        )
    except:
        raise 
    finally:
        if browserInfo:
            returnBrowser(browserInfo.id)

    headers = {}
    if req.debug: 
        headers["X-Debug-URL"] = serverName + f"/debug/{sha1(sessionID)}"
    if req.includeMeta:
        return Response(
            json.dumps({
                "contentType": contentType, 
                "finalUrl": finalUrl, 
                "isMultiPage": isMultiPage, 
                "data": data}), 
            media_type="application/json; charset=utf-8",
            headers=headers
        )
    else:
        return Response(data, media_type=contentType, headers=headers)
