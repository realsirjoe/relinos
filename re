#!python3
import sys
import subprocess
import json
import urllib.request
import urllib.error
import urllib.parse

serverName = "http://0.0.0.0:8032" 

getUsage = """Usage: relinos get [options...] <url>
 -a, --action <type> <v0> <v1> Action to perform
 -c, --cache <duration>        Use cached request if more recent than duration (e.g. 60m, 24h, 30d, 99y, ...)
 -d, --debug                   Debug mode 
 -e, --extraction              XPathschema to use for json format 
 -f, --format <format>         html, md or json 
 -r, --render                  Render the url in a real browser
 -s, --sessionID <sessionID>   Continue with existing session cookies, localStorage and indexedDB"""

doUsage = """Usage: relinos do [options...]
 -c, --cache <duration>        Use cached request if more recent than duration (e.g. 60m, 24h, 30d, 99y, ...)
 -d, --debug                   Debug mode
 -e, --extraction              XPathschema to use for json format
 -f, --format <format>         html, md or json
 --param.<name> <value>        Set a param of routine
 -n, --name <name>             Specify the routine to perform
 -s, --sessionID <sessionID>   Continue with existing session cookies, localStorage and indexedDB"""

def error(text=getUsage):
    print(text)
    sys.exit(1)

def getOpenCommand():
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

    def arg(self):
        return self.args[self.i]

    def eatParam(self, optionName):
        if self.i >= len(self.args) or self.arg().startswith("-"): 
            error(f"option {optionName}: requires parameter")

        arg = self.arg()
        self.i += 1
        return arg

openCommand = getOpenCommand()

args = sys.argv[1:]
if len(args) == 0: error()

p = Parser(args)

subcommand = p.arg()
if subcommand not in ["get", "do", "ls", "search"]:
    # 'get' is the default command
    subcommand = "get"
else:
    p.i += 1

if subcommand == "get":
    url = serverName + "/" + subcommand
    body = {}
    body["url"] = p.eatParam("url") 

    while p.i < len(p.args):
        if p.arg() in ["--render", "-r"]:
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
        elif p.arg() in ["--extraction", "-e"]:
            p.i += 1
            body["extraction"] = p.eatParam("--extraction")
        elif p.arg() in ["--action", "-a"]:
            if "actions" not in body: body["actions"] = []
            p.i += 1
            actionArr = [p.eatParam("--action")]
            for _ in range(2):
                if p.i < len(p.args) and not p.arg().startswith("--"):
                    actionArr.append(p.arg())
                    p.i += 1
                else:
                    actionArr.append("")
            body["actions"].append(actionArr)
        else:
            error(f"Unknown option {p.arg()}")

    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="GET"
    )

    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            respBody = resp.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        try:
            error(json.loads(e.read().decode("utf-8"))["detail"])
        except Exception:
            error("Unknown error")
    
    print(respBody)
    if body.get("debug"):
        debugUrl = resp.headers.get("x-debug-url")
        if debugUrl: subprocess.run([openCommand, debugUrl])
elif subcommand == "do":
    url = serverName + "/" + subcommand
    if p.i >= len(p.args): error(doUsage)

    body = {}
    while p.i < len(p.args):
        if p.arg() in ["--name", "-n"]:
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
        elif p.arg() in ["--extraction", "-e"]:
            p.i += 1
            body["extraction"] = p.eatParam("--extraction")
        elif p.arg().startswith("--param") or p.arg().startswith("--p"): 
            if "params" not in body: body["params"] = {}
            arg = p.arg()
            paramKey = arg.removeprefix("--param.")
            paramKey = paramKey.removeprefix("--p.")
            p.i += 1
            paramValue = p.eatParam(arg)
            body["params"][paramKey] = paramValue
        else:
            error(f"Unknown option {p.arg()}")

    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="GET"
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            respBody = resp.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        try:
            error(json.loads(e.read().decode("utf-8"))["detail"])
        except Exception:
            error("Unknown error")
    
    print(respBody)
elif subcommand in ["ls", "search"]:
    url = serverName + "/" + "search"
    params = {}

    longFormat = False
    while p.i < len(p.args):
        if p.arg() in ["--query", "-q"]:
            p.i += 1
            params["q"] = p.eatParam("--query")
        if p.arg() in ["-l"]:
            p.i += 1
            longFormat = True
        else:
            error(f"Unknown option {p.arg()}")

    queryString = urllib.parse.urlencode(params)
    req = urllib.request.Request(
        url + "?" + queryString,
        headers={"Content-Type": "application/json"},
        method="GET"
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            respBody = resp.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        try:
            error(json.loads(e.read().decode("utf-8"))["detail"])
        except Exception:
            error("Unknown error")

    data = json.loads(respBody)
    if longFormat:
        for item in data:
            print(f"{item['type'][0]:<2}{item.get('domain', '')[:24]:<25}{item['name']}")
    else:
        for item in data:
            print(item["name"])

else: 
    error()
