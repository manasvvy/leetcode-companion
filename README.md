# LeetCode Companion

An AI-assisted learning companion for LeetCode. The project explores turning moments in a coding session—running, submitting, receiving a result, or pausing—into opportunities to explain and reflect on a solution rather than simply generate one.

## Current repository state

The `extension/` directory contains a Manifest V3 Chrome extension development scaffold. On LeetCode problem pages it detects editor/session activity and provides the extension UI. The current manifest explicitly describes the scaffold as console-only with **no network calls**; the backend and LLM workflow described in the project concept are not part of this extension scaffold yet.

## Extension layout

- `extension/manifest.json` — Manifest V3 configuration and LeetCode page match rules
- `extension/content.js` — page interaction and session event handling
- `extension/content.css` — injected interface styles
- `extension/page-bridge.js` — page/editor integration bridge
- `extension/question-bank.js` — question and pattern data

## Install locally in Chrome

1. Clone this repository.
2. Open `chrome://extensions` in Chrome and enable **Developer mode**.
3. Choose **Load unpacked** and select the `extension/` directory.
4. Open a LeetCode problem page and inspect the browser console for development logs.

This is a local development scaffold, not a published Chrome Web Store extension. Review browser permissions and code before installing.

## Learning concept

The intended experience uses meaningful solving events as prompts:

- **Run:** explain why the current approach should work
- **Submit:** briefly defend the solution
- **Wrong Answer:** revisit assumptions and edge cases
- **Accepted:** reflect on complexity or explore a follow-up
- **Idle:** record a session signal without interrupting the user

The goal is to help users explain their own reasoning, not to provide another answer generator.

## Technology

Chrome Extension · Manifest V3 · JavaScript · CSS

## License

No license is specified. Contact the repository owner before reuse or redistribution.
