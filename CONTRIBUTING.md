# Contributing

Bug reports, missed values, documentation fixes and code are all welcome. For a larger change, open an issue first, so that nobody works for nothing.

## Never share real data

Use **invented examples only**, in issues, commits, tests and pull requests. Never include a real prompt, email, document, account name, key or session log. Zytto's own logs (`--zytto-log`) can hold private data that it failed to mask, so don't attach them.

If you find a way for private data to leave the computer that others could abuse, report it privately as described in the [security policy](SECURITY.md).

## Set up

You need [Git](https://git-scm.com), [uv](https://docs.astral.sh/uv/), and Poppler and Tesseract for the PDF and image tests.

```sh
git clone https://github.com/webinadvance/zytto.git
cd zytto
uv sync --locked --python 3.12
uv run zytto setup --ocr-only
uv run python -m unittest discover
```

This is enough for most changes. It needs no account and doesn't download the two models. `uv run zytto setup --models` also downloads the models (about 1.9 GB), which the benchmarks need.

To use your source as the `zytto` command, in any folder and without a release:

```sh
uv tool install --force --editable . --python 3.12 --torch-backend cpu
```

Every change counts from the next session. Run it again only if the dependencies change. `zytto update` prints the command that brings the release back.

[Develop and verify](GUIDE.md#develop-and-verify) in the guide explains how the code is organized and lists the benchmarks.

## Keep it SOLID

Every file and function has **one job**. Something new is a new file or a new entry in a text file, not another special case in code that already works. The sections below say where each thing goes, and a pull request that puts it elsewhere is asked to move it.

## Add a client

`zytto/adapters/NAME.py` makes `zytto NAME` work. Nothing else in the program has to change.

1. Derive a class from `Adapter` in `zytto/adapters/__init__.py`, which explains every part, and end the file with `ADAPTER = YourClass()`.
2. Set `format` to the message format that the client speaks, and tell it the names of the client's tools: `Anthropic(Notes("..."), Tools({"read": "Read"}))`. A tool you don't name gets no real values. The example is `Other` in `tests/test_formats.py`.
3. In `check`, refuse arguments and settings that would lead around the proxy, such as another provider or a remote session.
4. Add the client to `THROUGH` in `tests/test_connectors.py`. The tests fail until it is there and masks like the others.

## Add a provider

A provider with a message format of its own needs one more file, `zytto/formats/NAME.py`, with a class derived from `Format` in `zytto/formats/__init__.py`. The smallest working example is `Sayings` in `tests/test_adapters.py`.

1. In `mask`, hand every text of a request to a `Collector`. Raise `Blocked` for anything you don't recognize, so that nothing leaves unchecked.
2. In `restore` and `stream`, put the real values back. `split_safe` tells how much of a streamed text can be shown without cutting a placeholder in two.
3. Leave `protocol` empty at first: then the last check looks at everything. Name there only what it must pass over, such as text that the provider has signed.

Adapters and formats can't send anything themselves. The proxy refuses addresses the adapter doesn't name and checks each request again before sending it. That second check knows fixed forms such as emails, the values the user chose and longer secrets, but **not a name in a field the format forgot**, so `mask` matters most.

## Add a rule, a word or a language

What the fixed rules know, such as what a password is called in seven languages, is in text files: [zytto/patterns](zytto/patterns/README.md). A rule goes into the file of its kind, such as `3-identity.toml` for documents.

- **Nothing specific goes into the code.** An exception for one kind of data, such as a Java number that looks like a Spanish DNI, belongs in its pattern, not in an `if` in `rules.py`.
- **The code gets only what no pattern can say**, such as a check digit: a small function in `checksums.py`, and its name in `CHECKS`.
- **General, not special.** A rule covers a whole kind of data, not a single example or one failing test. The two models find most names, companies and addresses without any rule.

The word lists of the experiment `--zytto-code` are in [zytto/code](zytto/code/README.md).

## Before you open a pull request

- Run the unit tests.
- **Bug fixes** come with a test that fails without the fix.
- **Changes to masking** need a test for both directions: what is sent out, and what is restored on the computer. Also run `uv run python -m bench.requests`, and `uv run --group bench python -m bench.report --print`. The published results are not yours to change: GitHub measures them for every release.
- **Changes to streaming** need tests with split and repeated chunks.
- Tests must not need a paid account or a real provider.
- Claude Code, Antigravity CLI, Codex CLI and Copilot CLI must mask, ask and restore in the same way. `tests/test_connectors.py` checks this.
- Update the README or the guide if what the user sees changes.

The PDF and image examples are made by `bench/make_pdfs.py`. Change the script, not the files.

By contributing, you agree that your work is published under the [MIT license](LICENSE).
