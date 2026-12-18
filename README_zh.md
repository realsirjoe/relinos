<div align="center">

[English](README.md) · **简体中文** · [日本語](README_ja.md) · [Русский](README_ru.md) · [Português](README_pt.md)
# Relinos

### 面向 Web 的命令行工具

用于**渲染**和**交互**网站、控制**多个浏览器**并提取**结构化数据**

</div>

![Relinos 演示](https://raw.githubusercontent.com/realsirjoe/designs/master/relinos_demo.gif)

# 快速开始

Relinos 可在 Linux 和 macOS 上运行。

**安装**
 
```bash
git clone https://github.com/realsirjoe/relinos
cd relinos
python3 relinos/install.py
```

**快速上手**

获取网页：

```bash
re 'https://duckduckgo.com/?q=cats'
```

如果 1 小时内发出过相同请求，则复用之前的结果：
```bash
re 'https://duckduckgo.com/?q=cats' --cache 1h
```

通过浏览器访问网页，并以 Markdown 格式返回：

```bash
re 'https://duckduckgo.com/?q=cats' --render --format md
```

获取 JSON：
```bash
re 'https://duckduckgo.com/?q=cats' --render --format json --extraction file.json
```

如果不指定文件，程序会提示你输入 XPathSchema。

XPathSchema 用于定义如何提取和转换数据。下面的 XPathSchema 用来提取搜索结果：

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

[了解更多提取功能](#extraction)

复用提取配置：

```bash
re addextraction my_name 'https://duckduckgo.com/?q=cats' --render --format json --extraction file.json
```

之后即可这样使用：

```bash
re 'https://duckduckgo.com/?q=cats' --render --format json --extraction my_name
```

你也可以将请求保存为可复用的例程。例如：

```bash
re addroutine duckduckgo_com_search 'https://duckduckgo.com/?q=||search_term:url_query_quote||' --render --format json --extraction custom_duckduckgo_com_ext
```

之后可以这样调用：

```bash
re do --name duckduckgo_com_search --p.search_term "dogs" --format json
```

[了解更多例程用法](#routines)

如果无法直接通过 URL 完成操作，也可以执行网站交互：
```bash
re 'https://duckduckgo.com' --render --action actionWaitForAndSelect "//*[@name='q']" 2 --action actionType "kittens" --action actionKeyboardEnter --action actionSleep 2
```
[了解更多操作](#actions)

你可以通过以下命令管理和查看例程及提取配置：

列出：`re ls -l`

查看：`re cat duckduckgo_com_search`

删除：`re rm duckduckgo_com_search`

如需与他人分享例程，可以将其导出到文件：

```bash
re cat duckduckgo_com_search > duckduckgo.json
```

对方随后可以通过以下命令导入：
```bash
re import duckduckgo.json
```

你也可以导入托管该文件的 URL，或通过管道将输入传给 `re import`。

各子命令都支持 `--help` 查看更多选项，例如：

```bash
re do --help
```

## 可共享的网站例程

你可以从 [Relinos Registry](https://github.com/realsirjoe/relinos_registry) 导入现成的例程和提取配置。

只需复制 JSON 文件，然后通过 `re import file.json` 导入。

<img src="https://www.google.com/s2/favicons?domain=google.com&sz=64" width="20" height="20" align="absmiddle"> [Google 搜索](https://github.com/realsirjoe/relinos_registry/blob/master/google_com_search)

<img src="https://www.google.com/s2/favicons?domain=maps.google.com&sz=64" width="20" height="20" align="absmiddle"> [Google 地图搜索](https://github.com/realsirjoe/relinos_registry/blob/master/maps_google_com_search)

<img src="https://www.google.com/s2/favicons?domain=youtube.com&sz=64" width="20" height="20" align="absmiddle"> [YouTube 搜索](https://github.com/realsirjoe/relinos_registry/blob/master/youtube_com_search)

<img src="https://www.google.com/s2/favicons?domain=duckduckgo.com&sz=64" width="20" height="20" align="absmiddle"> [DuckDuckGo 搜索](https://github.com/realsirjoe/relinos_registry/blob/master/duckduckgo_com_search)

<img src="https://www.google.com/s2/favicons?domain=ebay.com&sz=64" width="20" height="20" align="absmiddle"> [eBay 搜索](https://github.com/realsirjoe/relinos_registry/blob/master/ebay_com_search)

<img src="https://www.google.com/s2/favicons?domain=skyscanner.com&sz=64" width="20" height="20" align="absmiddle"> [Skyscanner 航班搜索](https://github.com/realsirjoe/relinos_registry/blob/master/skyscanner_com_flight_search)

**实验性自动化**

<a href="https://github.com/realsirjoe/relinos_registry/blob/master/x_com"><img src="https://www.google.com/s2/favicons?domain=x.com&sz=64" width="20" height="20" align="absmiddle"></a>
<a href="https://github.com/realsirjoe/relinos_registry/blob/master/reddit_com"><img src="https://www.google.com/s2/favicons?domain=reddit.com&sz=64" width="20" height="20" align="absmiddle"></a>
<a href="https://github.com/realsirjoe/relinos_registry/blob/master/linkedin_com"><img src="https://www.google.com/s2/favicons?domain=linkedin.com&sz=64" width="20" height="20" align="absmiddle"></a>
<a href="https://github.com/realsirjoe/relinos_registry/blob/master/instagram_com"><img src="https://www.google.com/s2/favicons?domain=instagram.com&sz=64" width="20" height="20" align="absmiddle"></a>
<br>
<a href="https://github.com/realsirjoe/relinos_registry/blob/master/airbnb_com"><img src="https://www.google.com/s2/favicons?domain=airbnb.com&sz=64" width="20" height="20" align="absmiddle"></a>
<a href="https://github.com/realsirjoe/relinos_registry/blob/master/chatgpt_com"><img src="https://www.google.com/s2/favicons?domain=chatgpt.com&sz=64" width="20" height="20" align="absmiddle"></a>
<a href="https://github.com/realsirjoe/relinos_registry/blob/master/netflix_com"><img src="https://www.google.com/s2/favicons?domain=netflix.com&sz=64" width="20" height="20" align="absmiddle"></a>
<a href="https://github.com/realsirjoe/relinos_registry/blob/master/namelix_com"><img src="https://www.google.com/s2/favicons?domain=namelix.com&sz=64" width="20" height="20" align="absmiddle"></a>
<br>
<a href="https://github.com/realsirjoe/relinos_registry/blob/master/bbc_com"><img src="https://www.google.com/s2/favicons?domain=bbc.com&sz=64" width="20" height="20" align="absmiddle"></a>
<a href="https://github.com/realsirjoe/relinos_registry/blob/master/nytimes_com"><img src="https://www.google.com/s2/favicons?domain=nytimes.com&sz=64" width="20" height="20" align="absmiddle"></a>
<a href="https://github.com/realsirjoe/relinos_registry/blob/master/wsj_com"><img src="https://www.google.com/s2/favicons?domain=wsj.com&sz=64" width="20" height="20" align="absmiddle"></a>
<a href="https://github.com/realsirjoe/relinos_registry/blob/master/ft_com"><img src="https://www.google.com/s2/favicons?domain=ft.com&sz=64" width="20" height="20" align="absmiddle"></a>
<br>
<a href="https://github.com/realsirjoe/relinos_registry/blob/master/walmart_com"><img src="https://www.google.com/s2/favicons?domain=walmart.com&sz=64" width="20" height="20" align="absmiddle"></a>

之后，例如可以通过以下命令轻松执行 Google 搜索：

```bash
re do --name google_com_search --p.search_term "dog" --p.max_pages "1" --format json
```

## 获取参数

|参数|说明|示例|
|---|---|---|
|`--url`|要获取的 URL|`"https://example.com"`|
|`--render`|通过真实浏览器渲染网站||
|`--sessionID`|如需在多次请求间保留 cookies、localStorage 和 indexedDB，请使用 `re addsession` 创建 sessionID，并在每次请求中传入。请妥善保管 sessionID，并像密码一样对待！可通过 `re rmsession <your_session_id>` 删除会话。|`1375eb7adbbf4831eeabf1508cb93275`|
|`--cache`|如果缓存结果的时间未超过指定时长，则使用该结果|`"600s"`、`"60m"`、`"2h"`、`"7d"` 或 `"1y"`|
|`--debug`|返回 `x-debug-url` 响应头；访问其中的 URL 可检查并调试交互过程||
|`--includeMeta`|在响应中附带元信息；网站内容位于 `data` 键中||
|`--proxy`|使用指定的 HTTP、HTTPS 或 SOCKS5 代理；必须包含协议方案|`http://127.0.0.1:1080` 或 `socks5://12.98.4.2:1988`|
|`--format`|指定所有交互完成后网站内容的返回格式|`"html"`、`"md"` 或 `"json"`|
|`--action`|要执行的一项网站交互，[参见操作](#actions)|`actionSelect "//div[@id='email']"`|
|`--pagination`|遍历多个页面。接收一个 JSON 数组，包含下一页 URL 对应的 XPath 和要获取的页数|`"//a[@id='nextpage']" "2"`|
|`--extraction`|指定已保存提取配置的名称，或直接提供完整配置。需要将格式设为 `"json"`。正则表达式需要转义，才能保证 JSON 有效。[参见提取](#extraction)，了解如何从最终 HTML 中提取数据。|`"google_com_search_results"`|

## 操作

通过 `--action` 参数可以执行浏览器交互，例如点击或输入。
每项操作包含操作名称，最多还可带两个参数。

`actionClick` 和 `actionType` 会作用于当前选中的元素；参见 `actionSelect` 和 `actionFilter*`。

|操作|参数 1|参数 2|
|---|---|---|
|actionSleep|秒数|-|
|actionClick|-|-|
|actionType|文本|-|
|actionKeyboardEnter|-|-|
|actionScroll|视口高度数|最长等待秒数|
|actionSelect|XPath|-|
|actionWaitForAndSelect|XPath|最长等待秒数|
|actionFilterText|要包含的文本|-|
|actionFilterAttribute|属性名称|属性值|
|actionFilterIndex|索引|-|
|actionExecuteScript|JavaScript|-|
|actionGoTo|URL|-|
|actionFillOTP|OTP 邮箱|OTP 邮箱密码|
|actionFillTOTP|TOTP URI|-|

## 例程

如需保存例程以便日后复用，请为其指定名称和参数。

```bash
re addroutine example_search 'https://example.com/?q=||search_term:url_query_quote||'
```

可通过 `--description` 为例程添加说明，也可以通过 `--p.<your_param_name>.description` 为参数添加说明。
还可以通过 `--p.<name>.default` 和 `--p.<name>.kind` 设置默认值和/或类型。

如果同名例程已经存在，必须指定 `--force` 才能覆盖。

|参数键|说明|
|---|---|
|description|说明|
|default|未提供参数时使用的默认值|
|kind|例如 `"int"`、`"float"`、`"str"`、`"date"`|

可以在 `--url`、`--action` 或 `--pagination` 中使用参数。

参数名用 `||` 包裹；也可以使用 `||paramName:someTransformation||` 指定转换方式。

目前支持的转换方式有 `url_quote` 和 `url_query_quote`。

对于复杂交互，建议拆分成多个例程，例如一个用于搜索，另一个用于购买商品等。

使用 `re ls` 查看所有已保存的例程。

使用 `re addroutine <name> [options...]` 添加例程。

使用 `re rm <name>` 删除例程。

## 提取

使用 `--format` 可以将任意网页的 HTML 转换为 Markdown。

Relinos 还支持通过一种简单且可扩展的新格式，提取和校验结构化数据。

XPathSchema 以树形结构组织数据，因为互联网中的大多数内容都以 HTML 树的形式呈现。该格式是有效的 JSON，因此易于理解和使用。

XPathSchema 示例：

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

这是一个用于 Google 搜索的模式，通过父子关系描述数据结构。
普通键用于描述数据本身，`$` 开头的特殊键则用于定义提取方式。

例如，`$xpath` 用来指定数据在 HTML 中的位置。借助它，可以指定如何查找每条 Google 搜索结果，以及如何在每条结果中查找标题、URL 和描述。

因此，这种格式本身就展示了提取结果的结构。生成的数据如下：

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

|特殊键|说明|示例|
|---|---|---|
|$xpath|用于查找数据的 XPath|`"//div[@class='price']"`|
|$pattern|在 `$extract` 和 `$transform` 之前用于匹配数据的正则表达式|`"\\d[\\.\\d+]?"`|
|$required|数据是否必须存在|`true` 或 `false`|
|$list|以列表形式返回所有匹配项，而不是只返回第一个结果|`true` 或 `false`|
|$format|选中 HTML 的输出格式；父元素会忽略此设置|`"text"`、`"html"` 或 `"md"`|
|$transform|使用预定义函数转换数据|即将推出|
|$extract|使用正则表达式提取字符串，并保留第一个捕获组；请记得转义反斜杠 `\\`|`"(\\d[\\.\\d+]?)US$"`|

使用 `re ls` 查看所有已保存的提取配置。
使用 `re addextraction` 添加提取配置。
使用 `re rm` 删除提取配置。

## 配置

如需更改 Relinos 设置，请编辑 **~/.relinos/config**。

每项设置的格式为 `VARIABLE=VALUE`。

|变量|说明|示例|
|---|---|---|
|PORT|API 监听端口|`1081`|
|BROWSER_WORKER_PORT|浏览器工作进程监听端口|`18765`|
|BROWSER_POOL_SIZE|要运行的浏览器实例数|`2` 或 `10`|

要使配置更改生效，需要重启守护进程。运行 `re stop`；下次调用 CLI 时，守护进程会自动重启。

## 从旧版迁移

如果你要从 Relinos **0.4 以前的版本**升级，例程参数已经重新设计，现在更简单、更灵活，也更不容易出错。
运行以下命令，即可自动将 `~/.relinos` 中现有的例程更新到最新格式：

```source ~/.relinos/env/bin/activate; python3 -m relinos.migrate.to_0_4_routines```

如果你要从 Relinos **0.7 以前的版本**升级，缓存结构已经变更。请运行：

```source ~/.relinos/env/bin/activate; python3 -m relinos.migrate.to_0_7```

如果你要从 Relinos **0.8 以前的版本**升级，提取配置和例程的名称现在必须彼此唯一。请运行：

```git checkout v0.8.0; source ~/.relinos/env/bin/activate; python3 -m relinos.migrate.to_0_8; git checkout master```
