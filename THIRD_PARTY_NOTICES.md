# Third-party notices

Tide is under the [Apache License 2.0](LICENSE). These parts of it come from, or closely follow, the work of others.
What Tide downloads when it makes an image or converts a benchmark is not in this repository and stays under its own
licence; the page of each [benchmark](docs/benchmarks/README.md) names its source.

| Here | From | Licence |
| --- | --- | --- |
| `tide/direct/grant.sh` | `seed-tcc.sh` of [Cua](https://github.com/trycua/cua), rewritten | MIT, below |
| `adapters/skydive_arena/plays/` | How the seed makes a world, from [Skydive-Arena](https://github.com/MiG-NJU/MiniSkydive), rewritten in Python | Apache 2.0 |
| `adapters/duplexcua_bench/server.py`, `verdict` | The rules of `_first_pass`, from [DuplexCUA-Bench](docs/benchmarks/duplexcua_bench.md), rewritten | Apache 2.0 |
| `adapters/webgames/adapter.py` | A sentence of [WebGames](docs/benchmarks/webgames.md) | Apache 2.0 |
| `adapters/quickgamebench/adapter.py` | Two sentences of [QuickGameBench](docs/benchmarks/quickgamebench.md) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `adapters/osworld/`, `adapters/osworld2/`, `adapters/os_omni_linux/` | Fixed prompts and the published password of the machines, from [OSWorld](docs/benchmarks/osworld.md) and those that build on it | Apache 2.0 |

## Cua

```text
MIT License

Copyright (c) 2025 Cua AI, Inc.

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
