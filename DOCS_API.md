# API Doc

```bash
bash relinos/start.sh
```

Starts the API if it is not already running.

## Get Endpoint

**Example**
```bash
curl -X GET http://localhost:8032/get \
  -H 'Content-Type: application/json' \
  --data-binary @- <<'JSON'
{
    "url": "https://duckduckgo.com/?q=dogs",
    "render": true,
    "format": "json",
    "extraction": {
        "results": {
            "$xpath": "//*[@data-testid='result']",
            "$list": true,
            "url": { "$xpath": ".//*[@data-testid='result-extras-url-link']/@href" },
            "title": { "$xpath": ".//*[@data-testid='result-title-a']" },
            "description": { "$xpath": ".//*[@data-result='snippet']" }
        }
    }
}
JSON
```

### JSON Parameters

|Parameter   |Description                                                               |Example                              |
|------------|--------------------------------------------------------------------------|-------------------------------------|
|url         | Downloads the url                                                        | `"https://example.com"`               |
|render      | Renders the site through a real browser                                  | `true` or `false`                   |
|sessionID   | To preserve cookies, localStorage and indexedDB across requests, create a sessionID with POST /sessions and include it in every request. Keep sessionIDs private and treat them like passwords! You can remove a session via DELETE /sessions/your_session_id | `1375eb7adbbf4831eeabf1508cb93275`    |
|cache       | Picks a cached result if it was less than the specified duration ago     | `"600s"` or `"60m"` or `"2h"` or `"7d"` or `"1y"` |
|debug       | Sends back x-debug-url header, visit the url to inspect and debug the interaction   | `true` or `false`    |
|includeMeta | Wraps meta information around the response                               | `true` or `false`                       |
|proxy       | Uses a supplied http, https or socks5 proxy, must include a scheme       | `http://127.0.0.1:1080` or `socks5://12.98.4.2:1988`          |
|format      | The output format                                                        | `"html"` or `"md"` or `"json"`            |
|actions     | A list of website interactions to perform, [see Actions](#actions) | `[["actionSelect", "//div[@id='email']", ""],["actionClick", "", ""]]`  |
|pagination  | Paginates over multiple pages. It is a json array containing the xpath for the next page url and the nr of pages to retrieve | `["//a[@id='nextpage']", "2"]`  |
|extraction   | Specify a saved extraction's name or a full xpathschema. Requires format: "json". Don't forget to escape regexes to keep the JSON valid, to apply to the final html  | `"google_com_search_results"`           |

### Actions

**Example**

```json
[
    ["actionWaitForAndSelect", "//textarea[@name='q']", "1"],
    ["actionType", "My Search Query", ""],
    ["actionKeyboardEnter", "", ""],
    ["actionSleep", "2", ""]
]
```

An action always must be an array of length 3
`actionClick` and `actionType` interact with the current selected element see actionSelect and actionFilter*

|Action                 |Param 1           |Param 2             |
|-----------------------|------------------|--------------------|
|actionSleep            |nr of seconds     |-                   |
|actionClick            |-                 |-                   |
|actionType             |text              |-                   |
|actionKeyboardEnter    |-                 |-                   |
|actionScroll           |nr of view heights|max seconds to wait |
|actionSelect           |xpath             |-                   |
|actionWaitForAndSelect |xpath             |max seconds to wait |
|actionFilterText       |text to contain   |-                   |
|actionFilterAttribute  |attribute name    | attribute value    |
|actionFilterIndex      |index             |-                   |
|actionExecuteScript    |javascript        |-                   |
|actionGoTo             |url               |-                   |
|actionFillOTP          |otp email         |otp email password  |
|actionFillTOTP         |totp uri          |-                   |

## Do Endpoint

**Example**
```bash
curl --request GET \
  --url http://localhost:8032/do \
  --header 'Content-Type: application/json' \
  --data '{
    "name": "google_com_search",
    "params": { "search_term": "dog", "max_pages": "1"},
    "format": "json"
}'
```

### JSON Parameters
|Parameter   |Description                                                               |Example                              |
|------------|--------------------------------------------------------------------------|-------------------------------------|
|name        | routine name                                                             | `example_com_search`                |
|params      | key value object of the params to use                                    | `{"search_term": "dogs", "pages": "3"}` |
|sessionID   | To preserve cookies, localStorage and indexedDB across requests, create a sessionID with POST /sessions and include it in every request. Keep sessionIDs private and treat them like passwords! You can remove a session via DELETE /sessions/your_session_id | `1375eb7adbbf4831eeabf1508cb93275`    |
|cache       | Picks a cached result if it was less than the specified duration ago     | `"600s"` or `"60m"` or `"2h"` or `"7d"` or `"1y"` |
|debug       | Sends back x-debug-url header, visit the url to inspect and debug the interaction   | `true` or `false`    |
|includeMeta | Wraps meta information around the response                               | `true` or `false`                       |
|proxy       | Uses a supplied http, https or socks5 proxy, must include a scheme       | `http://127.0.0.1:1080` or `socks5://12.98.4.2:1988`          |
|format      | The output format                                                        | `"html"` or `"md"` or `"json"`            |
|extraction   | Specify a saved extraction's name or a full xpathschema. Requires format: "json". Don't forget to escape regexes to keep the JSON valid, to apply to the final html  | `"google_com_search_results"`           |

## Add Extraction
**POST /extractions/your_extraction_name**

### JSON Parameters
|Parameter   |Description                         |Example                     |
|------------|------------------------------------|----------------------------|
|\*get params|Parameters accepted by `/get`       |                            |
|\*do params |Parameters accepted by `/do`        |                            |
|description |Describes the extraction            | `search results`           |
|overwrite   |Overwrite existing extraction       | `true` or `false`          |

## View Extraction
**GET /extractions/your_extraction_name**

## Remove Extraction
**DELETE /extractions/your_extraction_name**

## Search Extractions
**GET /extractions?q=optional_search_term**

## Add Routine
**POST /routines/your_routine_name**

```bash
curl --request POST \
  --url http://localhost:8032/routines/your_routine_name \
  --header 'Content-Type: application/json' \
  --data-binary @- <<'JSON'
{
    "description": "",
    "params": {
        "search_term": {
            "description": "Can contain spaces",
            "default": ""
        },
        "max_pages": {
            "description": "",
            "default": "1",
            "kind": "int"
        }
    },
    "url": "https://www.google.com",
    "render": true,
    "actions": [
        ["actionWaitForAndSelect", "//textarea[@name='q']", "1"],
        ["actionType", "||search_term||", ""],
        ["actionSleep", "1", ""],
        ["actionKeyboardEnter", "", ""],
        ["actionSleep", "2", ""]
    ],
    "pagination": ["//*[@id='pnnext']", "||max_pages||"],
    "extraction": ""
}
JSON
```
Parametrize content inside url, pagination or actions
e.g. `"https://example.com?q=||search_term||"`

### JSON Parameters
|Parameter   |Description                         |Example                     |
|------------|------------------------------------|----------------------------|
|\*get params|Parameters accepted by `/get`       |                            |
|description |Describes the routine               | `Searches some site`       |
|overwrite   |Overwrite existing routine          | `true` or `false`          |
|params      |Object containing params            | `{"search_term": {"description": "searching something"}}` |

### Param Keys

|Param Key      |Description                               |
|---------------|------------------------------------------|
|description    |                                          |
|default        | default value if parameter not present   |
|kind           | e.g. "int", "float", "str", "date"       |

## View Routine
**GET /routines/your_routine_name**

## Remove Routine
**DELETE /routines/your_routine_name**

## Search Routines
**GET /routines?q=optional_search_term**

## Add Session
**POST /sessions**

## Delete Session
**DELETE /sessions/your_session_id**

## Import
**POST /import**
Put the object you retrieved from **/extractions/your_extraction_name** or **/routines/your_routine_name** into the body

## Error Handling

2xx — The request was successful.

4xx — The request failed due to a client-side error, such as invalid parameters or a missing resource.

5xx — The server encountered an error while processing the request.

Errors are returned in JSON, `detail` contains further information on the error
