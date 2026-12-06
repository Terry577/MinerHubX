# Dashboard localization

The dashboard supports `en` (default), `zh` and `ru`. It does not auto-select a browser language. Users choose a language at sign-in or in the header; the browser saves it in `minerhubx-language`. A valid `?lang=` query overrides that preference, including when local storage is unavailable.

## Message catalog

`server/static/locales.js` maps the original Chinese UI wording to `[English, Russian]`. Chinese uses the source key. `tr(key, values)` in `i18n.js` interpolates positional placeholders such as `{0}` in a single pass. Keep the same placeholder indices in both translations. Spacing at inline markup boundaries is significant.

- Use `tr(...)` for application-owned text in JavaScript templates, buttons, confirmations, errors and accessible labels. Escape translated attribute values with `esc(...)`.
- Static HTML uses `data-i18n` on a text-only element, or `data-i18n-placeholder`, `data-i18n-title`, `data-i18n-aria-label` and `data-i18n-alt` for attributes. Never mark a container with interactive children for `data-i18n` replacement.
- Do not translate user-created rig/profile/device names, addresses, seed words, amounts, command output or logs.
- `localizeApiResponse` only translates known presentation fields. Wallet authorization summaries and cryptographic response objects remain untouched. Translate summary speed labels at display time; never rewrite the signed payload.
- Known parameterized server messages are matched against anchored source patterns. Unknown diagnostics stay verbatim, so a new error remains visible instead of being hidden by a generic fallback.
- Dates and natural sorting use the selected locale. PRL input and wire formats remain decimal-point strings with up to eight fractional digits in every language.

## Switching safely

Switching reloads the page to recreate translated constants and templates consistently. Login cookies remain in place; session storage carries only the active tab. Unsaved inputs/selects trigger a warning. An active wallet authorization blocks switching. Any visible recovery phrase is hidden before navigation. No form values, passwords or wallet material are stored by the language feature.

## Check translations

From the repository root:

```bash
node tests/test_i18n.js
node tests/test_gpu_list.js
node tests/test_windows_agent_ui.js
node tests/test_wallet_ui.js
```

The i18n checks cover catalog/placeholder completeness, English defaults, storage failures, URL preference, formatted server errors, sensitive-data preservation and language-switch guards. Check both themes and a narrow phone viewport when adding longer labels, particularly Russian.

README images are screenshots of the real dashboard populated with local demo data. They contain documentation-range IPs, placeholder pool/wallet values and no production credentials.
