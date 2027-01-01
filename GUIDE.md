# Usage and privacy guide

Local pseudonymization for Claude Code, agy, Codex and Copilot on Linux, macOS and Windows. A local proxy replaces sensitive text with stable placeholders before forwarding supported model requests. It restores values in replies and selected local tool arguments. Copilot is experimental and works with your own model API key only.

**Beta.** The CLI still uses a remote model. Detection can miss data or mask too much. Only requests routed through the proxy are checked. Start with synthetic data, especially after updating a client.

## Install

Use Linux on x86_64 or aarch64, macOS 14 or newer on Apple silicon, or Windows on x64 or ARM64, with an authenticated Claude Code, agy or Codex CLI, or a Copilot CLI with a model of your own (it works with your own model only, see [What changes in a session](#what-changes-in-a-session)). The [README](README.md#install) has one install command for each system. It installs [uv](https://docs.astral.sh/uv/) if needed, then the program, then runs `zytto setup`.

Interactive review opens a window, so it needs a graphical session and does not work over SSH. Linux needs one of Kitty, Alacritty, foot or xterm, and less for the preview. macOS opens Terminal. Windows opens a console window. Inside WSL, follow the Linux steps.

To answer the question about PDFs and images in advance, add `--documents` or `--no-documents` (on Windows `-Documents` or `-NoDocuments`). Linux still asks before it installs a missing terminal or `less`:

```sh
curl -LsSf https://raw.githubusercontent.com/webinadvance/zytto/main/install.sh | sh -s -- --documents
```

```powershell
powershell -ExecutionPolicy Bypass -c "& ([scriptblock]::Create((irm https://raw.githubusercontent.com/webinadvance/zytto/main/install.ps1))) -Documents"
```

Or install it yourself, with uv or with pip and Python 3.12, then run `zytto setup`:

```sh
uv tool install zytto --python 3.12 --torch-backend cpu
pip install zytto --extra-index-url https://download.pytorch.org/whl/cpu
```

`zytto setup` asks whether to add PDFs and images, which installs Poppler and Tesseract with the package manager of your system. `--documents` and `--no-documents` answer in advance. It then downloads OCR data and a pinned copy of fzf, about 40 MB, and verifies their checksums. The AI models, about 1.9 GB, come when you first start Documents or Max, or with `--models`. Scripts cannot answer that question, so run `zytto setup --models` before you use them with Documents. It can be repeated. Only the Linux package manager needs sudo. Detection runs on CPU, so `--torch-backend cpu` leaves out several GB of NVIDIA libraries on Linux. If `zytto` is not found, run `uv tool update-shell` and open a new terminal.

| Task | Command |
|---|---|
| Update | `zytto update`, or run the install command again. With pip and on Windows, `zytto update` shows the commands |
| Install the latest code instead | `uv tool install git+https://github.com/webinadvance/zytto`, needs Git |
| Uninstall | `uv tool uninstall zytto`, or `pip uninstall zytto` |
| Delete the models | Delete the folder `zytto/models` in the data folder |
| Delete the key, saved choices, cache and logs | `zytto clear` |

The data folder is `~/.local/share` on Linux and macOS and `%LOCALAPPDATA%` on Windows. `XDG_DATA_HOME` overrides it.

Close running sessions before you update.

Zytto never updates itself. When you start a session it asks PyPI for the newest version number, and tells you in one line if there is a newer one and how to install it. It never waits for the answer. The request holds nothing about you or your files, but like every download it shows PyPI your IP address. `ZYTTO_NO_UPDATE_CHECK=1` in the environment turns it off. On Windows a running program cannot be replaced, so `zytto update` shows the commands to run. Do not use `uv tool upgrade`: it can download several GB of NVIDIA libraries.

Up to 0.3.0b19 `zytto mcp` was called `zytto config`, which is now something else: it chooses what `--zytto-code` hides, an experiment. In those versions a server got the names you type only if you allowed it. Now every server that you ticked gets them. What was off stays off.

Up to 0.3.0b15 Gmail needed the option `--zytto-gmail` and a program that was never published. The option is ignored now: set up your mail once with [`zytto mail`](#mail).

Up to 0.3.0b2 this program was called `ai-cli-anonymizer` and its command was `anon`. The install command removes the old version and keeps its models. Its saved choices are kept too, unless Zytto already has its own: the two are not merged. Options that began with `--anon-` now begin with `--zytto-`.

## Try it

```sh
zytto claude "Write a reminder to every customer in customers.csv who is 30 days late"
zytto claude --zytto-scan=./contracts "Compare the contracts and list the deadlines"
zytto claude --zytto-strict --zytto-preview "Summarize medical-report.pdf"
zytto agy -p "Why does the import of customers.csv fail?"
zytto codex exec "Sort customers.csv by city"
```

- The launcher always applies automatic masking. Doubtful names, companies and numbers are hidden where they stand. So are the postcode and town beside a street, towns in a text with other private data, and birth dates at least 10 years old. A town that you type yourself stays visible, so that the AI can search for it. A window asks about the few values that are left. Add `--no-review` to skip it. Space toggles a value, Alt-Space enters a space, Ctrl-Y adds typed text, Enter saves, and Esc cancels. Unticked values are remembered. Automatic rules still apply.
- **File names:** in `Referto_Visentin.pdf` no sentence says what is a name, so GLiNER is asked about each word. What can be a name is hidden there, ordinary words stay, and nothing is asked. Your client still opens the files, because the real names are put back on your computer. `uv run --group bench python -m bench.words` measures it with words that the model was not set with: 82 of 83 names hidden, 62 of 78 ordinary words visible.
- `--zytto-strict` adds date, partial name and location masking with review. `--zytto-preview` opens the final JSON for each model request, including token counts. Press q to exit the pager, then type SEND to approve.
- `--zytto-scan=FOLDER` reviews files before starting. Use `zytto scan --all FOLDER` to revisit decisions. It reads `.txt`, `.md`, `.csv`, `.tsv`, `.json`, `.html`, `.xml`, `.yaml`, `.log`, `.eml`, `.docx`, `.odt`, PDFs and common images, up to 100 MB each and 100 pages for a PDF. Office files with pictures or embedded objects and emails with attachments cannot be checked this way, and `--zytto-scan` does not start a session while a file of these kinds cannot be read. Other kinds in the folder, such as `.xlsx`, are listed as not checked and do not stop the session, unless there is nothing else to check. It **skips hidden files and folders such as `.env` without a word**. Source code is not scanned in advance, only when the client reads it. OCR and text extraction can omit content.
- `zytto hide` asks for words that are always hidden, in every mode, one per line. `zytto hide Bluebird "Green Valley"` works too, but then they stay in the history of your shell. Names of several words are also found as `GreenValley`, `green_valley` and `green-valley`, but not glued to another word in small letters, such as `bluebirdexport`: only Code and Max hide that. `zytto hide --list` shows and removes them.
- `zytto forget` removes one exact choice. `zytto forget --all` resets decisions. Both reset scan history. Restart active sessions to reload choices.
- `zytto clear` deletes everything Zytto has saved: the key of the placeholders, saved choices, scan history, the detection cache, all logs and temporary files left by a crash. It lists them and asks first, `--yes` skips the question. It refuses while a session or scan of this version is running, so close sessions of older versions yourself. If a session with another data folder is running, the temporary files stay. The models stay. The next session makes a new key, so the same value gets another placeholder, and a placeholder left in a file can no longer be matched to its value. It cannot be undone. It does not touch the history that the clients keep themselves, which can hold real values, or backups.
- Some facts are hidden too, not only names: words that say somebody is disabled or ill, such as "categorie protette", "legge 104" or "disability benefits". Plain medical words stay visible, or the AI could not work on a report. Zytto cannot judge every private fact: what you earn or what you are looking for stays readable. **Claude Code also sends its memory and your CLAUDE.md in every session**, so keep such facts out of them, or hide the words with `zytto scan` and Ctrl-Y.
- Claude's `--zytto-images` sends unchecked originals. It cannot be combined with strict mode or desktop typing.

## How it works

<div align="center">

<img src="https://raw.githubusercontent.com/webinadvance/zytto/main/assets/infographic.png" width="820" alt="The way of a request, in nine steps. On your computer: 1. Claude Code or Antigravity CLI sends John Smith. 2. Zytto, a local proxy in Python and aiohttp on 127.0.0.1, catches it. 3. Tesseract OCR and Poppler turn images and PDFs into text. 4. Fixed rules, Rizzo 0.3B on ONNX Runtime and GLiNER2 on PyTorch look for private data. 5. In doubt, a window asks you. 6. John Smith becomes PERSON_5a276416, made with HMAC-SHA256 and a local key. 7. If a known private value is still in there, nothing is sent. Then: 8. The AI sees placeholders. 9. Back on your computer, you see John Smith again.">

</div>

### One real request

You ask why John Smith can't log in, and Claude Code reads `users.csv`. This is what it wanted to send (`-`) and what left the computer (`+`), run with invented data:

```diff
 {"model": "claude-opus-5-6", "messages": [
   {"role": "user",
-   "content": "Why can't John Smith log in?"},
+   "content": "Why can't PERSON_7e4ee2b2 log in?"},
   {"role": "assistant", "content": [{"type": "tool_use", "id": "toolu_01", "name": "Read", "input": {"file_path": "users.csv"}}]},
   {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "toolu_01",
-   "content": "name,email,phone,password\nJohn Smith,john.smith@example.com,+1 415 555 0132,Blue-Harbor-42"}]}]}
+   "content": "name,email,phone,password\nPERSON_7e4ee2b2,EMAIL_dd7b9fe4,PHONE_5e253848,SECRET_dff878e5"}]}]}
```

The answer takes the same way back:

```diff
- PERSON_7e4ee2b2's account uses EMAIL_dd7b9fe4
+ John Smith's account uses john.smith@example.com
```

- **Placeholder** = kind + the first 8 hex digits of `HMAC-SHA256(key, value)`. The key is random, is made on your computer and stays there. The same value always gets the same placeholder, so the AI can still tell people apart and follow them through files.
- **Before anything leaves**, a second check reads the finished JSON again. The request is not sent if it still holds a value you chose to hide, a password or key of 8 or more characters that was found before, or something with a fixed form, such as an email, a phone number or an IBAN. It cannot catch everything: a name that only the models found, or a shorter password, would pass it.

Two models look for private data together, both on your computer:

| Model | Good at | Size |
|---|---|---|
| [Rizzo](https://huggingface.co/SoldaLabs/rizzo-pii-0.3B-onnx) | Italian data, names, phones, emails, documents | 0.6 GB |
| [GLiNER2](https://huggingface.co/fastino/gliner2-privacy-filter-PII-multi) | Names, companies, addresses, bank data, passwords | 1.2 GB |

### Images and PDFs

By default, the AI never gets the image, screenshot or PDF itself. Zytto reads it **on your computer** and sends only the masked text. If it can't be read, it is held back.

| | Without Zytto | With Zytto |
|---|---|---|
| What the AI gets | The whole file | Only its text, masked |
| Faces, signatures, photos | Visible | Never sent |
| Layout, colors, charts | Visible | Lost |

Does the AI need to see the picture, such as a design or a chart? `zytto claude --zytto-images` sends images and PDFs **as they are, unchecked**, for that session.

### Source code without AI (alpha)

The Code mode, `--zytto-code`, is an experiment for work on source code, with Claude Code, Antigravity CLI and Codex CLI. It can change or disappear. It works the other way round, without AI: in the conversation only the words of its dictionaries and numbers of up to 6 digits stay readable.

The menu at the start offers it next to Documents, the normal mode with AI, and Max. The cursor stands on what you chose last **in the same folder**, and on Documents in a new one, so that a contract is not opened in the mode of your last code project. There is no menu with `--zytto-ai`, `--zytto-code`, `--zytto-max`, `--zytto-strict`, `--zytto-images` or `--zytto-scan`, nor in scripts, pipes and calls such as `claude -p`: without an option these use Documents.

**Max**, `--zytto-max`, also alpha, uses both together: it hides what the AI finds **and** every word that is in no dictionary, with all dates, places and partial names. It never asks, everything doubtful is hidden. A company that the AI finds in a text, such as Blue River, is then hidden as `blue_river` in code too. It is as slow as Documents, and more harmless words are hidden, so the AI understands less: it cannot tell which date comes first, for example. Numbers of up to 6 digits stay readable, and names made of normal words can still get through.

- **What it is good at:** a name that no dictionary has, such as a client in `class FerrettoInvoice` or `/srv/ferretto`. The models of the normal mode often take such a name for code.
- **Company names.** From a declaration like `"company": "Blue River"`, Zytto can also recognize `BlueRiver`, `blue_river` and `blue-river` in the session. A declaration needs a quoted name of two or more words with capitals. One ordinary word is hidden only in that place, because `"company": "String"` would otherwise hide every `string`. The rule is in `2-companies.toml`.
- **Ordinary words can still get through.** A name like Bluebird is hidden where a field says it is a company, but not in `getBluebird()`. To hide it everywhere from the first request, list it in a file under `~/.local/share/zytto/patterns`, such as `mine.toml`. Names with spaces also match common joined spellings in identifiers.

  ```toml
  [[rule]]
  name = "CLIENT"
  words = ["Bluebird", "Green Energy"]
  ```

- **New identifier spellings.** When generating a path or code, the AI can ask a local file tool for `{{lower:NAME_1a2b3c4d}}`. Zytto converts the name before the tool runs. The other available conversions are `upper`, `snake`, `camel`, `pascal` and `kebab`. This works on individual name placeholders in file tools only. It does not evaluate expressions, run a shell command or change how external tools receive values.
- **Typos.** In what you type, a word with a mistake becomes the usual word it is closest to: `puhs` is sent as `push`. Not in quotes, code or commands such as `git switch devel`, and files and logs are never changed. A name in small letters can be taken for a typo too, so write names with a capital letter. To switch it off, untick the lists called Typos in `zytto config`.
- **Hidden numbers cannot be compared.** The AI sees numbers of up to 6 digits. It cannot tell which of two longer ones is larger.
- **For mails, documents and customer data use Documents.** It finds more of them, as the table in the [README](README.md#which-mode) shows.
- Passwords, keys and user names are found by the same rules as in the normal mode.
- `zytto config` lists every file with rules or words. All are on until you untick them. Without `0-numbers.toml` numbers are hidden from 3 digits, but then the AI cannot compare or sort them. Dates of the last ten years stay readable unless you tick them.
- The files are plain text: [rules](zytto/code/patterns/README.md), [languages](zytto/code/languages/README.md) (English and Italian), [programming languages](zytto/code/programming/README.md) and [whitelists](zytto/code/whitelist/README.md).
- It also hides harmless things, such as the names of a project that it does not know.
- The instructions of the CLI itself, such as its system prompt, are checked by the fixed rules only.

`uv run --group bench python -m bench.code --normal` measures it next to the normal mode. For names in source code it puts invented ones into real files of public packages.

## What changes in a session

The interface, login, commands and most options stay the same. Features that would send data around the proxy are off:

- Claude: claude.ai connectors, Claude in Chrome, cloud and remote sessions, cloud reviews, remote agents (they run locally instead), background sessions, tools that upload files or start remote work, and `--settings`.
- agy: the shared server, the web hub, remote sessions and agents, and Remote Control. Direct web access, telemetry and updates are blocked through the standard proxy variables, which a program can ignore. Run `agy login` and `agy update` without `zytto`.
- agy works with a Google account or a [Gemini API key](https://antigravity.google/docs/cli/install). Google Cloud credentials (ADC) and custom gateways are refused.
- Codex (experimental): apps, plugins, web search, image generation, Codex Cloud, remote sessions, the shared background server, telemetry, feedback, `--oss` and `--profile`. `notify` and hooks are off too, because these programs would get the real text and the key of the local proxy. MCP servers on your computer work. Settings that choose the provider, `mcp_servers` on the command line, and `shell_environment_policy`, cannot be changed with `-c`. Run `codex login`, `codex mcp` and `codex update` without `zytto`.
- Codex 0.160 or newer works with a ChatGPT account or an OpenAI API key. Custom gateways are refused. Its newest models normally write one program for all their tools. Zytto asks for ordinary tools instead, because in such a program it could not tell which value goes where. If a model sends one anyway, it gets no real values.
- Copilot 1.0.100 or newer (experimental, tested on Windows with 1.0.129) works with a model of your own only. Set ZYTTO_COPILOT_UPSTREAM to its address and ZYTTO_COPILOT_MODEL_ID to the model name, and ZYTTO_COPILOT_API_KEY if it wants a key: a Copilot subscription cannot go through Zytto, its address cannot be redirected and GitHub's own models are gated to GitHub's sign-in. Zytto gives the CLI one provider of its own, a providers.json in the private session folder, so no GitHub token rides on a model request; tokens and telemetry variables are taken out of the session first. Refused too: remote and editor-driven sessions, sharing, plugins, MCP injection, LSP and permission escalators, because these would send data around the proxy. The CLI still starts a computer-use helper next to it, which the proxy does not route. Subagent requests arrive labeled x-interaction-type: conversation-subagent and are masked like every other request. Run `copilot login` and `copilot update` without zytto.
- All: starting another cloud assistant from inside the session. Claude blocks the common ones. agy, Codex and Copilot are only told not to.

Titles of open windows are hidden when computer use or `hyprctl` lists them, because a title can be a private page. What a window shows is only checked like any other text.

The name of your repository stays visible, also when it holds the name of a client. To hide it, pick it in a review window or with `zytto scan`. Account names are masked in links to a profile, and where they match an email address seen in the session. Elsewhere they can stay visible: pick them in the same way.

Placeholders can still appear in Claude's visible thinking, in commands that would send data over the network, and in place of secrets in shell commands.

## Inspect requests

Run `zytto watch` in one terminal and `zytto claude --zytto-log` or `zytto agy --zytto-log` (or `codex`) in another. The watcher shows complete logged model JSON, including repeated history. Green marks known placeholders, red marks secrets, purple marks examples or unknown tags and cyan marks attachment notices. Outgoing means attempted. HTTP status indicates a response. Headers, query strings, account bodies and traffic outside the proxy are excluded. Reply previews are partial.

Each session with `--zytto-log` first deletes the logs of earlier sessions that have ended. Copy a log elsewhere if you want to keep it. The newest session is replayed by default. Use `--history` for all that are still there. **`zytto watch --clear` deletes the logs of all sessions**, including active ones, and the short diagnostic logs, which are otherwise kept. The logs of 0.3.0b5 and older also stay until you do this. Request and reply logs are plaintext. Avoid logging sensitive sessions.

### Look for what got through

`zytto check` reads the log of your last session with `--zytto-log` and asks the same AI which real values it saw. It works with Claude Code and Codex CLI.

- **The AI gets the anonymized text that it was already sent**, from requests that reached it. It uses the account you are signed in with now, so don't change the account in between. All tools and MCP servers are off. As in every session, the client adds its own instructions, such as your CLAUDE.md, anonymized.
- **Only what really stands in the log** is shown to you. Not checked are the descriptions of tools and names of fields.
- **You decide.** Tick the private values: they are hidden from the next session on. Values that you don't tick are not remembered.
- **You get a report** with invented values of the same shape. Read it, then post it if you want. Zytto never posts it.
- It counts as one to five questions in your account. Of a long session only about 300,000 characters are read, the newest first, and it says so.
- The AI can miss something too. An empty list is no proof that nothing got through.

The proxy connects directly to the provider. HTTP proxy variables are ignored and custom gateways are refused.

During agy sessions the proxy variables block direct web access, so most commands that need the network fail, and so do [MCP servers](#mcp-servers) on your computer that need it. This is not a firewall: a program that ignores these variables can still connect. Servers started with npx or uvx can delay the first request by a minute. In Codex sessions only Codex itself is cut off like this. Its commands keep your network, but one that uses the network gets no real values.

Codex starts with long instructions. Checking them can take up to half a minute in the first session. After that they come from the cache.

While a review window or a PDF is open, its text is in a private temporary file. Linux keeps it in memory if `/dev/shm` exists. Otherwise, and on macOS and Windows, it is on disk until the window closes or the file is read.

On Windows the PowerShell tool is checked like Bash. If a command is too intricate to insert a value safely, the placeholder stays in it. If npm installed Claude Code or Codex, the launcher starts its claude.exe or codex.exe directly.

Shell commands receive real non-secret values unless they look like network use. Those get only user names, which paths need, and the names of cloud projects and security reports (`REF_`), which commands such as `gcloud` need. That check knows common tools only, so read commands before you approve them.

State lives in `zytto/state` in the data folder. Models live beside it in `zytto/models`. The SQLite cache stores keyed hashes and span metadata. Saved choices are encrypted on write. Anyone with both `known.json` and the adjacent `key` can read them. Keep both when moving an installation.

## How much it catches

`bench/published` holds the results of every version, with [a list of what got through](bench/published/leaks.md). "Asked" adds what the review window offers to hide, so it needs your yes.

<!-- results -->
Version 0.3.0b52, 2026-12-30, [measured by GitHub](https://github.com/webinadvance/zytto/actions/runs/52822831000), on invented people only.

**Working sessions**: 336 requests of Claude Code and agy with prompts, CSV, logs, SQL, `.env`, diffs and mails. 2,006 private values:

| Kind | Values | By itself | Asked | Got through |
|---|---|---|---|---|
| Companies | 144 | 99.3% | 99.3% | 1 |
| Addresses | 153 | 99.3% | 99.3% | 1 |
| Names | 669 | 100% | 100% | 0 |
| Emails | 244 | 100% | 100% | 0 |
| Phones | 221 | 100% | 100% | 0 |
| Birth dates | 76 | 100% | 100% | 0 |
| Other ID numbers | 37 | 100% | 100% | 0 |
| Cards | 51 | 100% | 100% | 0 |
| Passwords and keys | 128 | 100% | 100% | 0 |
| User names | 100 | 100% | 100% | 0 |
| IBANs | 93 | 100% | 100% | 0 |
| Italian tax codes | 12 | 100% | 100% | 0 |
| VAT numbers | 55 | 100% | 100% | 0 |
| Links to private sites | 21 | 100% | 100% | 0 |
| IP addresses | 2 | 100% | 100% | 0 |
| **All** | **2,006** | **99.9%** | **99.9%** | **2** |

**Documents written by others**: 400 from public test sets. This is the better guide to what your own documents would give.

| Documents | Values | By itself | Asked |
|---|---|---|---|
| Italian, finance | 430 | 92.7% | 94.6% |
| English, finance | 409 | 97.5% | 97.5% |
| English, mixed | 382 | 99.4% | 99.4% |
| English, with user names | 438 | 99.5% | 99.7% |
| **All** | 1,659 | **97.2%** | **97.8%** |

**Speed** (Linux x86_64, 4 threads, no GPU): a turn waits 386 ms more, 95% of them less than 795 ms. A new file of 10,000 characters takes 6.5 s, a request already seen 1.3 ms.

**False alarms**: 47 in 152 KB of ordinary source code. File paths are hidden on purpose and not counted.

| Version | Sessions, by itself | Sessions, got through | Public documents, by itself | False alarms in code |
|---|---|---|---|---|
| 0.3.0b52 | 99.9% | 2 of 2,006 | 97.2% | 47 |
| 0.3.0b50 | 99.9% | 2 of 2,006 | 97.2% | 47 |
| 0.3.0b48 | 99.9% | 2 of 2,006 | 97.2% | 44 |
| 0.3.0b28 | 99.8% | 4 of 2,015 | 97.1% | 44 |
| 0.3.0b27 | 99.7% | 5 of 2,015 | 97.0% | 47 |
| 0.3.0b24 | 99.7% | 5 of 2,015 | 97.0% | 47 |

From 0.3.0b24 on, the public documents include 100 more with user names, which are harder to find. Earlier results had only 18 user names.

Public documents, by kind and by part:

| Kind | Values | Rizzo | GLiNER2 | Rules | All | Asked |
|---|---|---|---|---|---|---|
| Names | 485 | 83.7% | 85.1% | 18.7% | 95.2% | 96.2% |
| Companies | 372 | 34.9% | 73.3% | 20.9% | 95.6% | 96.5% |
| Addresses | 188 | 87.7% | 90.9% | 30.8% | 98.4% | 98.4% |
| Phones and emails | 251 | 97.2% | 33.0% | 80.4% | 100% | 100% |
| Birth dates | 39 | 0.0% | 100% | 41.0% | 100% | 100% |
| Bank data | 59 | 81.3% | 96.6% | 18.6% | 100% | 100% |
| User names | 161 | 34.7% | 31.0% | 38.5% | 99.3% | 100% |
| Documents | 25 | 76.0% | 68.0% | 56.0% | 96.0% | 96.0% |
| Passwords and keys | 79 | 6.3% | 78.4% | 59.4% | 98.7% | 98.7% |
| **Total** | 1659 | 64.6% | 70.2% | 34.9% | 97.2% | 97.8% |

Working sessions, by what was sent, the worst first:

| Sent | Values | By itself | Asked | Got through |
|---|---|---|---|---|
| `invoice` | 84 | 97.6% | 97.6% | 2 |
| `chat_it` | 231 | 100% | 100% | 0 |
| `escaped_json` | 126 | 100% | 100% | 0 |
| `medical` | 36 | 100% | 100% | 0 |
| `ticket` | 78 | 100% | 100% | 0 |
| `meeting_notes` | 20 | 100% | 100% | 0 |
| `chat_en` | 202 | 100% | 100% | 0 |
| `yaml_config` | 48 | 100% | 100% | 0 |
| `traceback` | 45 | 100% | 100% | 0 |
| `file_list` | 88 | 100% | 100% | 0 |
| `git_diff` | 56 | 100% | 100% | 0 |
| `json_api` | 81 | 100% | 100% | 0 |
| `newsletter` | 49 | 100% | 100% | 0 |
| `env_file` | 49 | 100% | 100% | 0 |
| `mail_thread` | 98 | 100% | 100% | 0 |
| `csv_file` | 280 | 100% | 100% | 0 |
| `html_page` | 45 | 100% | 100% | 0 |
| `whatsapp` | 56 | 100% | 100% | 0 |
| `psql_table` | 64 | 100% | 100% | 0 |
| `grep_output` | 88 | 100% | 100% | 0 |
| `sql_dump` | 120 | 100% | 100% | 0 |
| `app_log` | 14 | 100% | 100% | 0 |
| `code_fixture` | 48 | 100% | 100% | 0 |
<!-- /results -->

Rizzo and GLiNER2 are the two models, each alone. "All" is everything together without questions. "Asked" adds the values that the review window offers to hide, as if you accepted all of them.

A value counts as caught only if every letter and digit of it is hidden. Dates, times, amounts, places on their own and internal customer numbers can stay visible on purpose, so they do not count. An address counts up to its first comma, a name without its title. Templates such as `[Recipient Name]` and stand-ins such as John Doe are left out.

**Sessions** are whole conversations that `bench/sessions.py` invents: 20 kinds of files and command output, and prompts typed in a hurry, about people from six countries. They are closer to daily work, but the same people wrote them and the tool, so the numbers are higher. Up to 0.3.0b15 every run invented other people, so a few values more or less between those versions say nothing. Since then they are always the same.

**Public documents** were not written for this tool: 100 with private data, picked by a fixed shuffle, from each test set of [Gretel finance](https://huggingface.co/datasets/gretelai/synthetic_pii_finance_multilingual) (Italian and English) and [NVIDIA Nemotron-PII](https://huggingface.co/datasets/nvidia/Nemotron-PII). All of it is synthetic. Some of what counts as missed there is a role such as "Il Licenziante".

A request that Zytto refuses to send is left out of the sessions and counts as hidden in the public documents. Your documents can give other results.

To repeat everything (about 10 minutes, 160 MB to download the first time):

```sh
uv sync --locked --python 3.12 --group bench
uv run zytto setup --models
uv run --group bench python -m bench.report --print
```

GitHub does this for every release, together with `bench.code --normal --write`, and opens a pull request with the new numbers for the README, this guide, the menu and `bench/published`. Nobody writes them by hand. The same version gives the same numbers, except for speed. When you improve the detection, look at other people and documents than the published ones: `uv run --group bench python -m bench.sessions --seed 1 --json leaks.json`.

## Mail

`zytto mail` asks for your address, finds the mail server, asks for a password and lets you tick which clients get your mail. Run it again to change anything. With no client ticked it deletes the password.

- **App password.** Gmail, iCloud and Yahoo want one instead of your normal password, and it needs two-step verification. Zytto opens the page. Some work accounts and Google's Advanced Protection do not allow it. Outlook.com, Hotmail and Microsoft 365 do not work: Microsoft takes no passwords from mail programs.
- **Only for reading.** The AI can search mail and read it as text, with PDFs, scans, pictures and text files that are attached. Their text is taken out on your computer, and the file itself is not sent. It cannot send, delete or mark anything. That limit is in Zytto: the app password itself could do more, so remove it at your provider if you stop using it.
- **Links are cut** to their site, such as `https://example.com/...`. A link in a mail can sign somebody in or set a new password. Open it in your mail program.
- **Only in sessions of Zytto.** If you start `claude`, `agy` or `codex` alone, the server shows its tools but refuses to read, because nothing would mask your mail. This keeps you from mistakes. It does not stop a program that wants to get around it.
- **What is searched.** All mail if the provider has such a folder, as Gmail does. Otherwise only the inbox.
- **Where the password is.** In Zytto's folder on your computer, encrypted, with its key beside it. Whoever can use your account on this computer can read it. `zytto clear` deletes it.
- **What goes out.** To find the mail server, the part of your address after the @ is sent to Thunderbird's public list. Everything else goes only to your mail server.
- Whole sessions are tested in Claude Code and Codex with an invented mail server. For agy only the parts are.

## MCP servers

`zytto mcp` lists the MCP servers of Claude Code, agy and Codex for this folder. A new one is off until you tick it: every session starts with this list, your last choice is already ticked, and new servers are named above it. Tick the ones you trust and press Enter. Esc changes nothing. Scripts are not asked, so run `zytto mcp` before them. After the update from beta 43 or older all are off until you tick them.

- **What a server answers is always masked** before the AI gets it. There is no setting to turn that off.
- **A server receives** the real values that it returned itself, and the names, companies, emails, phones and user names that **you type** in a prompt. For everything else it gets stand-ins such as `PERSON_1a2b3c4d`.
- **"You type" means your own words.** Clients also put project notes, attached files and summaries into your message. Names in there are not passed on, because whoever wrote the file could otherwise have them looked up or sent somewhere. Text that you paste counts as typed. Passwords, keys and bank data never go to a server that did not return them itself.
- **It really gets these values.** If it is online they leave your computer, as they would without Zytto. Leave it unticked if you don't want that.
- **Sending and deleting** is up to your client, which asks before it uses a tool of a server unless you told it not to.
- Your choice belongs to one server at one address, in all clients. If the address or the command changes, it is a new server and off until you tick it. If two servers share a name and one is off, neither works, because a call does not say which one is meant. A choice counts from the next session.
- agy starts all its servers. A call to one that is off goes nowhere.
- agy and Codex are cut off from the internet in a session. They still reach the online servers that are on, but never the AI provider itself. If one says that your sign-in has expired, sign in again outside Zytto, such as with `codex mcp login`. In agy, a server that runs on your computer and needs the internet itself still fails. Whole sessions with MCP servers are tested in Claude Code and Codex. For agy only the parts are, so tell us if a server does not work there.
- **Connectors added on claude.ai are off.** They run at Anthropic, which would read everything before it is masked. The same service usually works if you add its own server to the client.

## Typing into windows

`--zytto-type` enables restoration of non-secret values for supported computer-use typing calls on Hyprland. A matching open window enables typing automatically without a separate confirmation.

## Develop and verify

A request goes through these parts, and all but the first two are the same for every client:

| Part | What it does |
|---|---|
| `zytto/adapters/` | One file for each client: how it starts, which addresses it may call, how it names its tools |
| `zytto/formats/` | One file for each message format: which fields hold text and how replies stream |
| `collect.py` | Gathers the texts of a request and masks them together |
| `engine.py` | Finds values with `rules.py` and the models in `detectors.py`, and swaps them for placeholders. `policy.py` says which findings to believe |
| `zytto/patterns/` | Text files with everything specific that the fixed rules know: [how they work](zytto/patterns/README.md). `rules.py`, `fields.py` (tables) and `records.py` (`{name: …, phone: …}`) have only the general ways to use it |
| `check.py` | Looks at the finished request once more, without trusting any of the above |
| `mail.py` | `zytto mail`, and the MCP server that reads the mail |
| `servers.py`, `typed.py` | Which MCP servers there are, which are on, and which words the user typed |
| `proxy.py` | The only part that sends anything |
| `restore.py`, `tools.py` | Put the real values back into replies and tool calls, and decide which tool may get them |
| `zytto/code/` | The experiment `--zytto-code`. The rest of the program works without it: [how to remove it](zytto/code/README.md) |

`tests/test_connectors.py` runs the same cases through all clients and fails if they mask, ask or restore differently. [Contributing](CONTRIBUTING.md#add-a-client) explains how to add a client or a provider.

```sh
git clone https://github.com/webinadvance/zytto.git
cd zytto
uv sync --locked --python 3.12
uv run zytto setup --ocr-only          # enough for the unit tests
uv run python -m unittest discover
uv run zytto setup --models            # the two models, for the benchmarks
uv run python -m bench.requests
uv run --group bench python -m bench.compare  # nothing slower or worse than origin/main. GitHub releases nothing that fails it
uv run --group bench python -m bench.code --normal  # --zytto-code next to the normal mode
uv run python -m bench.run --extended
uv run python -m bench.offline
uv run python -m bench.mcp
```

The unit tests also need Poppler and Tesseract, which `zytto setup --documents` can install.

`bench.offline` runs the installed Claude Code (`claude`), Antigravity CLI (`agy`, `agy-key`) or Codex CLI (`codex`, `codex-key`) against an invented provider on your computer, without an account or cost. Add `--review` to include the review windows. `bench.mcp` does the same with invented MCP servers and shows what each of them really received. With `ZYTTO_TEST_WINDOW=1` the unit suite also opens the real review window and types into it, which needs sudo on Linux and macOS. CI runs the unit suite on all systems. The Models workflow runs the real models, `bench.offline` and `bench.report` for releases and on request.

Every push to `main` that passes the tests on Linux becomes a release on GitHub and PyPI, so `zytto update` finds it. Pull requests are tested on macOS and Windows too. For a push, start that yourself with `gh workflow run test.yml`. `.github/next_version.py` counts the number up from the last tag. To begin another series, such as 0.4, write its first version in `pyproject.toml`.

The request benchmark checks both adapters locally. It covers 27 original cases and 200 template variations. It checks full reconstruction and reports extra masking, including a known Italian nickname false positive. This is a regression suite, not an estimate of real-world accuracy. The unit tests in CI download only OCR data and fzf. The optional `bench.e2e` harness runs live Claude sessions and may incur costs.

## License and assets

The project code uses the [MIT license](LICENSE). Model files are downloaded separately. See [Rizzo ONNX](https://huggingface.co/SoldaLabs/rizzo-pii-0.3B-onnx), [GLiNER2 PII](https://huggingface.co/fastino/gliner2-privacy-filter-PII-multi), [Tesseract language data](https://github.com/tesseract-ocr/tessdata_best) and [orientation data](https://github.com/tesseract-ocr/tessdata) for upstream terms.
