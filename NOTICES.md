# Design references and dependencies

This independent Windows implementation grew from experiments with local Codex usage monitors. Thanks to the projects that informed it.

- [Agy Powertools](https://github.com/WhiteBr1ck/agy-powertools) inspired the composer halo, speed and cache chart.
- [Codex Context Monitor](https://github.com/Cand1ePower/codex-context-monitor) informed the approach to tracking local conversations and estimating token usage.
- [Codex Statusbar](https://github.com/dongyue-19/codex-statusbar) documents how to locate the composer through Windows UI Automation.
- [Codex Monitor](https://github.com/KevinKE93/Codex-Monitor) provided a useful example of packaging a Codex skill.
- [Codex Powertools Flowing](https://github.com/BlinkYsy/codex-powertools-flowing) is a related implementation of a quota halo.

The MIT license applies to the source published here. [Qt for Python](https://doc.qt.io/qtforpython-6/licenses.html) and its components have separate license terms. The installer downloads PySide6 Essentials and Shiboken into a local environment. This repository does not bundle Qt binaries, a Python interpreter, Codex assets, or any of the projects above.

The numeric rates in `rates.json` are a point-in-time transcription of [OpenAI API pricing](https://developers.openai.com/api/docs/pricing). Prices can change. Codex and ChatGPT are names of OpenAI products.
