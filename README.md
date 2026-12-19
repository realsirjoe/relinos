<div align="center">

**English** | [简体中文](README_zh.md)
# Relinos

### A CLI for the Web

**render** and **interact** with sites, control **multiple browsers** and extract **structured data**

</div>

![Relinos Demo](https://raw.githubusercontent.com/realsirjoe/designs/master/relinos_demo.gif)

# Getting Started

Relinos runs on Linux and macOS

**Install**
 
```bash
git clone https://github.com/realsirjoe/relinos
cd relinos
python3 relinos/install.py
```

**Quick Start** 

Get a site 

```bash
re 'https://duckduckgo.com/?q=cats'
```

Reuse previous request if made within 1h
```bash
re 'https://duckduckgo.com/?q=cats' --cache 1h
```

Get a site through a browser and return markdown

```bash
re 'https://duckduckgo.com/?q=cats' --render --format md
```

Get JSON
```bash
re 'https://duckduckgo.com/?q=cats' --render --format json --extraction file.json
```

If you don't specify a file it will prompt you to enter the xpathschema

An XPathSchema specifies how to extract and transform data. 
This xpathschema extracts search results

```json
{
    "results": {
        "$xpath": "//*[@data-testid='result']",
        "$list": true,
        "url": { "$xpath": ".//*[@data-testid='result-extras-url-link']/@href" },
        "title": { "$xpath": ".//*[@data-testid='result-title-a']" },
        "description": { "$xpath": ".//*[@data-result='snippet']" }
    }
}
```

[More on Extractions](#extraction) 

Reuse your extraction

```bash
re addextraction my_name 'https://duckduckgo.com/?q=cats' --render --format json --extraction file.json
```

and after

```bash
re 'https://duckduckgo.com/?q=cats' --render --format json --extraction my_name
```

You can also make requests reusable. E.g.

```bash
re addroutine duckduckgo_com_search 'https://duckduckgo.com/?q=||search_term:url_query_quote||' --render --format json --extraction custom_duckduckgo_com_ext 
```

and after you can use it like

```bash
re do --name duckduckgo_com_search --p.search_term "dogs" --format json
```

[More on Routines](#routines) 

If direct urls are not possible you can also perform site actions
```bash
re 'https://duckduckgo.com' --render --action actionWaitForAndSelect "//*[@name='q']" 2 --action actionType "kittens" --action actionKeyboardEnter --action actionSleep 2
```
[More on Actions](#actions) 

Organize and view routines and extractions through

List `re ls -l`

View `re cat duckduckgo_com_search`

Removal `re rm duckduckgo_com_search`

To share your routine with someone else you could

```bash
re cat duckduckgo_com_search > duckduckgo.json
```

Someone could then import it via
```bash
re import duckduckgo.json
```

You can also import an url holding the file or pipe input into re import

For more options you can use --help on every subcommand e.g. 

```bash
re do --help
```

## Shared Site Routines

You can import ready-to-use routines and extractions from the [Relinos Registry](https://github.com/realsirjoe/relinos_registry).

Simply copy a JSON file and import it through `re import file.json`

<img src="https://www.google.com/s2/favicons?domain=google.com&sz=64" width="20" height="20" align="absmiddle"> [Google Search](https://github.com/realsirjoe/relinos_registry/blob/master/google_com_search)

<img src="https://www.google.com/s2/favicons?domain=maps.google.com&sz=64" width="20" height="20" align="absmiddle"> [Google Maps Search](https://github.com/realsirjoe/relinos_registry/blob/master/maps_google_com_search)

<img src="https://www.google.com/s2/favicons?domain=youtube.com&sz=64" width="20" height="20" align="absmiddle"> [YouTube Search](https://github.com/realsirjoe/relinos_registry/blob/master/youtube_com_search)

<img src="https://www.google.com/s2/favicons?domain=duckduckgo.com&sz=64" width="20" height="20" align="absmiddle"> [DuckDuckGo Search](https://github.com/realsirjoe/relinos_registry/blob/master/duckduckgo_com_search)

<img src="https://www.google.com/s2/favicons?domain=ebay.com&sz=64" width="20" height="20" align="absmiddle"> [eBay Search](https://github.com/realsirjoe/relinos_registry/blob/master/ebay_com_search)

<img src="https://www.google.com/s2/favicons?domain=skyscanner.com&sz=64" width="20" height="20" align="absmiddle"> [Skyscanner Flight Search](https://github.com/realsirjoe/relinos_registry/blob/master/skyscanner_com_flight_search)

**Experimental Automations** 

<span style="display: inline-flex; align-items: center; justify-content: center; width: 30px; height: 30px; border: 1px solid #d1d9e0; border-radius: 6px;"><a href="https://github.com/realsirjoe/relinos_registry/blob/master/x_com" style="display: flex; align-items: center; justify-content: center;"><img src="https://www.google.com/s2/favicons?domain=x.com&sz=64" width="20" height="20"></a></span>
<span style="display: inline-flex; align-items: center; justify-content: center; width: 30px; height: 30px; border: 1px solid #d1d9e0; border-radius: 6px;"><a href="https://github.com/realsirjoe/relinos_registry/blob/master/reddit_com" style="display: flex; align-items: center; justify-content: center;"><img src="https://www.google.com/s2/favicons?domain=reddit.com&sz=64" width="20" height="20"></a></span>
<span style="display: inline-flex; align-items: center; justify-content: center; width: 30px; height: 30px; border: 1px solid #d1d9e0; border-radius: 6px;"><a href="https://github.com/realsirjoe/relinos_registry/blob/master/linkedin_com" style="display: flex; align-items: center; justify-content: center;"><img src="https://www.google.com/s2/favicons?domain=linkedin.com&sz=64" width="20" height="20"></a></span>
<span style="display: inline-flex; align-items: center; justify-content: center; width: 30px; height: 30px; border: 1px solid #d1d9e0; border-radius: 6px;"><a href="https://github.com/realsirjoe/relinos_registry/blob/master/instagram_com" style="display: flex; align-items: center; justify-content: center;"><img src="https://www.google.com/s2/favicons?domain=instagram.com&sz=64" width="20" height="20"></a></span>
<br>
<span style="display: inline-flex; align-items: center; justify-content: center; width: 30px; height: 30px; border: 1px solid #d1d9e0; border-radius: 6px;"><a href="https://github.com/realsirjoe/relinos_registry/blob/master/airbnb_com" style="display: flex; align-items: center; justify-content: center;"><img src="https://www.google.com/s2/favicons?domain=airbnb.com&sz=64" width="20" height="20"></a></span>
<span style="display: inline-flex; align-items: center; justify-content: center; width: 30px; height: 30px; border: 1px solid #d1d9e0; border-radius: 6px;"><a href="https://github.com/realsirjoe/relinos_registry/blob/master/chatgpt_com" style="display: flex; align-items: center; justify-content: center;"><img src="https://www.google.com/s2/favicons?domain=chatgpt.com&sz=64" width="20" height="20"></a></span>
<span style="display: inline-flex; align-items: center; justify-content: center; width: 30px; height: 30px; border: 1px solid #d1d9e0; border-radius: 6px;"><a href="https://github.com/realsirjoe/relinos_registry/blob/master/netflix_com" style="display: flex; align-items: center; justify-content: center;"><img src="https://www.google.com/s2/favicons?domain=netflix.com&sz=64" width="20" height="20"></a></span>
<span style="display: inline-flex; align-items: center; justify-content: center; width: 30px; height: 30px; border: 1px solid #d1d9e0; border-radius: 6px;"><a href="https://github.com/realsirjoe/relinos_registry/blob/master/namelix_com" style="display: flex; align-items: center; justify-content: center;"><img src="https://www.google.com/s2/favicons?domain=namelix.com&sz=64" width="20" height="20"></a></span>
<br>
<span style="display: inline-flex; align-items: center; justify-content: center; width: 30px; height: 30px; border: 1px solid #d1d9e0; border-radius: 6px;"><a href="https://github.com/realsirjoe/relinos_registry/blob/master/bbc_com" style="display: flex; align-items: center; justify-content: center;"><img src="https://www.google.com/s2/favicons?domain=bbc.com&sz=64" width="20" height="20"></a></span>
<span style="display: inline-flex; align-items: center; justify-content: center; width: 30px; height: 30px; border: 1px solid #d1d9e0; border-radius: 6px;"><a href="https://github.com/realsirjoe/relinos_registry/blob/master/nytimes_com" style="display: flex; align-items: center; justify-content: center;"><img src="https://www.google.com/s2/favicons?domain=nytimes.com&sz=64" width="20" height="20"></a></span>
<span style="display: inline-flex; align-items: center; justify-content: center; width: 30px; height: 30px; border: 1px solid #d1d9e0; border-radius: 6px;"><a href="https://github.com/realsirjoe/relinos_registry/blob/master/wsj_com" style="display: flex; align-items: center; justify-content: center;"><img src="https://www.google.com/s2/favicons?domain=wsj.com&sz=64" width="20" height="20"></a></span>
<span style="display: inline-flex; align-items: center; justify-content: center; width: 30px; height: 30px; border: 1px solid #d1d9e0; border-radius: 6px;"><a href="https://github.com/realsirjoe/relinos_registry/blob/master/ft_com" style="display: flex; align-items: center; justify-content: center;"><img src="https://www.google.com/s2/favicons?domain=ft.com&sz=64" width="20" height="20"></a></span>
<br>
<span style="display: inline-flex; align-items: center; justify-content: center; width: 30px; height: 30px; border: 1px solid #d1d9e0; border-radius: 6px;"><a href="https://github.com/realsirjoe/relinos_registry/blob/master/walmart_com" style="display: flex; align-items: center; justify-content: center;"><img src="https://www.google.com/s2/favicons?domain=walmart.com&sz=64" width="20" height="20"></a></span>

You can then for example perform an easy Google search

```bash
re do --name google_com_search --p.search_term "dog" --p.max_pages "1" --format json
```

## Get Parameters

|Parameter   |Description                                                               |Example                              |
|------------|--------------------------------------------------------------------------|-------------------------------------|
|`--url`        | Downloads the url                                                        | `"https://example.com"`             |
|`--render`     | Renders the site through a real browser                                  |                                     |
|`--sessionID`  | To preserve cookies, localStorage and indexedDB across requests, create a sessionID with re addsession and include it in every request. Keep sessionIDs private and treat them like passwords! You can remove a session via re rmsession <your_session_id> | `1375eb7adbbf4831eeabf1508cb93275`    |
|`--cache`      | Picks a cached result if it was less than the specified duration ago     | `"600s"` or `"60m"` or `"2h"` or `"7d"` or `"1y"` |
|`--debug`      | Sends back x-debug-url header, visit the url to inspect and debug the interaction   |                      |
|`--includeMeta`| Wraps meta information around the response, site can be found inside `data` key     |                                         |
|`--proxy`      | Uses a supplied http, https or socks5 proxy, must include a scheme       | `http://127.0.0.1:1080` or `socks5://12.98.4.2:1988`          |
|`--format`     | Returns final site after all interactions in the output format           | `"html"` or `"md"` or `"json"`            |
|`--action`     | A website interaction to perform, [see Actions](#actions)                | `actionSelect "//div[@id='email']"`  |
|`--pagination` | Paginates over multiple pages. It is a json array containing the xpath for the next page url and the nr of pages to get | `"//a[@id='nextpage']" "2"`  |
|`--extraction`|  Specify a saved extraction's name or a local json file. Requires format: "json". Don't forget to escape regexes to keep the JSON valid, [see Extraction](#extraction) to apply to the final html  | `"google_com_search_results"`           |

## Actions

You can perform browser interactions, such as clicking or typing, through the `--action` parameter.
Each action contains the action name and a max of 2 parameters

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

## Routines

To save and later reuse a routine, give it a name and parameters.

```bash
re addroutine example_search 'https://example.com/?q=||search_term:url_query_quote||'
```

You can add a description for the routine via `--description` or for a parameter via `--p.<your_param_name>.description`
You can also add a default and/or kind via `--p.<name>.default` and `--p.<name>.kind`


If a routine already exists you must specify `--force` to overwrite it 

|Param Key      |Description                               |
|---------------|------------------------------------------|
|description    |                                          |
|default        | default value if parameter not present   |
|kind           | e.g. "int", "float", "str", "date"       |

You can use params on `--url`, `--action` or `--pagination`

The param name is enclosed inside `||` you may specify a transform via `||paramName:someTransformation||`

Currently available transforms are `url_quote` and `url_query_quote`

It is recommended to use multiple routines for complex interactions, e.g. one for performing a search, one for buying a product, ... 

To view all your saved routines use `re ls`

To add them use `re addroutine <name> [options...]`

To remove them `re rm <name>`

## Extraction

One can transform any page's html into markdown, see `--format`. 

Relinos also supports structured data extraction and validation with an extensible yet simple new format. 

XPathSchema structures data as a tree since most of the internet is represented in that form through html. The format is valid JSON and therefore easy to understand and reason about. 

An example XPathSchema looks like this

```json
{
    "results": {
        "$xpath": "//*[contains(@class, 'Ww4FFb')]",
        "$list": true,
        "url": {
            "$xpath": ".//*[contains(@class, 'zReHs')]/@href",
            "$pattern": "https://.*"
        },
        "title": {
            "$xpath": ".//h3"
        },
        "description": {
            "$xpath": ".//*[contains(@class, 'VwiC3b yXK7lf p4wth r025kc Hdw6tb')]"
        }
    },
    "people_also_search_for": {
        "$xpath": "//*[@class='ngTNl ggLgoc']",
        "$list": true
    }
}
```
This is a schema for Google search.
It describes the data shape through parent child relationships. 
There is regular keys that describe the data itself and special keys starting with '$'. 

For example $xpath specifies what part of the html the data is in.
This way one could specify how to find each Google search result and inside each result how to find the title, url and description

The format itself therefore already shows the final format the extracted data will have.
It will create data like this

```json
{
    "results": [
        {
            "url": "https://en.wikipedia.org/wiki/Ferrari_348",
            "title": "Ferrari 348",
            "description": "The Ferrari 348 (Type F119) is a mid-engined, V8-powered..."
        },
        {
            "url": "https://www.autoscout24.hr/lst/ferrari/348",
            "title": "85 Rezultati za Ferrari 348",
            "description": null
        }
    ],
    "people_also_search_for": [
        "Ferrari 348 for sale",
        "Ferrari 348 price",
        "Ferrari 348 TS",
        "Ferrari 348 GTB",
        "Ferrari 348 Spider",
        "Ferrari 348 GTS"
    ]
}
```

|Special key |Description                                                               |Example                              |
|------------|--------------------------------------------------------------------------|-------------------------------------|
|$xpath      | xpath describing how to find the data                              | `"//div[@class='price']"`             |
|$pattern    | regex to match the data before $extract and $transform             | `"\\d[\\.\\d+]?"`                        |
|$required   | data must exist                                                          | `true` or `false`                       |
|$list       | Return all matching elements as a list instead of the first result.      | `true` or `false`                       |
|$format     | How to format the selected html, parent elements ignore format           | `"text"` or `"html"` or `"md"`            |
|$transform  | uses predefined functions to transform data                              | coming soon                         |
|$extract    | extracts string data with a regex by keeping the first capturing group, make sure to escape '\\'  | `"(\\d[\\.\\d+]?)US$"`                   |

To view all your saved extractions use `re ls`
To add them use `re addextraction`
To remove them `re rm`

## Configuration

To change Relinos settings edit **~/.relinos/config**

Each setting follows the format `VARIABLE=VALUE`.

|variable            |Description                              |Example             |
|--------------------|-----------------------------------------|--------------------|
|PORT                | Port on which the api listens           | `1081`             |
|BROWSER_WORKER_PORT | Port on which the browser worker listens| `18765`            |
|BROWSER_POOL_SIZE   | Number of browser instances to run      | `2` or `10`        |

Restart the daemon for configuration changes to take effect. Run `re stop`, the daemon will automatically restart on your next CLI call.

## REST API

You may use the api instead of the cli directly. 
Read the [API Doc](DOCS_API.md) for detailed usage

## Migrate from Older Versions

If you're upgrading from Relinos **< 0.4** routine parameters have been redesigned to be simpler, more powerful, and less prone to human errors. 
Run 

```source ~/.relinos/env/bin/activate; python3 -m relinos.migrate.to_0_4_routines``` 

to automatically update your existing routines inside `~/.relinos` to the newest version.

If you're upgrading from Relinos **< 0.7** the cache structure has changed. Run

```source ~/.relinos/env/bin/activate; python3 -m relinos.migrate.to_0_7``` 

If you're upgrading from Relinos **< 0.8** Extraction and Routine names must be unique across each other now. Run

```git checkout v0.8.0; source ~/.relinos/env/bin/activate; python3 -m relinos.migrate.to_0_8; git checkout master```
