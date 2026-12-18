#!/usr/bin/env python3
from typing import Any
import os
import signal
import sys
import subprocess
import json
from pathlib import Path
import urllib.request
import urllib.error
import urllib.parse
from time import sleep, monotonic

port, browserWorkerPort = subprocess.check_output(
    ["bash", "-c", '''
        [ -f "$HOME/.relinos/config" ] && source "$HOME/.relinos/config"
        echo "${PORT:-8032} ${BROWSER_WORKER_PORT:-18765}"
    '''],
    text=True
).split()

serverName = f"http://127.0.0.1:{port}" 
workerName = f"http://127.0.0.1:{browserWorkerPort}"

rootUsage = """Usage: relinos [-h|--help] <command> [<args>]

commands:
    get            Fetch a URL, perform actions, and return results ( default )
    do             Run a routine with parameters and return results
    ls, search     List all extractions and routines 
    cat            Display an extraction or routine
    rm             Remove an extraction or routine
    import         Import an extraction or routine
    addsession     Add a session
    rmsession      Remove a session
    addroutine     Add a routine
    addextraction  Add an extraction
    stop           Stop daemon"""

getUsage = """Usage: relinos get <url> [options...]
 -a, --action <type> <v0> <v1>     Action to perform
 -c, --cache <duration>            Use cached response if newer than <duration> (e.g. 60m, 24h, 30d)
 -d, --debug                       Enable debug mode 
 -e, --extraction [name|file.json] Extraction to use for JSON output (prompt if omitted)
 -f, --format <format>             Output format (html, md or json)
 -h, --help                        Get help for commands
 --includeMeta                     Wrap the response and include meta information
 --pagination <xpath> <nrpages>    Go over multiple pages
 -p, --proxy                       Proxy to use for request
 -r, --render                      Render the url in a real browser
 -s, --sessionID <id>              Reuse an existing session (cookies, localStorage, indexedDB)"""

doUsage = """Usage: relinos do [options...]
 -c, --cache <duration>            Use cached response if newer than <duration> (e.g. 60m, 24h, 30d)
 -d, --debug                       Enable debug mode 
 -e, --extraction [name|file.json] Extraction to use for JSON output (prompt if omitted)
 -f, --format <format>             Output format (html, md or json)
 -h, --help                        Get help for commands
 --includeMeta                     Wrap the response and include meta information
 [--p|--param].<name> <value>      Set a routine parameter
 -p, --proxy                       Proxy to use for request
 -n, --name <name>                 Name of the routine to run 
 -s, --sessionID <id>              Reuse an existing session (cookies, localStorage, indexedDB)"""

rmUsage = """Usage relinos rm <name>
 -h, --help                    Print help"""

rmSessionUsage = """Usage relinos rmsession <sessionID>
 -h, --help                    Print help"""

searchUsage = """Usage: relinos ls [options...]
 -h, --help                    Print help
 -l                            List extractions and routines in the long format
 -q, --query <term>            Search query"""

catUsage = """Usage: relinos cat <name>
 -h, --help                    Print help"""

addSessionUsage = """Usage: relinos addsession"""

addRoutineUsage = """Usage: relinos addroutine <name> <url> [options...]
 -a, --action <type> <v0> <v1>  Action to perform
 -c, --cache <duration>         Use cached response if newer than <duration> (e.g. 60m, 24h, 30d)
 -d, --debug                    Enable debug mode 
 --description                  Routine Description
 -e, --extraction <name>        Extraction to use for JSON output
 --force                        Overwrite existing routine
 -f, --format <format>          Output format (html, md or json)
 -h, --help                     Get help for commands
 --includeMeta                  Wrap the response and include meta information
 --pagination <xpath> <nrpages> Go over multiple pages
 --param.<name>.<key> <value>   Param options e.g. --param.<name>.description "Custom description"
 -r, --render                   Render the url in a real browser
 -s, --sessionID <id>           Reuse an existing session (cookies, localStorage, indexedDB)"""

addExtractionUsage = """Usage: relinos addextraction <name> <url> [options...]
 -a, --action <type> <v0> <v1>  Action to perform
 -c, --cache <duration>         Use cached response if newer than <duration> (e.g. 60m, 24h, 30d)
 -d, --debug                    Enable debug mode
 --description                  Extraction Description
 -e, --extraction <file>        Extraction to use for JSON output
 --force                        Overwrite an existing extraction
 -f, --format <format>          Output format (html, md or json)
 -h, --help                     Print help
 --includeMeta                  Wrap the response and include meta information
 --pagination <xpath> <nrpages> Go over multiple pages
 -n, --name                     Routine name
 [--p|--param].<name> <value>   Set a routine parameter
 -p, --proxy                    Proxy to use for request
 -r, --render                   Render the URL in a real browser
 -s, --sessionID <id>           Reuse an existing session"""

importUsage = """Usage: relinos import [options...] <url|file|->
 -h, --help                    Print help
 -f                            Overwrite existing data"""

cmdGet = "get"
cmdDo = "do"
cmdRm = "rm"
cmdRmSession = "rmsession"
cmdSearch = "search"
cmdCat = "cat"
cmdAddSession = "addsession"
cmdAddRoutine = "addroutine"
cmdAddExtraction = "addextraction"
cmdImport = "import"
cmdStop = "stop"

cmds = [cmdGet, cmdDo, cmdRm, cmdRmSession, cmdSearch, cmdCat, cmdAddSession, cmdAddRoutine, cmdAddExtraction, cmdImport, cmdStop]

# aliases
cmdAliases = {
    "ls": cmdSearch
}

defaultCmd = cmdGet

def error(text=getUsage):
    print(text, file=sys.stderr)
    sys.exit(1)

def help(text):
    print(text)
    sys.exit(0)

def getOpenCommand() -> str:
    if sys.platform == "darwin":
        return "open"
    elif sys.platform.startswith("linux"):
        return "xdg-open"
    else:
        error(f"Unsupported OS: {sys.platform}")

class Parser:
    def __init__(self, args):
        self.i = 0
        self.args = args

    def hasMore(self):
        return self.i < len(self.args)

    def arg(self):
        return self.args[self.i]

    def eatParam(self, optionName) -> str:
        if not self.hasMore() or self.arg().startswith("-"): 
            error(f"option {optionName}: requires parameter")

        arg = self.arg()
        self.i += 1
        return arg

def createRequest(method: str, url: str, params: dict[str, str]|None = None, rawBody: str|None = None, jsonData: dict[str, Any]|None = None) -> urllib.request.Request: 
    headers = {"Content-Type": "application/json"}
    if params:
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)

    data = None
    if rawBody is not None:
        data = rawBody.encode("utf-8")
    elif jsonData is not None:
        data = json.dumps(jsonData).encode("utf-8")

    return urllib.request.Request(url,data=data,headers=headers,method=method)

def handleRequest(req: urllib.request.Request):
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            respBody = resp.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        try:
            error(json.loads(e.read().decode("utf-8"))["detail"])
        except Exception:
            error("Unknown error")
    
    return respBody, resp.headers

def startDaemon():
    ''' If the daemon is not already running it starts it '''
    maxStartupTime = 20

    pidFile = os.path.expanduser("~/.relinos/daemon.pid")
    if os.path.exists(pidFile): return

    startScript = subprocess.check_output(
        [os.path.expanduser("~/.relinos/env/bin/python3"), "-c", "import relinos, pathlib; print(pathlib.Path(relinos.__file__).parent / 'start.sh')"],
        text=True
    ).strip()

    subprocess.Popen(
        ["bash", startScript],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        stdin=subprocess.DEVNULL,
        start_new_session=True
    )

    req = createRequest("GET", serverName + "/ping")
    req2 = createRequest("GET", workerName + "/ping")
    st = monotonic()
    while (monotonic() - st) < maxStartupTime:
        try:
            with urllib.request.urlopen(req, timeout=1) as resp: resp.read()
            with urllib.request.urlopen(req2, timeout=1) as resp: resp.read()
            return 
        except Exception:
            pass

        sleep(0.5)
    error("Could not start relinos daemon, unknown error. Report an issue at https://github.com/realsirjoe/relinos")

def stopDaemon():
    pidFile = os.path.expanduser("~/.relinos/daemon.pid")

    if os.path.exists(pidFile):
        with open(pidFile) as f:
            pid = int(f.read().strip())

        os.kill(pid, signal.SIGTERM)

openCommand = getOpenCommand()

p = Parser(sys.argv[1:])
if not p.hasMore() or p.arg() in ["-h", "--help"]: help(rootUsage)

subcommand = p.arg()
if subcommand in cmdAliases: 
    subcommand = cmdAliases[subcommand]

if subcommand not in cmds:
    subcommand = defaultCmd
else:
    p.i += 1

if subcommand != cmdStop: startDaemon()

def eatExtractionParam(p: Parser) -> str | dict[str, Any]:
    if p.hasMore() and not p.arg().startswith("-"):
        extraction = p.eatParam("--extraction")
        if extraction.endswith(".json"):
            try:
                with open(extraction) as f:
                    rawExtraction = f.read()
                    try:
                        extraction = json.loads(rawExtraction)
                    except json.JSONDecodeError:
                        error(f"Invalid xpathschema {rawExtraction}")
            except OSError:
                error(f"Cannot read extraction file '{extraction}'")
        return extraction
    else:
        print("Enter your extraction (press Ctrl+D to finish):", file=sys.stderr)
        rawExtraction = sys.stdin.read()
        try:
            return json.loads(rawExtraction)
        except json.JSONDecodeError:
            error(f"Invalid xpathschema {rawExtraction}")

def parseGet(p: Parser, body: dict[str, Any]) -> bool:
    if not p.arg().startswith("-"):
        body["url"] = p.eatParam("url")
    elif p.arg() in ["--help", "-h"]:
        p.i += 1
        help(getUsage)
    elif p.arg() in ["--render", "-r"]:
        p.i += 1
        body["render"] = True
    elif p.arg() in ["--debug", "-d"]:
        p.i += 1
        body["debug"] = True
    elif p.arg() in ["--format", "-f"]:
        p.i += 1
        body["format"] = p.eatParam("--format")
    elif p.arg() in ["--cache", "-c"]:
        p.i += 1
        body["cache"] = p.eatParam("--cache")
    elif p.arg() in ["--sessionID", "-s"]:
        p.i += 1
        body["sessionID"] = p.eatParam("--sessionID")
    elif p.arg() in ["--proxy", "-p"]:
        p.i += 1
        body["proxy"] = p.eatParam("--proxy")
    elif p.arg() in ["--extraction", "-e"]:
        p.i += 1
        body["extraction"] = eatExtractionParam(p)
    elif p.arg() in ["--action", "-a"]:
        if "actions" not in body: body["actions"] = []
        p.i += 1
        actionArr = [p.eatParam("--action")]
        for _ in range(2):
            #NOTE would miss if a action param is a negative number
            if p.hasMore() and not p.arg().startswith("-"):
                actionArr.append(p.arg())
                p.i += 1
            else:
                actionArr.append("")
        body["actions"].append(actionArr)
    elif p.arg() in ["--pagination"]:
        p.i += 1
        body["pagination"] = [p.eatParam("--pagination"), p.eatParam("--pagination")]
    elif p.arg() in ["--includeMeta"]:
        p.i += 1
        body["includeMeta"] = True
    else:
        return False
    return True

def parseDo(p: Parser, body: dict[str, Any]) -> bool:
    if p.arg() in ["--help", "-h"]:
        help(doUsage)
    elif p.arg() in ["--name", "-n"]:
        p.i += 1
        body["name"] = p.eatParam("--name")
    elif p.arg() in ["--cache", "-c"]:
        p.i += 1
        body["cache"] = p.eatParam("--cache")
    elif p.arg() in ["--format", "-f"]:
        p.i += 1
        body["format"] = p.eatParam("--format")
    elif p.arg() in ["--debug", "-d"]:
        p.i += 1
        body["debug"] = True 
    elif p.arg() in ["--sessionID", "-s"]:
        p.i += 1
        body["sessionID"] = p.eatParam("--sessionID")
    elif p.arg() in ["--proxy", "-p"]:
        p.i += 1
        body["proxy"] = p.eatParam("--proxy")
    elif p.arg() in ["--extraction", "-e"]:
        p.i += 1
        body["extraction"] = eatExtractionParam(p)
    elif p.arg().startswith("--param.") or p.arg().startswith("--p."): 
        if "params" not in body: body["params"] = {}
        arg = p.arg()
        paramKey = arg.removeprefix("--param.").removeprefix("--p.")
        if not paramKey: error("Parameter name cannot be empty")
        p.i += 1
        paramValue = p.eatParam(arg)
        body["params"][paramKey] = paramValue
    elif p.arg() in ["--includeMeta"]:
        p.i += 1
        body["includeMeta"] = True
    else:
        return False
    return True

if subcommand == cmdGet:
    url = serverName + "/" + subcommand
    body = {}

    while p.hasMore():
        didParse = parseGet(p, body)
        if didParse: continue
        error(f"Unknown option {p.arg()}")

    if body.get("url", None) == None: error(getUsage)
    if not body["url"].startswith("http"): error(f"Invalid url '{body['url']}'")

    req = createRequest("GET", url, jsonData=body)
    respBody, respHeaders = handleRequest(req)
    print(respBody)

    if body.get("debug"):
        debugUrl = respHeaders.get("x-debug-url")
        if debugUrl: subprocess.run([openCommand, debugUrl], check=True)

elif subcommand == cmdDo:
    url = serverName + "/" + subcommand
    if not p.hasMore(): error(doUsage)

    body = {}
    while p.hasMore():
        didParse = parseDo(p, body)
        if didParse: continue
        error(f"Unknown option {p.arg()}")

    if not body.get("name"): error("Specify routine name with --name")

    req = createRequest("GET", url, jsonData=body)
    respBody, respHeaders = handleRequest(req)
    print(respBody)
    
    if body.get("debug"):
        debugUrl = respHeaders.get("x-debug-url")
        if debugUrl: subprocess.run([openCommand, debugUrl], check=True)

elif subcommand == cmdSearch:
    url = serverName + "/" + "search"
    params = {}

    longFormat = False
    while p.hasMore():
        if p.arg() in ["--help", "-h"]:
            p.i += 1
            help(searchUsage)
        elif p.arg() in ["--query", "-q"]:
            p.i += 1
            params["q"] = p.eatParam("--query")
        elif p.arg() in ["-l"]:
            p.i += 1
            longFormat = True
        else:
            error(f"Unknown option {p.arg()}")

    req = createRequest("GET", url, params=params)
    respBody, respHeaders = handleRequest(req)

    data = json.loads(respBody)
    if longFormat:
        for item in data:
            print(f"{item['type'][0]:<2}{item.get('domain', '')[:24]:<25}{item['name']}")
    else:
        for item in data:
            print(item["name"])

elif subcommand == cmdCat:
    name = None
    while p.hasMore():
        if not p.arg().startswith("-"):
            if name != None: error(catUsage)
            name = p.eatParam("name")
        elif p.arg() in ["--help", "-h"]:
            help(catUsage)

    if name == None: error(catUsage)

    extractionsUrl = serverName + "/extractions/" + urllib.parse.quote(name)
    routinesUrl = serverName + "/routines/" + urllib.parse.quote(name)
    respBody = None
    for url in [extractionsUrl, routinesUrl]:
        req = createRequest("GET", url)

        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                respBody = resp.read().decode("utf-8")
                break
        except urllib.error.HTTPError as e:
            if e.code != 404:
                try:
                    error(json.loads(e.read().decode("utf-8"))["detail"])
                except Exception:
                    error("Unknown error")

    if respBody == None: error(f"relinos cat {name}: no such extraction or routine")
    print(respBody)

elif subcommand == cmdAddSession:
    url = serverName + "/sessions"
    req = createRequest("POST", url)
    respBody, _ = handleRequest(req)
    print(json.loads(respBody)["sessionID"])

elif subcommand == cmdAddRoutine:
    if p.hasMore() and p.arg() in ["-h", "--help"]:
        help(addRoutineUsage)

    name = p.eatParam("name")
    body = {}
    params = {}

    while p.hasMore():
        if p.arg() in ["-h", "--help"]:
            p.i += 1
            help(addRoutineUsage)
            continue

        didParse = parseGet(p, body)
        if didParse: continue
        
        if p.arg() in ["--force"]:
            p.i += 1
            params["overwrite"] = True
        elif p.arg() in ["--description"]:
            p.i += 1
            body["description"] = p.eatParam("--description")
        elif p.arg().startswith("--p.") or p.arg().startswith("--param."):
            if "params" not in body: body["params"] = {}
            arg = p.arg()
            paramComponents = arg.split(".")
            if len(paramComponents) != 3 or not paramComponents[1] or not paramComponents[2]: 
                error(f"Invalid param '{arg}'")

            paramName = paramComponents[1]
            if paramName not in body["params"]: body["params"][paramName] = {}

            paramKey = paramComponents[2]
            if paramKey not in ["description", "default", "kind"]:
                error(f"Invalid param '{arg}'")

            p.i += 1
            paramValue = p.eatParam(arg)
            body["params"][paramName][paramKey] = paramValue
        else:
            error(f"Unknown option {p.arg()}")

    url = serverName + "/routines/" + urllib.parse.quote(name)

    if body.get("url", None) == None: error(addRoutineUsage)
    if not body["url"].startswith("http"): error(f"Invalid url '{body['url']}'")

    req = createRequest("POST", url, params=params, jsonData=body)
    respBody, _ = handleRequest(req)
    
    print(respBody)

elif subcommand == cmdAddExtraction:
    if p.hasMore() and p.arg() in ["-h", "--help"]:
        help(addExtractionUsage)

    name = p.eatParam("name")
    if name.startswith("http://") or name.startswith("https://"):
        error(addExtractionUsage)

    body = {}
    params = {}

    while p.hasMore():
        if p.arg() in ["-h", "--help"]:
            help(addExtractionUsage)
            continue 

        didParse = parseGet(p, body)
        if didParse: continue
        didParse = parseDo(p, body)
        if didParse: continue
        
        if p.arg() in ["--force"]:
            p.i += 1
            params["overwrite"] = True
        elif p.arg() in ["--description"]:
            p.i += 1
            body["description"] = p.eatParam("--description")
        else:
            error(f"Unknown option {p.arg()}")

    url = serverName + "/extractions/" + urllib.parse.quote(name)
    if not "extraction" in body: error("--extraction required")
    if isinstance(body["extraction"], str): 
        error("Extraction references are invalid for addextraction, reference file or write extraction in prompt")

    if "name" in body and "url" in body:
        error("Either use valid 'do' params or valid 'get' params")

    req = createRequest("POST", url, params=params, jsonData=body)
    respBody, _ = handleRequest(req)

elif subcommand == cmdRm:
    name = None
    while p.hasMore():
        if not p.arg().startswith("-"):
            if name != None: error(rmUsage)
            name = p.eatParam("name")
        elif p.arg() in ["--help", "-h"]:
            help(rmUsage)
        else:
            error(f"Unknown option {p.arg()}")

    if name == None: error(rmUsage)

    extractionsUrl = serverName + "/extractions/" + urllib.parse.quote(name)
    routinesUrl = serverName + "/routines/" + urllib.parse.quote(name)
    respBody = None
    for url in [extractionsUrl, routinesUrl]:
        req = createRequest("DELETE", url)

        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                respBody = resp.read().decode("utf-8")
                break
        except urllib.error.HTTPError as e:
            if e.code != 404:
                try:
                    error(json.loads(e.read().decode("utf-8"))["detail"])
                except Exception:
                    error("Unknown error")

    if respBody == None: error(f"relinos rm {name}: no such extraction or routine")
elif subcommand == cmdRmSession:
    name = None
    while p.hasMore():
        if not p.arg().startswith("-"):
            if name != None: error(rmSessionUsage)
            name = p.eatParam("name")
        elif p.arg() in ["--help", "-h"]:
            help(rmSessionUsage)
        else:
            error(f"Unknown option {p.arg()}")

    if name == None: error(rmSessionUsage)
    url = serverName + "/sessions/" + urllib.parse.quote(name) 
    req = createRequest("DELETE", url)
    handleRequest(req)

elif subcommand == cmdImport:
    url = serverName + "/import"
    params = {}
    while p.hasMore():
        if p.arg() in ["--help", "-h"]:
            p.i += 1
            help(importUsage)
        elif p.arg() in ["-f"]:
            p.i += 1
            params["overwrite"] = True
        else: break

    rawBody = None

    pipeContent = sys.stdin.read().strip() if not sys.stdin.isatty() else None
    if pipeContent:
        rawBody = pipeContent
    else:
        objRef = p.eatParam("reference")
        if objRef.startswith("http://") or objRef.startswith("https://"):
            req = createRequest("GET", objRef)
            rawBody, _ = handleRequest(req)
        else:
            if not Path(objRef).exists(): error(f"relinos import: '{objRef}' does not exist")
            if not Path(objRef).is_file(): error(f"relinos import: '{objRef}' is not a file")
            with open(objRef, encoding="utf-8") as f: rawBody = f.read()

    try:
        body = json.loads(rawBody)
    except json.JSONDecodeError:
        error(f"Cannot import '{rawBody[:97]}{'...' if len(rawBody) > 97 else ''}'")

    req = createRequest("POST", url, params=params, jsonData=body)
    _, _ = handleRequest(req)
elif subcommand == cmdStop:
    stopDaemon()
else: 
    error()
