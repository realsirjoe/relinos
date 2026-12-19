from __future__ import annotations
from typing import Any, Callable, Optional, cast
import base64
import asyncio
import os
from pathlib import Path
import hashlib
import uuid
import subprocess
import shutil
import json
import urllib
import threading
import time
import re
import sqlite3
from datetime import datetime
from functools import partial
import platform
from contextlib import closing

from pydoll.utils import validate_browser_paths
from pydoll.constants import PageLoadState
from pydoll.browser import Chrome
from pydoll.browser.tab import Tab
from pydoll.browser.options import ChromiumOptions
from pydoll.commands import InputCommands
from pydoll.protocol.fetch.events import FetchEvent
from pydoll.protocol.network.types import ResourceType
from pydoll.protocol.base import Command
from pydoll.protocol.input.types import KeyEventType
from pydoll.elements.web_element import WebElement
from pydoll.connection.connection_handler import ConnectionHandler
from pydoll.protocol.page.events import PageEvent

from cryptography.fernet import Fernet
from curl_cffi import requests
from curl_cffi.requests import AsyncSession
import requests as requestsStd
from lxml import html
from fastapi import HTTPException

from relinos.config import dbPath, storageDirPath, cacheDirPath, cacheDBPath, debugDirPath, dumpDirPath, browserWorkerPort
from relinos.tools import createPdfFromFolder, addCaption, addRedBorder, createHtmlPagesViewer, generateSignature, serialize, deserialize, int_number_re, float_number_re, writeFileAtomic, getEmails, findEmailServer, totp
from relinos.parse import generateUrlName, parseHtml, JsonType
from relinos.normalize import removeEmptyFields, fuseData, urlToDomain
from relinos.markdown import htmlToMarkdown

import logging

logging.basicConfig(level=logging.DEBUG)
logger = logging.getLogger(__name__)
logger.setLevel(logging.DEBUG)

logging.getLogger("asyncio").setLevel(logging.WARNING)
logging.getLogger("pydoll").setLevel(logging.WARNING)
logging.getLogger("websockets").setLevel(logging.WARNING)
logging.getLogger("PIL").setLevel(logging.WARNING)
logging.getLogger("urllib3").setLevel(logging.WARNING)

Path(storageDirPath).mkdir(exist_ok=True)
Path(cacheDirPath).mkdir(exist_ok=True)
Path(debugDirPath).mkdir(exist_ok=True)
Path(dumpDirPath).mkdir(exist_ok=True)

def sha1(text: str) -> str:
    return hashlib.sha1(text.encode()).hexdigest()

def getDefaultBinaryLocation() -> str:
    """
    Overwrites binary_location instead of using pydolls getDefaultBinaryLocation 
    to include installed chrome binaries inside ~/.relinos
    """
    osName = platform.system()

    browserPaths = {
        'Windows': [
            os.environ["HOME"] + '/.relinos/chrome/chrome.exe',
            r'C:\Program Files\Google\Chrome\Application\chrome.exe',
            r'C:\Program Files (x86)\Google\Chrome\Application\chrome.exe',
        ],
        'Linux': [
            os.environ["HOME"] + '/.relinos/chrome/chrome',
            '/usr/bin/google-chrome',
            '/usr/bin/google-chrome-stable',
        ],
        'Darwin': [
            os.environ["HOME"] + '/.relinos/chrome/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing',
            '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
        ],
    }

    browserPath = browserPaths.get(osName)

    if not browserPath: raise APIException(f'Unsupported OS: {osName}')

    path = validate_browser_paths(browserPath)
    logger.debug(f'Using Chrome binary: {path}')
    return path

def getChrome(displayNumber: str, userDataDir: str) -> Chrome:
    options = ChromiumOptions()

    options.binary_location = getDefaultBinaryLocation()
    # likely loads faster
    options.page_load_state = PageLoadState.INTERACTIVE
    args = []
    args.append('--no-sandbox')
    args.append('--window-size=1920,1080') # matching XVFB screen size
    args.append('--disable-dev-shm-usage')
    args.append('--disable-gcm-registration')
    args.append(f'--user-data-dir={userDataDir}')
    args.append("--use-fake-device-for-media-stream")
    args.append("--use-mock-keychain") # avoids osx asking for keychain access on startup
    args.append('--disable-infobars') # hides infobars about other flags

    proxyExtension = Path(__file__).parent / "extensions" / "proxy_extension"
    args.append(f"--load-extension={proxyExtension}")

    if displayNumber: 
        # Flag is used on a linux gui to use X11 for xvfb instead of wayland
        args.append(f'--ozone-platform=x11') 
        args.append(f'--display={displayNumber}')

    for arg in args:
        options.add_argument(arg)

    return Chrome(options=options)

class APIException(Exception):
    def __init__(self, message: str, statusCode: int = 400):
        super().__init__(message)
        self.statusCode = statusCode

class ScrapingException(Exception):
    pass

def findOTPCandidates(messages: list[tuple[str, str]]) -> list[tuple[str, str|None, str|None]]:
    candidates = []
    for sender, message in messages:
        urlRe = r'https?://[^/]+\.[^/]+/[^\s)\]]+'

        urls = re.findall(urlRe, message)
        otpUrl = None
        tokenUrlRegexes = [
            r"(?i)[?&](?:activation|verify|verification|confirmation)(?:[-_]?(?:code|token))?=([^&#\s]+)",
            # Token-looking hexadecimal URL fragment
            r'[/=][A-Fa-f0-9]{14,}[/&]?',
            # Token-looking base64-ish URL fragment
            r'[/=][A-Za-z0-9+/_=]{30,}[/&]?',
        ]
        for tokenUrlRe in tokenUrlRegexes:
            matches = [url for url in urls if re.findall(tokenUrlRe, url)]
            if len(matches) == 1: otpUrl = matches[0]; break

        otpRegexes = [
            # Hyphenated OTP e.g. 1-2-3-4
            r'[\s*]((?:\d-){3,7}\d)[\s*]', 
            # Numeric OTP 4-8 digits on a seperate line
            r'(?m)^[ \t*]*(\d{4,8})[ \t*]*$',
            # Numeric OTP 4–8 digits surrounded by whitespace or *
            r'[\s*](\d{4,8})[\s*]', 
        ]
        code = None
        for otpRe in otpRegexes:
            matches = re.findall(otpRe, message)
            if len(matches) > 0: code = matches[0]; break

        if otpUrl or code: candidates.append((sender, code, otpUrl))

    return candidates

def findOTP(emailAddr: str, password: str, domain: str = "", afterTime: int = 0, maxDuration: int = 30, pollInterval: int = 2) -> tuple[str|None, str|None]:
    '''
    Finds the one time code sent to an email address
    can filter for domain and > afterTime
    '''
    deadline = time.monotonic() + maxDuration

    emailRe = r"[^@\s]+@[^@\s]+\.[^@\s]+"
    if not re.fullmatch(emailRe, emailAddr): raise APIException("Invalid OTP Email Address")
    if maxDuration <= 0 or pollInterval <= 0: raise APIException("Invalid maxDuration or pollInterval")

    emailDomain = emailAddr.split("@", 1)[1].lower()
    host = findEmailServer(emailDomain)
    if host == None: raise APIException(f"Could not find working email server for domain {emailDomain}")

    while time.monotonic() < deadline:
        messages = getEmails(host, emailAddr, password, afterTime=afterTime)
        parsedMessages = [
            (
                message["fromDomain"],
                message["subject"] + "\n" + htmlToMarkdown(message["body"])
            ) for message in messages
        ]
        candidates = findOTPCandidates(parsedMessages)
        candidates = [c for c in candidates if (c[0].endswith("@" + domain) or c[0].endswith("." + domain))]
        if len(candidates) != 0: return candidates[0][1], candidates[0][2]

        time.sleep(pollInterval)

    raise APIException("OTP not received in time")

actionSleep =            "actionSleep"
actionClick =            "actionClick"
actionType =             "actionType"
actionKeyboardEnter =    "actionKeyboardEnter"
actionScroll =           "actionScroll"
actionSelect =           "actionSelect"
actionWaitForAndSelect = "actionWaitForAndSelect"
actionFilterText =       "actionFilterText"
actionFilterAttribute =  "actionFilterAttribute"
actionFilterIndex =      "actionFilterIndex"
actionExecuteScript =    "actionExecuteScript"
actionGoTo =             "actionGoTo"
actionFillOTP =          "actionFillOTP"
actionFillTOTP =         "actionFillTOTP"

class Action:
    typ: str
    v0: str
    v1: str
    def __init__(self, typ: str, v0: str="", v1: str=""):
        self.typ = typ
        self.v0 = v0
        self.v1 = v1

class Pagination:
    nextPageXPath: str
    maxPages: str # actually an int but needed for params to work #TODO
    clickDelaySeconds: str # actually an int but needed for params to work

    def __init__(self, nextPageXPath: str, maxPages: str, clickDelaySeconds: str = "3"):
        self.nextPageXPath = nextPageXPath
        self.maxPages = maxPages
        self.clickDelaySeconds = clickDelaySeconds

class ExtractionMeta:
    """ Metadata on the extraction """
    name: str
    description: str
    domain: str
    url: str 
    keyCount: int
    keyCoverage: float
    coverageScore: float

    def __init__(self, name: str, description: str, domain: str, url: str, keyCount: int, keyCoverage: float, coverageScore: float):
        self.name = name.lower().strip()
        self.description = description
        self.domain = domain
        self.url = url
        self.keyCount = keyCount
        self.keyCoverage = keyCoverage
        self.coverageScore = coverageScore
        # prefixed to avoid hash collisions with routine names
        self.id = ExtractionMeta.id(self.name)

        # simplified url that can possibly match request to correct extraction
        self.urlName = generateUrlName(self.url)

    @staticmethod
    #TODO possibly no need for e_ prefix anymore
    def id(name: str) -> str:
        return sha1("e_" + name)

transformMap = {
    "url_quote": urllib.parse.quote,
    "url_query_quote": urllib.parse.quote_plus
}

kindInt = "int"
kindFloat = "float"
kindDate = "date"
kindStr = "str"

def isValidDate(v: str) -> bool:
    if len(v) != 10: return False
    try: datetime.strptime(v, "%Y-%m-%d"); return True
    except ValueError: return False

kindMap: dict[str, Callable[[Any], bool]]  = {
    kindInt: lambda v: isinstance(v, int) or int_number_re.fullmatch(v) != None,
    kindFloat: lambda v: isinstance(v, float) or float_number_re.fullmatch(v) != None,
    kindDate: lambda v: isValidDate(v),
    kindStr: lambda v: isinstance(v, str)
}

validRoutineParamName = r"[a-zA-Z_][a-zA-Z_0-9]*"
reRoutineParamRef = r"\|\|" + validRoutineParamName + "(:" + validRoutineParamName + r")?\|\|"

class RoutineParam:
    description: str
    default: str
    kind: str

    def __init__(self, description: str = "", default: str = "", kind: str = kindStr):
        '''
        RoutineParam's give extra info to parameters like description, default or kind. 
        Look at .patch() for more details 

        kind checks if the actual param is int like, float like, ...
        '''

        self.description = description
        self.default = default
        self.kind = kind

formatHTML = "html"
formatMD = "md"
formatJSON = "json"
supportedFormats = {formatHTML, formatMD, formatJSON}

class Routine:
    name: str
    description: str
    params: dict[str, RoutineParam]
    url: str
    render: bool
    actions: list[Action]
    pagination: Pagination | None
    extraction: str|dict[str, JsonType]
    version: str

    def __init__(
            self, name: str, description: str, params: dict[str, RoutineParam], 
            url: str, render: bool, actions: list[Action], pagination: Pagination | None, 
            extraction: str|dict[str, JsonType] = "", version: str = "0.8"
        ):
        """
        Routines are reusable functions that interact with the web
          can take input
          can return data in various formats like html, md and json
        """
        # names are case insensitive
        self.name = name.lower().strip()
        self.version = version
        self.description = description

        # prefix to avoid collisions with extractions or other possible future types in object directory
        self.id = Routine.id(self.name)

        # checks for duplicate params
        if len(params.keys()) != len(set(params.keys())):
            raise ValueError("Duplicate names in param names")

        for paramName in params.keys():
            if not re.fullmatch(validRoutineParamName, paramName):
                raise APIException(f"Invalid RoutineParam name {paramName}")

        self.params = params

        self.url = url
        self.actions = actions
        self.pagination = pagination
        self.render = render

        self.extraction = extraction

    @staticmethod
    #TODO possibly no need for r_ prefix anymore
    def id(name: str) -> str:
        return sha1("r_" + name)

    def helpMessage(self) -> str:
        s = f"{self.name}\n"
        for pname, p in self.params.items():
            s += f"    {pname}"
            if p.description: s += f": {p.description}"
            s += "\n"
        return s

    def shortHelpMessage(self) -> str:
        return f'{self.name}({",".join([k + ("?" if p.default else "") for k, p in self.params.items()])})'

    @staticmethod
    def getParamRefs(value: Any) -> list[str]:
        ''' searches any object recursively for param references e.g. ||paramA:transformX|| '''
        global reRoutineParamRef
        try:
            serializedValue = serialize(value)
        except:
            raise APIException(f"Internal Error, could not get param refs for value of type {type(value)}")

        params = set()
        def walk(value: Any):
            if isinstance(value, dict):
                for key, val in value.items(): walk(val)
            elif isinstance(value, list):
                for item in value: walk(item)
            elif isinstance(value, str):
                for match in list(re.finditer(reRoutineParamRef, value)):
                    expression = match.group()
                    paramName = expression.strip("|").split(":")[0]
                    params.add(paramName)
        walk(serializedValue)
        return list(params)

    def patch(self, params: dict[str, str]) -> Routine:
        global reRoutineParamRef
        try:
            serializedRoutine = serialize(self)
        except:
            raise APIException("Internal Error, Malformed routine")

        unusedParams = set(params.keys())
        def walk(value: Any, isRoot: bool = True, keypath: str = "") -> Any:
            """ walks routine and looks for possible patches/replacements """
            if isinstance(value, dict):
                for key, val in value.items():
                    if isRoot and key not in ["url", "actions", "pagination"]: continue
                    value[key] = walk(val, isRoot=False, keypath=keypath + "." + key)
            elif isinstance(value, list):
                for i, item in enumerate(value):
                    value[i] = walk(item, isRoot=False, keypath=keypath + f".[{i}]")
            elif isinstance(value, str):
                # this loops twice if same param appears in str twice, though it has already been
                # replaced so the second time it wont have anything to replace
                matches = list(re.finditer(reRoutineParamRef, value))
                for match in matches:
                    expression = match.group()
                    v = expression.strip("|")
                    arr = v.split(":")
                    paramName = arr[0]
                    transforms = arr[1:]

                    if paramName not in params:
                        raise APIException(f"Unknown parameter '{paramName}' at '{keypath}'")

                    v = params[paramName]
                    if paramName in unusedParams: unusedParams.remove(paramName)

                    for transform in transforms:
                        if transform not in transformMap:
                            raise APIException(f"Unknown transform '{transform}' for param '{paramName}' at '{keypath}'")
                        v = transformMap[transform](v)

                    # avoids recursive replacement edgecase
                    if re.search(reRoutineParamRef, v):
                        raise APIException(f"param {paramName} has unsupported value '{v}', ||someName|| is unsupported inside values")
                    value = value.replace(expression, v)
            elif value == None:
                return value
            else:
                raise ValueError(f"Cannot walk routine further, invalid type {type(value)}")

            return value

        walk(serializedRoutine)
        if unusedParams:
            raise APIException(f"Unsued params: {','.join(unusedParams)}")

        try:
            routineCopy: Routine = deserialize(Routine, serializedRoutine)
        except:
            raise APIException("Internal Error, Malformed routine")

        return routineCopy

    async def do(
            self, 
            params: dict[str, str]|None = None, fmt: str = formatHTML, 
            extraction: str|dict[str, JsonType] = "", 
            maxCacheAge: int = 0, debug: bool = False, proxy: str = "", browser: Optional["BrowserInfo"] = None, sessionID: str|None = None, useStorage: bool = False
        ) -> tuple[str, str, str, bool, str]:

        """
        Returns a single page or multiple pages ( via pagination )
        If pagination != None and pagination.maxPages > 1 returns multiple pages 
        isMultiPage informs if result is a single page or multiple pages

        extraction overwrites routine extraction

        When requesting data of multiple pages in
            - html format: all pages will be represented in one big html document, see createHtmlPagesViewer
            - md format  : all pages will be joined with a long line of --------- in between
            - json format: it will be "fused", see fuseData
        """
        if self.version != "0.8":
            raise APIException(f"You are running the unsupported routine {self.name} with version ({self.version}, look at migrate in README.md")

        if params is None: params = {}
        else: params = params.copy()

        data: str = ""
        contentType: str = ""
        finalUrl: str = ""
        isMultiPage: bool = False
        if sessionID == None: sessionID = uuid.uuid4().hex

        if fmt not in supportedFormats: raise APIException(f"Invalid output format '{fmt}'")

        ###### PARAMETER PARSING #######

        for key in params.keys():
            if key not in self.params:
                raise APIException(f"Unknown parameter '{key}' for routine '{self.shortHelpMessage()}'")

        for k in self.params.keys():
            if k in params:
                kind = self.params[k].kind
                if not kindMap[kind](params[k]):
                    raise APIException(f"Invalid parameter '{k}' must be of kind '{kind}'")
            else:
                if self.params[k].default == "":
                    raise APIException(f"Missing parameter '{k}' for routine '{self.shortHelpMessage()}'")
                else:
                    params[k] = self.params[k].default

        # forking and monkey patching routine
        routineCopy = self.patch(params) 

        ######### CRAWLING #############

        htmlStrs, finalUrls, _ = await getMulti(
            url=routineCopy.url, render=routineCopy.render, 
            actions=routineCopy.actions, debug=debug, maxCacheAge=maxCacheAge, 
            pagination=routineCopy.pagination, proxy=proxy, browser=browser, sessionID=sessionID, useStorage=useStorage
        )
        if len(htmlStrs) == 0:
            raise APIException("No pages returned")

        isMultiPage = routineCopy.pagination is not None and int(routineCopy.pagination.maxPages) > 1

        htmlStr = htmlStrs[-1]
        finalUrl = finalUrls[-1]

        if fmt == formatHTML:
            contentType = "text/html; charset=utf-8"

            if not isMultiPage:
                data = htmlStr
            else:
                data = createHtmlPagesViewer(htmlStrs)
        elif fmt == formatMD:
            contentType = "text/markdown; charset=utf-8"

            if not isMultiPage:
                data = htmlToMarkdown(htmlStr)
            else:
                data = ""
                for s in htmlStrs:
                    data += htmlToMarkdown(s) + "\n------------------------------------------------------------\n"
        elif fmt == formatJSON:
            contentType = "application/json; charset=utf-8"

            if not finalUrl: raise ValueError(f"Internal error, finalUrl is missing for url '{self.url}'")

            # if extraction is specified routine extraction gets overwritten
            if extraction == "": extraction = self.extraction

            if extraction:
                if isinstance(extraction, dict):
                    extractionData = json.dumps(extraction)
                else:
                    _, extractionData, exists = getExtraction(name=extraction, filename="xpathschema.json")
                    if not exists:
                        raise APIException(f"Unknown extraction '{extraction}'")
            else:
                extractionName = generateUrlName(finalUrl)
                _, extractionData, exists = getExtraction(name="", filename="xpathschema.json", urlName=extractionName)
                if not exists:
                    raise APIException(f"page '{finalUrl}' currently does not have an extraction to support JSON, add new page category")

            if not isMultiPage:
                structuredData, err = parseHtml(htmlStr, extractionData)
                if err: raise err
                structuredData = removeEmptyFields(structuredData)
                data = json.dumps(structuredData, ensure_ascii=False)
            else:
                dataArr = []
                for s in htmlStrs:
                    structuredData, err = parseHtml(s, extractionData)
                    if err: raise err
                    structuredData = removeEmptyFields(structuredData)
                    dataArr.append(structuredData)
                fusedData, _ = fuseData(dataArr)
                data = json.dumps(fusedData, ensure_ascii=False)
        else:
            raise APIException(f"Unsupported format '{fmt}'")

        return data, contentType, finalUrl, isMultiPage, sessionID

def createExtractionTable() -> None:
    ''' is idempotent '''
    with closing(sqlite3.connect(dbPath)) as conn, conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS extractions (
                id TEXT NOT NULL PRIMARY KEY,
                name TEXT NOT NULL UNIQUE,
                description TEXT NOT NULL,
                domain TEXT NOT NULL,
                url TEXT NOT NULL,
                keyCount INTEGER NOT NULL,
                keyCoverage REAL NOT NULL,
                coverageScore REAL NOT NULL,
                urlName TEXT NOT NULL,
                createdAt INTEGER NOT NULL DEFAULT (strftime('%s', 'now'))
            )
        """);
        conn.execute("""
        CREATE INDEX IF NOT EXISTS idxExtractionDomain
        ON extractions(domain);
        """)
        conn.execute("""
        CREATE INDEX IF NOT EXISTS idxExtractionUrlName
        ON extractions(urlName);
        """)
createExtractionTable()

extractionWriteLock = threading.Lock()

def getStoragePath(id: str) -> str:
    idStart = id[:2]
    idTail = id[2:]
    return os.path.join(storageDirPath, idStart, idTail)

def addExtraction(extractionMeta: ExtractionMeta, filename: str, fileData: str = "", overwrite: bool = False) -> None:
    """#NOTE not fully atomic leaves orphans """
    with extractionWriteLock:
        if not overwrite:
            _, _, success = getExtraction(extractionMeta.name)
            if success: 
                raise HTTPException(status_code=400, detail=f"Extraction '{extractionMeta.name}' already exists, add 'overwrite=true' as query param")

        idStart = extractionMeta.id[:2]
        idTail = extractionMeta.id[2:]

        # creating fan-out directory
        # no need for fan-out be part of atomic behaviour
        folderPath = Path(os.path.join(storageDirPath, idStart))
        folderPath.mkdir(parents=False, exist_ok=True)

        folder2Path = folderPath.joinpath(idTail)
        if folder2Path.exists():
            tmpFilepath = os.path.join(storageDirPath, f"{extractionMeta.id}_{uuid.uuid4().hex}.tmp")
            filepath = folder2Path.joinpath(filename)

            with open(tmpFilepath, "w") as f:
                f.write(fileData)
                f.flush()
                os.fsync(f.fileno())

            os.replace(tmpFilepath, filepath)
        else:
            tmpFolderPath = Path(os.path.join(storageDirPath, f"{extractionMeta.id}_{uuid.uuid4().hex}.tmp"))
            tmpFolderPath.mkdir(parents=False, exist_ok=True)

            with open(tmpFolderPath.joinpath(filename), "w") as f:
                f.write(fileData)
                f.flush()
                os.fsync(f.fileno())

            os.replace(str(tmpFolderPath), str(folder2Path))

        with closing(sqlite3.connect(dbPath)) as conn, conn:
            conn.execute(
            """
            INSERT INTO extractions
                (id, name, description, domain, url, keyCount, keyCoverage, coverageScore, urlName)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                name = excluded.name,
                description = excluded.description,
                domain = excluded.domain,
                url = excluded.url,
                keyCount = excluded.keyCount,
                keyCoverage = excluded.keyCoverage,
                coverageScore = excluded.coverageScore,
                urlName = excluded.urlName
            """,
                (extractionMeta.id, extractionMeta.name, extractionMeta.description,
                 extractionMeta.domain, extractionMeta.url, 
                 extractionMeta.keyCount, extractionMeta.keyCoverage, extractionMeta.coverageScore, extractionMeta.urlName)
            )
            conn.commit()

def deleteExtraction(name: str) -> None:
    extractionMeta, _, success = getExtraction(name)
    if not success: 
        raise APIException(f"Extraction '{name}' does not exist or could not be fetched", statusCode=404)

    assert isinstance(extractionMeta, ExtractionMeta)

    with extractionWriteLock:
        idStart = extractionMeta.id[:2]
        idTail = extractionMeta.id[2:]
        folderPath = Path(os.path.join(storageDirPath, idStart, idTail))

        # delete extraction folder
        if folderPath.exists(): shutil.rmtree(str(folderPath))

        # delete extraction db entry
        with closing(sqlite3.connect(dbPath)) as conn, conn:
            conn.execute("DELETE FROM extractions WHERE id = ?", (extractionMeta.id,))

def addExtractionFile(extractionID: str, filename: str, data: str) -> bool:
    """ adds a file atomicly to an existing extraction """
    with extractionWriteLock:
        idStart = extractionID[:2]
        idTail = extractionID[2:]

        folderPath = Path(os.path.join(storageDirPath, idStart, idTail))
        if not folderPath.exists(): return False

        filepath = str(folderPath.joinpath(filename))
        if Path(filepath).exists(): return False

        writeFileAtomic(filepath, data)
    return True

def editExtractionStats(extractionID: str, keyCount: int, keyCoverage: float, coverageScore: float) -> None:
    with closing(sqlite3.connect(dbPath)) as conn, conn:
        conn.execute(
            """
            UPDATE extractions
            SET keyCount = ?, keyCoverage = ?, coverageScore = ?
            WHERE id = ?
            """,
            (keyCount, keyCoverage, coverageScore, extractionID),
        )

def moveExtractionFile(extractionID: str, oldName: str, newName: str) -> bool:
    with extractionWriteLock:
        idStart = extractionID[:2]
        idTail = extractionID[2:]

        folderPath = Path(os.path.join(storageDirPath, idStart, idTail))
        if not folderPath.exists(): return False

        oldPath = folderPath.joinpath(oldName)
        if not oldPath.exists(): return False

        newPath = folderPath.joinpath(newName)

        os.replace(oldPath, newPath)
        return True

def moveExtraction(oldName: str, newName: str) -> None:
    oldName = oldName.lower().strip()
    newName = newName.lower().strip()
    if oldName == newName: return

    oldID = ExtractionMeta.id(oldName)
    newID = ExtractionMeta.id(newName)

    oldPath = getStoragePath(oldID)
    newPath = getStoragePath(newID)

    os.makedirs(os.path.dirname(newPath), exist_ok=True)

    with extractionWriteLock, closing(sqlite3.connect(dbPath)) as conn, conn:
        row = conn.execute("SELECT id FROM extractions WHERE id = ?", (newID,)).fetchone()
        if row is not None: raise APIException(f"Extraction '{newName}' already exists")

        cursor = conn.execute("UPDATE extractions SET id = ?, name = ? WHERE id = ?",(newID, newName, oldID,))
        if cursor.rowcount == 0:
            raise APIException(f"Extraction '{oldName}' does not exist")

        try:
            os.rename(oldPath, newPath)
            conn.commit()
        except Exception:
            conn.rollback()
            raise

def searchExtractions(term: str = "", domain: str = "") -> list[ExtractionMeta]:
    with closing(sqlite3.connect(dbPath)) as conn, conn:
        conn.row_factory = sqlite3.Row
        if domain:
            rows = conn.execute("SELECT * FROM extractions WHERE domain=? AND name LIKE ?", (domain,"%"+term+"%")).fetchall()
        else:
            rows = conn.execute("SELECT * FROM extractions WHERE name LIKE ?", ("%"+term+"%",)).fetchall()
        rawResults = [dict(r) for r in rows]
        results = [
            ExtractionMeta(
                name=r["name"], 
                description=r["description"], 
                domain=r["domain"], 
                url=r["url"],
                keyCount=r["keyCount"],
                keyCoverage=r["keyCoverage"],
                coverageScore=r["coverageScore"],
            )
            for r in rawResults
        ]

    return results

def getExtraction(name: str, filename: str="", urlName: str="") -> tuple[ExtractionMeta | None, str, bool]:
    with closing(sqlite3.connect(dbPath)) as conn, conn:
        conn.row_factory = sqlite3.Row
        if urlName:
            row = conn.execute("SELECT * from extractions where urlName=?", (urlName,)).fetchone()
        else:
            row = conn.execute("SELECT * from extractions where name=?", (name,)).fetchone()
        result = dict(row) if row else None

    if result is None: return None, "", False 

    extractionMeta = ExtractionMeta(
        name=result["name"], 
        description=result["description"], 
        domain=result["domain"], 
        url=result["url"],
        keyCount=result["keyCount"],
        keyCoverage=result["keyCoverage"],
        coverageScore=result["coverageScore"],
    )
    if filename == "": 
        # return meta only
        return extractionMeta, "", True

    idStart = result["id"][:2]
    idTail = result["id"][2:]

    extractionPath = Path(os.path.join(storageDirPath, idStart, idTail, filename))
    if not extractionPath.exists(): return None, "", False

    try:
        with open(extractionPath) as f:
            fileData = f.read()
    except FileNotFoundError:
        return None, "", False

    return extractionMeta, fileData, True

def createRoutineTable() -> None:
    ''' is idempotent '''
    with closing(sqlite3.connect(dbPath)) as conn, conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS routines (
                id TEXT NOT NULL PRIMARY KEY,
                name TEXT NOT NULL UNIQUE,
                description TEXT NOT NULL,
                createdAt INTEGER NOT NULL DEFAULT (strftime('%s', 'now'))
            )
        """);
createRoutineTable()

def createDBTriggers() -> None:
    with closing(sqlite3.connect(dbPath)) as conn, conn:
        conn.execute("""
            CREATE TRIGGER IF NOT EXISTS extraction_name_unique_insert
            BEFORE INSERT ON extractions
            WHEN EXISTS (SELECT 1 FROM routines WHERE name = NEW.name)
            BEGIN
                SELECT RAISE(ABORT, 'Name already exists in routines');
            END
        """)

        conn.execute("""
            CREATE TRIGGER IF NOT EXISTS extraction_name_unique_update
            BEFORE UPDATE OF name ON extractions
            WHEN EXISTS (SELECT 1 FROM routines WHERE name = NEW.name)
            BEGIN
                SELECT RAISE(ABORT, 'Name already exists in routines');
            END
        """)

        conn.execute("""
            CREATE TRIGGER IF NOT EXISTS routine_name_unique_insert
            BEFORE INSERT ON routines
            WHEN EXISTS (SELECT 1 FROM extractions WHERE name = NEW.name)
            BEGIN
                SELECT RAISE(ABORT, 'Name already exists in extractions');
            END
        """)

        conn.execute("""
            CREATE TRIGGER IF NOT EXISTS routine_name_unique_update
            BEFORE UPDATE OF name ON routines
            WHEN EXISTS (SELECT 1 FROM extractions WHERE name = NEW.name)
            BEGIN
                SELECT RAISE(ABORT, 'Name already exists in extractions');
            END
        """)

createDBTriggers()

#TODO remove migration notice eventually
def checkDuplicateNames():
    """ check for duplicate extraction and routine names """

    with closing(sqlite3.connect(dbPath)) as conn, conn:
        rows = conn.execute("SELECT 1 FROM extractions t1 INNER JOIN routines t2 ON LOWER(TRIM(t1.name)) = LOWER(TRIM(t2.name));").fetchall()

    if rows:
        raise Exception(
                "It looks like you are still on an older version ( < 0.8 ) of relinos, "
                "look into 'Migrate from Older Versions' on the README.md"
            )

routineWriteLock = threading.Lock()

def addRoutine(routine: Routine, overwrite: bool = False) -> None:
    """
    For atomic behaviour it creates file first then db entry,
    simple design but this could create orphan files, possibly implement cleanupRoutines()
    """
    with routineWriteLock:
        if not overwrite:
            _, success = getRoutine(routine.name)
            if success: 
                raise HTTPException(status_code=400, detail=f"Routine '{routine.name}' already exists, add 'overwrite=true' as query param")

        if not routine.name:
            raise APIException("Cannot add routine without a routine.name")
        serializedRoutine = serialize(routine)
        del serializedRoutine["name"]
        rawRoutine = json.dumps(serializedRoutine, indent=4, ensure_ascii=False)

        idStart = routine.id[:2]
        idTail = routine.id[2:]

        # creating fan-out directory
        # no need for fan-out be part of atomic behaviour
        folderPath = Path(os.path.join(storageDirPath, idStart))
        folderPath.mkdir(parents=False, exist_ok=True)

        folder2Path = folderPath.joinpath(idTail)
        if folder2Path.exists():
            tmpFilepath = os.path.join(storageDirPath, f"{routine.id}_{uuid.uuid4().hex}.tmp")
            filepath = folder2Path.joinpath(f"000.json")

            with open(tmpFilepath, "w") as f:
                f.write(rawRoutine)
                f.flush()
                os.fsync(f.fileno())

            os.replace(tmpFilepath, filepath)
        else:
            tmpFolderPath = Path(os.path.join(storageDirPath, f"{routine.id}_{uuid.uuid4().hex}.tmp"))
            tmpFolderPath.mkdir(parents=False, exist_ok=True)

            with open(tmpFolderPath.joinpath(f"000.json"), "w") as f:
                f.write(rawRoutine)
                f.flush()
                os.fsync(f.fileno())

            os.replace(str(tmpFolderPath), str(folder2Path))

        with closing(sqlite3.connect(dbPath)) as conn, conn:
            conn.execute(
                """
                INSERT INTO routines (id, name, description)
                VALUES (?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    name = excluded.name,
                    description = excluded.description
                """,
                (routine.id, routine.name, routine.description)
            )
            conn.commit()

def deleteRoutine(name: str) -> None:
    with routineWriteLock:
        routine, success = getRoutine(name)
        if not success: 
            raise APIException(f"Routine '{name}' does not exist or could not be fetched", statusCode=404)

        assert isinstance(routine, Routine)

        idStart = routine.id[:2]
        idTail = routine.id[2:]
        folderPath = Path(os.path.join(storageDirPath, idStart, idTail))

        # delete extraction folder
        if folderPath.exists(): shutil.rmtree(str(folderPath))

        # delete extraction db entry
        with closing(sqlite3.connect(dbPath)) as conn, conn:
            conn.execute("DELETE FROM routines WHERE id = ?", (routine.id,))

def getRoutine(name: str, version: int = -1) -> tuple[Routine | None, bool]:
    """
    if version == -1: get highest version nr
    """
    with closing(sqlite3.connect(dbPath)) as conn, conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT id from routines where name=?", (name,)).fetchone()
        result = dict(row) if row else None

    if result is None: return None, False 

    idStart = result["id"][:2]
    idTail = result["id"][2:]

    routinePath = Path(os.path.join(storageDirPath, idStart, idTail))
    if not routinePath.exists(): return None, False

    if version == -1:
        routineFilepath = max(routinePath.iterdir(), key=lambda p: p.name)
    else:
        routineFilepath = routinePath.joinpath(f"{str(version).zfill(3)}.json")

    try:
        with open(routineFilepath) as f:
            rawRoutine = f.read()
    except FileNotFoundError:
        return None, False

    serializedRoutine = json.loads(rawRoutine)
    serializedRoutine["name"] = name
    return deserialize(Routine, serializedRoutine), True

def moveRoutine(oldName: str, newName: str) -> None:
    oldName = oldName.lower().strip()
    newName = newName.lower().strip()
    if oldName == newName: return

    oldID = Routine.id(oldName)
    newID = Routine.id(newName)

    oldPath = getStoragePath(oldID)
    newPath = getStoragePath(newID)

    os.makedirs(os.path.dirname(newPath), exist_ok=True)

    with routineWriteLock, closing(sqlite3.connect(dbPath)) as conn, conn:
        row = conn.execute("SELECT id FROM routines WHERE id = ?", (newID,)).fetchone()
        if row is not None: raise APIException(f"Routine '{newName}' already exists")

        cursor = conn.execute("UPDATE routines SET id = ?, name = ? WHERE id = ?",(newID, newName, oldID,))
        if cursor.rowcount == 0:
            raise APIException(f"Routine '{oldName}' does not exist")

        try:
            os.rename(oldPath, newPath)
            conn.commit()
        except Exception:
            conn.rollback()
            raise

def searchRoutines(term: str, limit: int = 100) -> list[dict[str, Any]]:
    with closing(sqlite3.connect(dbPath)) as conn, conn:
        conn.row_factory = sqlite3.Row
        if term:
            rows = conn.execute(
                "SELECT name, description FROM routines WHERE name LIKE '%' || ? || '%' OR description LIKE '%' || ? || '%' LIMIT ?",
                (term,term,limit)
            ).fetchall()
        else:
            rows = conn.execute("SELECT name, description FROM routines LIMIT ?", (limit,)).fetchall()
        return [dict(row) for row in rows]

reXPathAxis = r"\.?\/?\/"

reXPathTagName = r"[A-Za-z_][A-Za-z0-9_.:-]*"
reXPathTag = rf"(?:\*|{reXPathTagName})"

reXPathPredicateLHS = r"(?:normalize-space\(\)|@[a-zA-Z]+)"

reXPathLiteral = r"""(?:'[^']*'|"[^"]*")"""
reXPathConcatLiteral = r"concat\(\s*" + reXPathLiteral + r"(?:\s*,\s*" + reXPathLiteral + r")+\s*\)"
reXPathFlexibleLiteral = r"(?:" + reXPathLiteral + r"|" + reXPathConcatLiteral + r")"

reXPathSinglePath = r"(?:" + reXPathAxis + reXPathTag + r"(?:\[" + reXPathPredicateLHS + r"\s*=\s*" + reXPathFlexibleLiteral + r"\])?)"
reXPath = reXPathSinglePath + r"+"

reXPathAllowedForConversion = r"(?:" + reXPathAxis + reXPathTag + r"(?:\[" + reXPathPredicateLHS + r"\s*=\s*" + reXPathLiteral + r"\])?)"

def dirtyXPathToCSS(xpath: str) -> str:
    """
    Converts easy xpath expressions to css
    Very incomplete and buggy
    """
    css = xpath.strip()

    # Remove leading //
    css = re.sub(r"^//", "", css)

    # Remove leading /
    css = re.sub(r"^/", "", css)

    # Convert / to >
    css = css.replace("/", " > ")

    # [@id='main'] or [@id="main"] -> #main
    css = re.sub(r"\[@id=['\"]([^'\"]+)['\"]\]", r"#\1", css)

    # [@class='btn'] or [@class="btn"] -> .btn
    css = re.sub(r"\[@class=['\"]([^'\"]+)['\"]\]", r".\1", css)

    # [@attr='value'] -> [attr="value"]
    css = re.sub(
        r"\[@([^=\]]+)=['\"]([^'\"]+)['\"]\]",
        r'[\1="\2"]',
        css
    )

    # [2] -> :nth-of-type(2)
    css = re.sub(r"\[(\d+)\]", r":nth-of-type(\1)", css)

    return css

def dirtyXPathTextTarget(xpath: str) -> tuple[str|None,str|None]:
    m = re.fullmatch(r"//([a-zA-Z][\w-]*)\[normalize-space\(\)=(['\"])(.*?)\2\]", xpath)
    if not m: return None, None
    else: return m.group(1), m.group(3)

def normalizeSpace(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()

async def deepFindElements(tab: Tab, xpath: str) -> list[WebElement]:
    """
    Lazy searches shadow roots if no results match

    If matches found in a shadow root it stops searching other shadow roots
    This may be unexpected behaviour but may improve performance
    Performance may be fast and not an issue though, we should test
    
    #TODO shadow root search is very brittle ( dirty functions ) possible implement full xpath parser 
    """
    res = await tab.find(xpath=xpath, find_all=True)
    if res: return res

    logging.debug(f"Searching for elements with selector '{xpath}' in shadow roots")
    if not re.fullmatch(reXPath, xpath):
        logging.warning(f"Unsupported xpath for shadow root search '{xpath}'")
        return []

    # this only searches same-origin iframes specify deep=True for all iframes
    shadowRoots = await tab.find_shadow_roots() 

    if "normalize-space()" not in xpath:
        cssSelector = dirtyXPathToCSS(xpath)

        for shadowRoot in shadowRoots:
            res = await shadowRoot.query(cssSelector, find_all=True)
            if res: return res
    else:
        tag, text = dirtyXPathTextTarget(xpath)
        if not re.fullmatch(reXPathAllowedForConversion, xpath) or not tag or not text:
            logging.warning(f"Unsupported xpath for shadow root search '{xpath}', try an easier one")
            return []

        for root in shadowRoots:
            candidates = await root.query(tag, find_all=True)
            matches = []

            for el in candidates:
                if normalizeSpace(await el.text) == text:
                    matches.append(el)
            if matches:
                return matches
    return []

def getKey(sessionID: str) -> bytes:
    key = hashlib.sha256(bytes.fromhex(sessionID)).digest()
    return base64.urlsafe_b64encode(key)

def encrypt(sessionID: str, value: str) -> str:
    return Fernet(getKey(sessionID)).encrypt(value.encode()).decode()

def decrypt(sessionID: str, value: str) -> str:
    return Fernet(getKey(sessionID)).decrypt(value.encode()).decode()

async def loadStorage(sessionID: str, maxAgeSeconds: int = 86400, browser: "BrowserManager"|None = None, reqSession: AsyncSession|None = None) -> dict[str, str]:
    success, rawStorage, _, _ = getCache(sessionID, maxAgeSeconds)
    if not success:
        raise APIException("Invalid or expired sessionID. Use POST /sessions to create a sessionID.")

    rawStorage = decrypt(sessionID, rawStorage)
    storage = json.loads(rawStorage)

    if "config" not in storage:
        raise APIException("Invalid sessionID. Use POST /sessions to create a sessionID.")

    if browser != None:
        await browser.loadStorage(storage)
    # unrendered
    elif reqSession != None:
        for c in storage.get("cookies", []):
            reqSession.cookies.set(
                name=c["name"], value=c["value"], domain=c["domain"],
                path=c["path"], secure=c["secure"],
            )
    return storage["config"]

def requestsGetStorage(session: AsyncSession) -> JsonType:
    storage = {"cookies": []}
    for c in session.cookies.jar:
        data = {
            "name": c.name, "value": c.value, "domain": c.domain.strip("."),
            "path": c.path, 
            "expires": int(c.expires if c.expires is not None else -1),
            "size": len(c.name) + len(c.value),
            "httpOnly": c._rest.get("http_only") == "True",
            "secure": c.secure, "session": c.discard,
            "sameSite": c.get_nonstandard_attr("SameSite") or "Lax", "priority": "Medium",
            "sourceScheme": "Secure" if c.secure else "NonSecure",
            "sourcePort": -1,
        }
        storage["cookies"].append(data)
    return storage

#NOTE on concurrent requests with the same sessionID last writer wins ( but atomic )
async def saveStorage(sessionID: str, browser: "BrowserManager"|None = None, reqSession: AsyncSession|None = None, config: dict[str, str]|None = None, updateOnly: bool = True) -> None:
    if browser != None:
        storage = await browser.getStorage()
    # unrendered
    elif reqSession != None:
        storage = requestsGetStorage(reqSession)
    else:
        storage = {}

    if config != None:
        storage["config"] = config

    # copy old storage values if top level keys not present in new storage
    success, oldRawStorage, _, _ = getCache(sessionID, maxAgeSeconds=99999999)
    if success:
        oldStorage = json.loads(decrypt(sessionID, oldRawStorage))
        for key in oldStorage.keys():
            if key not in storage:
                storage[key] = oldStorage[key]

    if storage:
        setCache(sessionID, encrypt(sessionID, json.dumps(storage)), "", ".session", sessionID=sessionID, updateOnly=updateOnly)

def deleteStorage(sessionID: str):
    clearCache(maxAgeSeconds=0, sessionID=sessionID)

async def ActionLoop(browser: "BrowserManager", actions: list[Action], startTime: int, tempDir: str, debugDir: str, debug: bool = True, sessionConfig: dict[str, str]|None = None) -> None:
    tmp = None
    debugMsg = ""
    if not sessionConfig: sessionConfig = {}

    try:
        if debug: await browser.takeScreenshot(tempDir, "Page before actions", startTime)

        for i, action in enumerate(actions):
            iS = str(i+1).zfill(3)

            if action.typ == actionGoTo:
                debugMsg = f"{iS} Visit {action.v0}"
                logger.debug(debugMsg)
                await botPass(browser, action.v0, startTime=startTime, tempDir=tempDir, debugDir=debugDir, debug=debug)
            elif action.typ == actionSelect:
                debugMsg = f"{iS} Select {action.v0}"
                logger.debug(debugMsg)
                tmp = await deepFindElements(browser.page, xpath=action.v0)
                if not tmp:
                    raise ScrapingException(f"No elements found with selector '{action.v0}'")
            elif action.typ == actionWaitForAndSelect:
                debugMsg = f"{iS} Wait for '{action.v0}' for {action.v1}s"
                logger.debug(debugMsg)
                maxSeconds = int(action.v1)
                checkInterval=0.1

                waitStartTime = time.monotonic()
                while int(time.monotonic() - waitStartTime) <= maxSeconds:
                    tmp = await deepFindElements(browser.page, xpath=action.v0)
                    if tmp: break
                    await asyncio.sleep(checkInterval)

                if not tmp:
                    raise ScrapingException(f"No elements found with selector '{action.v0}' in {maxSeconds} seconds")

            elif action.typ == actionClick: 
                debugMsg = f"{iS} Click element"
                logger.debug(debugMsg)
                if not tmp:
                    raise ScrapingException("No elements selected")
                if len(tmp) > 1:
                    raise ScrapingException(f"Selection ambigous, {len(tmp)} elements selected")
                else:
                    await tmp[0].click(humanize=browser.humanize)
            elif action.typ == actionType:
                debugMsg = f"{iS} Type into element"
                logger.debug(debugMsg)
                if not tmp:
                    raise ScrapingException("No elements selected")
                if len(tmp) > 1:
                    raise ScrapingException(f"Selection ambigous, {len(tmp)} elements selected")
                else:
                    await tmp[0].type_text(action.v0, humanize=browser.humanize)
            elif action.typ == actionKeyboardEnter:
                debugMsg = f"{iS} Type Enter on keyboard"
                logger.debug(debugMsg)
                # keyboard.press(Key.ENTER) not working reliably so we call this instead
                await pydollKeyboardEnter(browser)
            elif action.typ == actionSleep:
                debugMsg = f"{iS} Sleep {action.v0}s"
                logger.debug(debugMsg)
                await asyncio.sleep(int(action.v0))
            elif action.typ == actionFilterText:
                debugMsg = f"{iS} Filter selection by text: {action.v0}"
                logger.debug(debugMsg)
                if not tmp:
                    raise ScrapingException("No elements selected")

                elements = tmp
                tmp = []
                for element in elements:
                    text = await element.text
                    if action.v0 in text:
                        tmp.append(element)
            elif action.typ == actionFilterAttribute:
                debugMsg = f"{iS} Filter selection by attribute {action.v0}={action.v1}"
                logger.debug(debugMsg)
                if not tmp:
                    raise ScrapingException("No elements selected")

                elements = tmp
                tmp = []
                for element in elements:
                    text = element.get_attribute(action.v0) or ""
                    if action.v1 in text:
                        tmp.append(element)
            elif action.typ == actionFilterIndex:
                debugMsg = f"{iS} Filter selection by index {action.v0}"
                logger.debug(debugMsg)
                if not tmp:
                    raise ScrapingException("No elements selected")

                tmp = [tmp[int(action.v0)]]
            elif action.typ == actionExecuteScript:
                debugMsg = f"{iS} Execute javascript"
                logger.debug(debugMsg)
                await browser.page.execute_script(action.v0, await_promise=True)
            elif action.typ == actionScroll:
                debugMsg = f"{iS} Scroll page"
                logger.debug(debugMsg)
                maxViewHeights = 20
                # scrolls by this many view heights
                viewHeights = 1
                if action.v0 != "": viewHeights = float(action.v0)
                if viewHeights <= 0 or viewHeights > maxViewHeights:
                    raise APIException(f"Invalid scroll viewHeights of {viewHeights} must be between 0 and {maxViewHeights}")

                maxDuration: float = 10
                if action.v1 != "": maxDuration = float(action.v1)
                if maxDuration <= 0:
                    raise APIException(f"Invalid scroll maxDuration of {maxDuration}, must be > 0")

                await browser.page.execute_script("""
                    new Promise(resolve => {
                        // locate scrollable element
                        let el = [...document.querySelectorAll('*')].find(el =>
                            el.scrollHeight > el.clientHeight &&
                            ['auto', 'scroll'].includes(getComputedStyle(el).overflowY)
                        ) || document.scrollingElement;

                        let maxDuration = """ + str(maxDuration) + """*1000;
                        let startTime = performance.now();

                        let i = 0, start = el.scrollTop, height = el.clientHeight, timer = setInterval(() => {
                            let target = start + height * (i + 1) / 100;
                            el.scrollTo(0, target); 
                            if (el.scrollTop >= target - 1) {
                                i++;
                            }
                            if (i >= """ + str(int(viewHeights*100)) + """ || performance.now() - startTime >= maxDuration) { clearInterval(timer); resolve(); }
                        }, 4);
                })""", await_promise=True)
            elif action.typ == actionFillOTP:
                debugMsg = f"{iS} Finding and filling otp"
                logger.debug(debugMsg)
                if (not action.v0 or not action.v1) and ("otpEmail" not in sessionConfig or "otpEmailPassword" not in sessionConfig):
                    raise APIException("Create a session with 'otpEmail' and 'otpEmailPassword' to auto fill otp")

                currentUrl = await browser.page.current_url
                domain = urlToDomain(currentUrl)
                # we just want the registrable domain ( e.g. a.abc.example.com => example.com )
                domain = ".".join(domain.split(".")[-2:])

                code, _ = await asyncio.to_thread(
                    findOTP,
                    sessionConfig.get("otpEmail", action.v0),
                    sessionConfig.get("otpEmailPassword", action.v1),
                    domain,
                    time.time() - 10,
                )
                if not code: raise APIException("Could not find OTP")

                if not tmp:
                    raise ScrapingException("No elements selected")
                if len(tmp) > 1:
                    raise ScrapingException(f"Selection ambigous, {len(tmp)} elements selected")
                else:
                    await tmp[0].type_text(code, humanize=False)
            elif action.typ == actionFillTOTP:
                debugMsg = f"{iS} Filling totp"
                logger.debug(debugMsg)
                if not action.v0 and "totpUri" not in sessionConfig:
                    raise APIException("Create a session with 'totpUri' to auto fill totp")

                code = totp(sessionConfig.get("totpUri", action.v0))
                if not tmp:
                    raise ScrapingException("No elements selected")
                if len(tmp) > 1:
                    raise ScrapingException(f"Selection ambigous, {len(tmp)} elements selected")
                else:
                    await tmp[0].type_text(code, humanize=False)
            else:
                raise APIException(f"Invalid action '{action.typ}'")

            if debug: await browser.takeScreenshot(tempDir, debugMsg, startTime)
    except APIException as e:
        raise e
    except Exception as e:
        errorMsg = f"{debugMsg}: {str(e)}"
        if debug: await browser.takeScreenshot(tempDir, errorMsg, startTime, isError=True)

        raise ScrapingException(errorMsg)
    finally:
        if debug:
            createPdfFromFolder(tempDir, os.path.join(debugDir, f"{int(time.time() * 1000)}_browser.pdf"))
        shutil.rmtree(tempDir)

chromeExtensionToID = {
    "proxy_extension": "mbdgblociamifagpokniibahfmnhaced"
}

async def awakeExtension(tab: Tab, extensionName: str, timeout: int = 10) -> str:
    """ starts the service worker of an extension """ 
    extensionID = chromeExtensionToID[extensionName]

    response: dict[str, Any] = await tab._execute_command({
        "method": "ServiceWorker.startWorker",
        "params": { "scopeURL": f"chrome-extension://{extensionID}/" }
    })

    targetID = ""
    # Wait until its target is available
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        response = await tab._execute_command(
            Command(method="Target.getTargets")
        )

        for target in response["result"]["targetInfos"]:
            if target["url"].startswith("chrome-extension://" + extensionID):
                targetID = target["targetId"]
                break

        if targetID: break
        await asyncio.sleep(0.1)
    if not targetID:
        raise TimeoutError(f"Extension {extensionName} service worker could not be started in under {timeout}s")

    return targetID

class BrowserInfo:
    def __init__(self, id: str, publicAddress: str, privateAddress: str, browserNr: str):
        self.id = id
        self.publicAddress = publicAddress
        self.privateAddress = privateAddress
        self.browserNr = browserNr

browserOSX = "osx"
browserLinuxXVFB = "linux_xvfb"

class BrowserManager:
    userDataDir: str
    maxCount: int
    gotoCount: int
    typ: str
    virtualFrameBufferProcess: subprocess.Popen[Any]|None
    displayNumber: str
    contextID: str
    page: Tab
    isOpen: bool
    humanize: bool
    proxy: str

    def __init__(self, typ: str = browserLinuxXVFB, humanize: bool = True) -> None:
        profile = str(uuid.uuid4())
        self.userDataDir = f"/tmp/chrome_{profile}"
        
        logger.info(f"Created profile {profile}")
        
        self.maxCount = 10 # after how many requests to delete all cookies  
        self.gotoCount = 0
        self.typ = typ
        self.virtualFrameBufferProcess = None
        self.displayNumber = ""
        self.contextID = ""
        self.isOpen = False
        self.humanize = humanize
        self.proxy = ""

        self._origins: set[str] = set()

    async def clearContext(self) -> None: 
        # removes possible popups, 1 browser just allows for 1 tab
        tabs = await self.browser.get_opened_tabs()
        for tab in tabs[1:]: await tab.close()

        for origin in self._origins:
            params = {"origin": origin, "storageTypes": "all"}
            await self.page._execute_command(
                Command(method="Storage.clearDataForOrigin", params=params)
            )
        await self.page.delete_all_cookies()

        self._origins = set()
        # this immediately detects when browser freezes, e.g. after computer sleeps
        # so it can be closed and reopened
        await self.page.go_to("about:blank", timeout=1) 

    def hideWindow(self) -> None:
        if not self.browser._browser_process_manager._process:
            raise APIException("Browser process not started")

        if self.typ == browserOSX:
            subprocess.run([
                "osascript", "-e",
                f'''
                tell application "System Events"
                    tell (first process whose unix id is {self.browser._browser_process_manager._process.pid})
                        repeat with w in every window
                            set position of w to {{25000, 25000}}
                        end repeat
                    end tell
                end tell
                '''
            ])

    async def takeScreenshot(self, dirPath: str, debugMsg: str, startTime: int, isError: bool = False) -> None:
        '''
        startTime is the time the task was started and used for debug messages 
        isError = True adds a red border to the image
        '''
        timestampMs = int(time.time() * 1000)
        secondsPast = (timestampMs // 1000) - startTime
        # for correct ordering we put timestamp in ms into filepath
        # collisions with other images unlikely because we use ms and actions
        # should take longer than that normally
        screenshotPath = f'{dirPath}/{timestampMs}_screenshot.jpeg'
        debugMsg = f"{str(secondsPast).zfill(2)}s {debugMsg}" 

        await self.page.take_screenshot(screenshotPath, quality=100)
        if isError: addRedBorder(screenshotPath)
        addCaption(screenshotPath, debugMsg)

    async def open(self) -> None:
        self.gotoCount = 0
        if not self.isOpen:
            displayNumberStr = ""
            if self.typ == browserLinuxXVFB:
                self.virtualFrameBufferProcess = subprocess.Popen(
                    # -displayfd 1 sends a line to stdout (= fd 1) with auto assigned display number when ready
                    # Plenty of numbers: theoretical min max display number: 0 to 2**31 - 1 ( 2 billion )
                    ["Xvfb", "-displayfd", "1", "-screen", "0", "1920x1080x24"],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    text=True
                )
                assert self.virtualFrameBufferProcess.stdout != None
                #TODO This waits forever may not be optimal
                self.displayNumber = self.virtualFrameBufferProcess.stdout.readline().strip()
                if not self.displayNumber:
                    raise Exception("Could not start Xvfb, unable to assign displayNumber")

                logger.info(f"Acquired Xvfb display number {self.displayNumber}")
                displayNumberStr = f":{self.displayNumber}"

            self.browser = getChrome(displayNumberStr, self.userDataDir)
            self.page = await self.browser.start()

            await self.page.enable_page_events()
            await fixWebRTCLeak(self.page)
            await blockMedia(self.page)
            await blockPopups(self.page)

            self.isOpen = True
            self.hideWindow() 

            # this is required for proxy_extension since we need to wake the extension's service worker regularly  
            await self.page._execute_command({"method": "ServiceWorker.enable"})

            # this event keeps track of all visited origins
            def trackNavigation(event: dict[str, Any]) -> None:
                url = event["params"]["frame"].get("url", "")

                # url to origin
                parts = urllib.parse.urlsplit(url)
                if parts.scheme in {"http", "https"} and parts.hostname:
                    port = f":{parts.port}" if parts.port else ""
                    origin = f"{parts.scheme}://{parts.hostname}{port}"
                    self._origins.add(origin)

            self.frameNavigatedCallbackID = await self.page.on(
                PageEvent.FRAME_NAVIGATED,
                trackNavigation,
            )

    async def close(self) -> None: 
        if self.isOpen:
            try:
                await self.page.remove_callback(self.frameNavigatedCallbackID)
            except:
                pass
            try:
                await self.browser.stop()
            except: 
                pass
            shutil.rmtree(self.userDataDir) 

            self.displayNumber = ""
            if self.typ == browserLinuxXVFB and self.virtualFrameBufferProcess != None:

                self.virtualFrameBufferProcess.terminate()

                try:
                    self.virtualFrameBufferProcess.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self.virtualFrameBufferProcess.kill()
        
            self.isOpen = False

    async def go_to(self, url: str, timeout: int = 40) -> None:
        self.gotoCount += 1
        logger.info(f"browser goto count {self.gotoCount}")
        await self.page.go_to(url, timeout=timeout)

    async def setProxy(self, proxyStr: str = "") -> None:
        if self.proxy == proxyStr: return

        targetID = await awakeExtension(self.page, "proxy_extension")

        #TODO creating a connection handler is inefficient and unneeded,
        # we can avoid it entirely by implementing support for sessionID on pydoll execute_command
        extensionConn = ConnectionHandler(
            connection_port= self.page._connection_handler._connection_port,
            page_id=targetID
        )
        try:
            if proxyStr:
                parsed = urllib.parse.urlsplit(proxyStr)
                if parsed.scheme not in ("http", "https", "socks4", "socks5"):
                    raise APIException("Unsupported proxy scheme")
                if not parsed.hostname or not parsed.port:
                    raise APIException(f"Invalid proxy {proxyStr}")

                result: dict[str, Any] = await extensionConn.execute_command({
                    "method": "Runtime.evaluate",
                    "params": {
                        "expression": f"setProxy('{parsed.scheme}', '{parsed.hostname}', {parsed.port})",
                        "awaitPromise": True,
                        "returnByValue": True
                    }
                })
            else:
                # reset proxy
                result = await extensionConn.execute_command({
                    "method": "Runtime.evaluate",
                    "params": {
                        "expression": "chrome.proxy.settings.clear({scope: 'regular'})",
                        "awaitPromise": True,
                        "returnByValue": True
                    }
                })
        finally:
            await extensionConn.close() # type: ignore[no-untyped-call]

        self.proxy = proxyStr

    async def getStorage(self) -> JsonType:
        storage: dict[str, Any] = {}

        cookies = await self.browser.get_cookies()
        storage["cookies"] = cookies

        storage["origins"] = {}
        for origin in self._origins:
            localStorage, indexedDB = await getOriginStorage(self.browser, origin)
            storage["origins"][origin] = {
                "localStorage": localStorage, "indexedDB": indexedDB
            }
        return storage

    async def loadStorage(self, storage: JsonType) -> None:
        if "cookies" in storage:
            await self.browser.set_cookies(storage["cookies"])

        if "origins" in storage:
            for origin, s in storage["origins"].items():
                if s.get("localStorage") != None and s.get("indexedDB") != None:
                    await loadOriginStorage(self.browser, origin, s["localStorage"], s["indexedDB"])

            self._origins = set(storage["origins"].keys())

STORAGE_JS = (Path(__file__).parent / "data" / "storage.js").read_text(encoding="utf-8")

async def getOriginStorage(browser: Chrome, origin: str) -> tuple[dict[str, str], list[dict[str, Any]]]:
    ''' Gets localStorage and indexedDB '''

    # This tab is deliberately created in the SAME context.
    temp = await browser.new_tab(background=True)

    await temp.enable_fetch_events(resource_type=ResourceType.DOCUMENT)
    routeID = await temp.on(
        FetchEvent.REQUEST_PAUSED,
        partial(blankDocument, temp),
    )

    try:
        await temp.go_to(origin)  # origin is real; response body is synthetic
        result = await temp.execute_script(
            "return Object.entries(localStorage)",
            return_by_value=True,
        )
        localStorage = dict(result["result"]["result"]["value"])

        result = await temp.execute_script(
            STORAGE_JS + "; getIndexedDB();", return_by_value=True, await_promise=True,
        )
        indexedDB = list(result["result"]["result"]["value"])

        return localStorage, indexedDB
    finally:
        await temp.remove_callback(routeID)
        await temp.disable_fetch_events() # type: ignore[no-untyped-call]
        await temp.close()  # type: ignore[no-untyped-call]

async def loadOriginStorage(browser: Chrome, origin: str, localStorage: dict[str, str], indexedDB: list[dict[str, Any]]) -> None:
    temp = await browser.new_tab(background=True)

    await temp.enable_fetch_events(resource_type=ResourceType.DOCUMENT)
    routeID = await temp.on(
        FetchEvent.REQUEST_PAUSED,
        partial(blankDocument, temp),
    )

    try:
        await temp.go_to(origin)  # origin is real; response body is synthetic

        pairs = json.dumps(list(localStorage.items()))
        await temp.execute_script(f"""
            localStorage.clear();
            for (const [name, value] of {pairs})
                localStorage.setItem(name, value);
            """)
        result = await temp.execute_script(STORAGE_JS + f"; loadIndexedDB({json.dumps(indexedDB)});", await_promise=True)
        if result["result"]["result"]["value"] != True: 
            raise APIException(f"Could not load indexed DB for origin {origin}")
    finally:
        await temp.remove_callback(routeID)
        await temp.disable_fetch_events() # type: ignore[no-untyped-call]
        await temp.close() # type: ignore[no-untyped-call]

EMPTY_HTML = base64.b64encode(b"<html></html>").decode()

async def blankDocument(tab: Tab, event: dict[str, Any]) -> None:
    await tab.fulfill_request(
        event["params"]["requestId"],
        response_code=200,
        response_headers=[
            {"name": "Content-Type", "value": "text/html; charset=utf-8"},
        ],
        body=EMPTY_HTML,
    )

async def blockMedia(tab: Tab) -> None:
    ''' for faster loading '''
    async def blockMediaRequests(tab: Tab, event: dict[str, Any]) -> None:
        # we send back real response to avoid infinite loading loops
        ONE_PIXEL_GIF_BASE64 = "R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw=="
        requestId = event['params']['requestId']
        resourceType = event['params']['resourceType']
        if resourceType in (ResourceType.IMAGE, ResourceType.MEDIA, ResourceType.FONT):
            await tab.fulfill_request(
                request_id=requestId,
                response_code=200,
                response_headers=[{"name": "Content-Type","value": "image/gif"}],
                body=ONE_PIXEL_GIF_BASE64,
            )
        else:
            await tab.continue_request(requestId)
    
    # By specifying url patterns we only intercept requests matching those patterns
    # We dont use pydolls Fetch.enable since it only lets us specify 1 url pattern
    rawPatterns = [
        # Images
        "*.png","*.jpg","*.jpeg","*.gif","*.webp","*.avif","*.bmp","*.tif","*.tiff",

        # Video
        "*.mp4","*.webm","*.mov","*.m4v","*.avi","*.mkv",

        # Audio (if you also want to block it)
        "*.mp3","*.wav","*.ogg","*.m4a","*.aac","*.flac",

        # Fonts
        "*.woff","*.woff2","*.ttf","*.otf","*.eot",
    ]
    patterns = [{"urlPattern": p,"requestStage": "Request"} for p in rawPatterns]
    params = {"patterns": patterns}

    await tab._execute_command(Command(method="Fetch.enable", params=params))
    await tab.on(FetchEvent.REQUEST_PAUSED, partial(blockMediaRequests, tab))

async def fixWebRTCLeak(tab: Tab) -> None:
    '''Needs to be called on every new tab'''
    #TODO currenlty removes RTC entirely not returning IP Address, which deviates from standard browsers
    script = """
    if (window.RTCPeerConnection) {
            const originalRTCPeerConnection = window.RTCPeerConnection;
            window.RTCPeerConnection = function(config) {
                if (config && config.iceServers) {
                    config.iceServers = []; // Remove all iceServers to prevent IP leakage
                }
                return new originalRTCPeerConnection(config);
            };
            window.RTCPeerConnection.prototype = originalRTCPeerConnection.prototype;
        }

        window.RTCSessionDescription = undefined;
        window.RTCIceCandidate = undefined;
    """
    params = {"source": script}

    # NOTE disable_page_events clears all added scripts via Page.* and they must be added again
    await tab._execute_command(
        Command(method="Page.addScriptToEvaluateOnNewDocument", params=params)
    )
    
async def blockPopups(tab: Tab) -> None:
    ''' opens popups in current tab instead, is not a definitive solution '''
    script = """
        function shouldRedirect(target) {
            if (!target || ['_self', '_parent', '_top'].includes(target.toLowerCase())) { return false; }

            if (target.toLowerCase() === '_blank') { return true; }

            // By default JS will not popup if target is the name of an iframe
            return !Array.from(document.querySelectorAll('iframe[name]'))
            .some(frame => frame.name === target);
        }

        // links
        document.addEventListener('click', event => {
            const link = event.target.closest?.('a[href], area[href]');

            if (link && shouldRedirect(link.target)) {
                link.target = '_self';
            }
        }, true);

        // forms
        document.addEventListener('submit', event => {
            const form = event.target;
            const submitter = event.submitter;

            if (submitter?.hasAttribute('formtarget')) {
                if (shouldRedirect(submitter.formTarget)) {
                submitter.formTarget = '_self';
            }
            } else if (shouldRedirect(form.target)) {
                form.target = '_self';
            }
        }, true);

        // intercepting window.open
        window.open = new Proxy(window.open, {
            apply(target, thisArg, args) {
                if (shouldRedirect(args[1] || '_blank')) { args[1] = '_self';}

                return Reflect.apply(target, thisArg, args);
            }
        });

        // intercepting anyForm.submit
        HTMLFormElement.prototype.submit = new Proxy(HTMLFormElement.prototype.submit, {
            apply(target, thisArg, args) {
                if (shouldRedirect(thisArg.target)) { thisArg.target = '_self'; }

                return Reflect.apply(target, thisArg, args);
            }
        });
    """
    params = {"source": script}
    await tab._execute_command(
        Command(method="Page.addScriptToEvaluateOnNewDocument", params=params)
    )

def createCache() -> None:
    ''' is idempotent '''
    with closing(sqlite3.connect(cacheDBPath)) as conn, conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS cache (
                key TEXT NOT NULL PRIMARY KEY,
                createdAt INTEGER NOT NULL DEFAULT (strftime('%s', 'now')),
                finalUrl TEXT,
                contentType TEXT,
                sessionSignature TEXT,
                isEmpty INTEGER NOT NULL DEFAULT 0
            )
        """);
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idxCacheCreatedAt
            ON cache(createdAt);
        """)

        try:
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idxCacheSessionSignature
                ON cache(sessionSignature);
            """)
        except sqlite3.OperationalError:
            #TODO remove this migration note in future versions
            raise Exception(
                "It looks like you are still on an older version ( < 0.7 ) of relinos, "
                "look into 'Migrate from Older Versions' on the README.md"
            )

        conn.commit()

createCache()

def setCache(signatureStr: str, response: str, finalUrl: str, contentType: str, sessionID: str, updateOnly: bool = False) -> None:
    """
    One never practically encounters a collision on random data on sha1 in a lifetime
    Even if one does this is just a cache, not critical data

    Atomic: Worst case, file may be newer but db still indicating older age

    if response is "" it creates a virtual db entry without a file and sets isEmpty=1
    this can be useful for aggregate entries e.g. see pagination
    """
    key = sha1(signatureStr)
    sessionSignature = sha1(sessionID)
    isEmpty = 1 if response == "" else 0
    with closing(sqlite3.connect(cacheDBPath)) as conn, conn:
        if updateOnly:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT 1 FROM cache WHERE key = ?", (key,)).fetchone()
            if row is None: raise APIException("Can only add new cache entries with updateOnly = False")

        conn.execute("""
            INSERT INTO cache ("key", finalUrl, contentType, isEmpty, sessionSignature) VALUES (?, ?, ?, ?, ?)
            ON CONFLICT("key") DO UPDATE SET
                createdAt = strftime('%s', 'now'),
                finalUrl = excluded.finalUrl,
                contentType = excluded.contentType,
                isEmpty = excluded.isEmpty,
                sessionSignature = excluded.sessionSignature
        """, (key, finalUrl, contentType, isEmpty, sessionSignature))
        if not isEmpty:
            idStart = key[:2]
            idTail = key[2:]

            Path(os.path.join(cacheDirPath, f"{idStart}")).mkdir(parents=False, exist_ok=True)

            tmpFilepath = os.path.join(cacheDirPath, f"{idStart}/{idTail}_{uuid.uuid4().hex}.html.tmp")
            filepath = os.path.join(cacheDirPath, f"{idStart}/{idTail}.html")

            with open(tmpFilepath, "w") as f:
                f.write(response)

            os.replace(tmpFilepath, filepath)
        conn.commit()

def getCache(signatureStr: str, maxAgeSeconds: int = 0) -> tuple[bool, str, str, str]:
    """
    Returns cachedFound, data, finalUrl 
    """
    key = sha1(signatureStr)
    result = None
    with closing(sqlite3.connect(cacheDBPath)) as conn, conn:
        conn.row_factory = sqlite3.Row

        # +1 avoids returning cached result on maxAgeSeconds=0 when 2nd request arrives within same second as 1st
        minCreatedAt = int(time.time()) - maxAgeSeconds + 1 
        row = conn.execute('SELECT * FROM cache WHERE "key"=? AND createdAt>=?', (key,minCreatedAt)).fetchone()

        result = dict(row) if row else None

    if result is None:
        return False, "", "", ""
        
    if result["isEmpty"] == 1:
        return True, "", result["finalUrl"], result["contentType"]
    idStart = key[:2]
    idTail = key[2:]
    filePath = Path(os.path.join(cacheDirPath, f"{idStart}/{idTail}.html"))
    if filePath.is_file():
        with open(str(filePath)) as f:
            return True, f.read(), result["finalUrl"], result["contentType"]
    else:
        return False, "", "", ""

def clearCache(maxAgeSeconds: int = 0, signatureStr: str = "", sessionID: str = "") -> None:
    ''' cleans up cache older than maxAgeSeconds and other requirements '''
    with closing(sqlite3.connect(cacheDBPath)) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")

        minCreatedAt = int(time.time()) - maxAgeSeconds + 1
        whereClause = "WHERE createdAt < ?"
        values: list[int|float|str] = [minCreatedAt]

        if signatureStr:
            key = sha1(signatureStr)
            whereClause += " AND key = ?"
            values.append(key)

        if sessionID:
            sessionSignature = sha1(sessionID)
            whereClause += " AND sessionSignature = ?"
            values.append(sessionSignature)

        rows = conn.execute("SELECT key FROM cache " + whereClause, values).fetchall()

        for row in rows:
            key = row[0]
            idStart = key[:2]
            idTail = key[2:]
            filePath = Path(os.path.join(cacheDirPath, f"{idStart}/{idTail}.html"))
            if filePath.exists(): os.remove(str(filePath))

        conn.execute("DELETE FROM cache " + whereClause, values)

async def screenshotLoop(browser: BrowserManager, dirPath: str, debugMsg: str, startTime: int) -> None:
    try:
        while True:
            await asyncio.sleep(3)
            await browser.takeScreenshot(dirPath, debugMsg, startTime) 
    except asyncio.CancelledError:
        pass

async def botPass(browser: BrowserManager, url: str, startTime: int, tempDir: str, debugDir: str, debug: bool = False) -> bool:
    hasCloudflare = False

    screenshotTask = None

    if debug:
        screenshotTask = asyncio.create_task(
            screenshotLoop(browser, dirPath=tempDir, debugMsg=f"Goto {url}", startTime=startTime)
        )

    try:
        async with browser.page.expect_and_pass_captchas():
            await browser.go_to(url)

            # just internal testing maybe remove until "has cloudflare" print
            htmlSrc = await browser.page.page_source
            tree = html.fromstring(htmlSrc)
            scripts: list[html.HtmlElement] = cast(list[html.HtmlElement], tree.xpath("//script"))
            for script in scripts:
                src = script.get("src", "")
                if "challenges.cloudflare.com" in src:
                    hasCloudflare = True
                    break

            logger.debug(f"has cloudflare {hasCloudflare}")
            logger.debug('Page loaded, waiting for captcha to be handled...')
    finally:
        if screenshotTask is not None:
            screenshotTask.cancel()
            await asyncio.gather(screenshotTask, return_exceptions=True)

    if hasCloudflare and debug:
        await browser.takeScreenshot(tempDir, "Passed cloudflare", startTime)

    return hasCloudflare

async def pydollKeyboardEnter(browser: BrowserManager) -> None:
    """ see: https://github.com/ChromeDevTools/devtools-protocol/issues/45 """
    #TODO Possibly implement directly in pydoll
    command_down = InputCommands.dispatch_key_event(
        type=KeyEventType.RAW_KEY_DOWN,
        windows_virtual_key_code=13,
        unmodified_text="\r",
        text="\r",
    )
    await browser.page.keyboard._executor._execute_command(command_down)
    command_char = InputCommands.dispatch_key_event(
        type=KeyEventType.CHAR,
        windows_virtual_key_code=13,
        unmodified_text="\r",
        text="\r",
    )
    await browser.page.keyboard._executor._execute_command(command_char)
    command_up = InputCommands.dispatch_key_event(
        type=KeyEventType.KEY_UP,
        windows_virtual_key_code=13,
        unmodified_text="\r",
        text="\r",
    )
    await browser.page.keyboard._executor._execute_command(command_up)

def resolveRelativeUrls(htmlStr: str, baseUrl: str) -> str:
    lxmlRoot = html.fromstring(htmlStr)
    assert isinstance(lxmlRoot, html.HtmlElement)
    lxmlRoot.make_links_absolute(baseUrl)

    response = html.tostring(lxmlRoot, encoding="unicode")
    assert isinstance(response, str)
    return response

async def getMulti(url: str, render: bool = False, actions: list[Action] = [], debug: bool=False, maxCacheAge: int = 0, pagination: Pagination | None = None, proxy: str = "", browser: BrowserInfo|None = None, sessionID: str = "defaultSession", useStorage: bool = False) -> tuple[list[str], list[str], list[str]]:
    """ 
    Behaves similar to Get but supports pagination
    Returns array for each return value of Get
    """

    htmlStrs, finalUrls, signatureStrs = [], [], []

    multiSignatureStrRoot = url + "::::" + generateSignature(actions) + "::::" + generateSignature(render) 
    if useStorage: multiSignatureStrRoot += "::::" + generateSignature(sessionID)

    if pagination:
        # Since we assume pagination requires browser state of the previous pages, 
        # When pagination.maxPages is higher than before we need to go through rendering all previous pages again 

        cachedFound, _, _, _ = getCache(multiSignatureStrRoot + "::::" + str(pagination.maxPages), maxAgeSeconds=maxCacheAge)
        if not cachedFound: maxCacheAge = 0

    htmlStr, finalUrl, signatureStr = await get(
        url=url, render=render, actions=actions, debug=debug, 
        maxCacheAge=maxCacheAge, proxy=proxy, browser=browser, sessionID=sessionID, useStorage=useStorage
    )

    htmlStrs.append(htmlStr)
    finalUrls.append(finalUrl)
    signatureStrs.append(signatureStr)

    if pagination:
        # create virtual cache entry for first page
        setCache(multiSignatureStrRoot + "::::" + str(1), "", "", "", sessionID=sessionID)

        for i in range(int(pagination.maxPages)-1):
            actions = []
            url = ""
            if render:
                actions = [Action(actionSelect, str(pagination.nextPageXPath), ""), Action(actionClick, "", ""), Action(actionSleep, str(pagination.clickDelaySeconds), "")] 
            else:
                selection = html.fromstring(htmlStr).xpath(pagination.nextPageXPath)
                if not selection or not isinstance(selection, list): 
                    # matches action behaviour since it will raise an error if a selector is not found in browser inside ActionLoop
                    raise ScrapingException(f"No elements found with selector '{pagination.nextPageXPath}'")
                elif not isinstance(selection[0], html.HtmlElement):
                    raise ScrapingException(f"Invalid selector {pagination.nextPageXPath}")
                url = selection[0].attrib.get("href", "")
                if url == "": break

                await asyncio.sleep(int(pagination.clickDelaySeconds))

            # signatureStr of previous page is to cache in combination with all previous pages urls, actions, ...

            #TODO there is a possible issue if we get for example 
            # first 4 pages then e.g. set maxCacheAge=0 and just get 2 pages 
            # overwriting the first 2 pages of the 4 page cached request
            # this may not be an issue
            htmlStr, finalUrl, signatureStr = await get(
                url=url, render=render, actions=actions, debug=debug, 
                maxCacheAge=maxCacheAge, proxy=proxy, browser=browser, sessionID=sessionID, useStorage=useStorage, prevSignatureStr=signatureStr
            )

            htmlStrs.append(htmlStr);
            finalUrls.append(finalUrl);
            signatureStrs.append(signatureStr)

            # virtual cache entry for every page up to maxPages
            # +1: since pagination starts at page 2, 
            # +1: 1-indexed
            setCache(multiSignatureStrRoot + "::::" + str(i+1+1), "", "", "", sessionID=sessionID)

    return htmlStrs, finalUrls, signatureStrs

def getUserDebugDir(sessionID: str) -> str:
    return os.path.join(debugDirPath, f"{sha1(sessionID)}")

async def get(url: str, render: bool = False, actions: list[Action] = [], debug: bool=False, maxCacheAge: int = 0, proxy: str = "", browser: BrowserInfo|None = None, sessionID: str = "defaultSession", useStorage: bool = False, prevSignatureStr: str = "") -> tuple[str, str, str]:
    signatureStr: str = ""
    htmlSrc: str = ""
    userDebugDir: str = getUserDebugDir(sessionID)
    finalUrl: str = "" # url after all actions completed
    contentType: str = ""
    cachedFound: bool = False

    if not render and actions:
        raise APIException(f"Task actions only available if render=True")

    # if prevSignatureStr, url, actions or render change item will be recached
    signatureStr = prevSignatureStr + "::::" + url + "::::" + generateSignature(actions) + "::::" + generateSignature(render)
    if useStorage: signatureStr += "::::" + generateSignature(sessionID)

    if debug:
        folder_path = Path(userDebugDir)
        folder_path.mkdir(parents=False, exist_ok=True)

    cachedFound, htmlSrc, finalUrl, contentType = getCache(signatureStr, maxAgeSeconds=maxCacheAge)

    if render and not cachedFound:
        assert browser != None

        async with AsyncSession() as s:
            #TODO always assumes localhost for now, does not try publicAddress or privateAddress of BrowserInfo
            resp = await s.get(
                f"127.0.0.1:{browserWorkerPort}/browser",
                json={
                    "browserNr": browser.browserNr, "proxy": proxy, "sessionID": sessionID, "useStorage": useStorage, "clearContext": prevSignatureStr == "", 
                    "debug": debug, "url": url, "actions": [[a.typ, a.v0, a.v1] for a in actions]
                },
                timeout=60
            )
        if resp.status_code < 200 or resp.status_code > 299:
            if not resp.text: resp.raise_for_status()
            raise HTTPException(status_code=resp.status_code, detail=f"{json.loads(resp.text)['detail']}")
        data = json.loads(resp.text)

        htmlSrc = data["data"]
        finalUrl = data["finalUrl"]
        contentType = data["contentType"]
                
    elif not cachedFound:
        async with AsyncSession() as s:
            if useStorage: await loadStorage(sessionID=sessionID, reqSession=s)
            r = await s.get(url, impersonate="chrome", proxy=proxy)
            finalUrl = r.url
            htmlSrc = r.text
            contentType = r.headers.get("content-type", "")
            if useStorage: await saveStorage(sessionID=sessionID, reqSession=s)

    if debug:
        with open(os.path.join(userDebugDir, f"{int(time.time() * 1000)}_final_site.html"), "w") as f: f.write(htmlSrc)

    if not cachedFound:
        setCache(signatureStr, htmlSrc, finalUrl, contentType, sessionID=sessionID)

    if "text/html" in contentType:
        htmlSrc = resolveRelativeUrls(htmlSrc, finalUrl)
    return htmlSrc, finalUrl, signatureStr

browserStatusIdle = 'idle'
browserStatusTaken = 'taken'

def createBrowsersTable() -> None:
    with closing(sqlite3.connect(dbPath)) as conn, conn:
        conn.execute("""
        CREATE TABLE IF NOT EXISTS browsers (
            id TEXT NOT NULL,
            workerId TEXT NOT NULL,
            browserNr INTEGER NOT NULL,
            publicAddress TEXT NOT NULL,
            privateAddress TEXT NOT NULL,
            lastHeartbeat TEXT NOT NULL,
            browserType TEXT NOT NULL,
            status TEXT NOT NULL,

            PRIMARY KEY (id),
            UNIQUE (workerId, browserNr)
        )
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_lastHeartbeat
            ON browsers (lastHeartbeat)
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_browserType
            ON browsers (browserType)
        """)

createBrowsersTable()

def registerBrowser(workerId: str, browserNr: int, publicAddress: str, privateAddress: str,browserType: str) -> None:
    browserId = workerId + f"{browserNr:04x}"

    with closing(sqlite3.connect(dbPath)) as conn, conn:
        conn.execute("""
            INSERT INTO browsers 
                ( id, workerId, browserNr, publicAddress, privateAddress, browserType, lastHeartbeat, status )
            VALUES (?, ?, ?, ?, ?, ?, datetime('now'), ?)
            ON CONFLICT(id) DO UPDATE SET
                publicAddress = excluded.publicAddress,
                privateAddress = excluded.privateAddress,
                browserType = excluded.browserType,
                lastHeartbeat = datetime('now')
        """, (browserId, workerId, browserNr, publicAddress, privateAddress, browserType, browserStatusIdle))

def getBrowser() -> BrowserInfo | None:
    with closing(sqlite3.connect(dbPath)) as conn, conn:
        try:
            conn.execute("BEGIN IMMEDIATE")

            row = conn.execute("""
                SELECT id, publicAddress, privateAddress, browserNr
                FROM browsers
                WHERE status = ? AND lastHeartbeat > datetime('now', '-30 seconds')
                LIMIT 1
            """, (browserStatusIdle,)).fetchone()

            if row is None: conn.rollback(); return None

            b = BrowserInfo(row[0], row[1], row[2], row[3])

            conn.execute(
                "UPDATE browsers SET status = ? WHERE id = ?", 
                (browserStatusTaken, b.id)
            )

            return b
        except: conn.rollback(); raise

def returnBrowser(browserId: str) -> None:
    with closing(sqlite3.connect(dbPath)) as conn, conn:
        conn.execute(
            "UPDATE browsers SET status = ? WHERE id = ?", (browserStatusIdle, browserId)
        )
