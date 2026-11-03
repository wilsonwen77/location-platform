import js from "@eslint/js";
import tseslint from "typescript-eslint";

export default [
  {
    ignores: [
      "**/node_modules/**", "**/dist/**", "**/__pycache__/**",
      "qf/evidence/**", "**/backups*/**", "**/generated/**",
      "data/**",
    ],
  },
  js.configs.recommended,
  ...tseslint.configs.recommended,
  {
    files: ["**/*.mjs"],
    languageOptions: {
      globals: {
        process: "readonly", console: "readonly", URL: "readonly",
        Buffer: "readonly", fetch: "readonly", AbortSignal: "readonly",
      },
    },
  },
  {
    // 中文 JSX 經常用全形空格（U+3000）作排版；no-irregular-whitespace 預設擋 → 允許 JSX text 與 string。
    files: ["**/*.tsx", "**/*.jsx"],
    rules: {
      "no-irregular-whitespace": ["error", {
        skipStrings: true, skipTemplates: true, skipComments: true,
        skipRegExps: true, skipJSXText: true,
      }],
    },
  },
  { files: ["tests/contract/**/*.mjs"], rules: { "no-regex-spaces": "off" } },
  { files: ["scripts/preflight-review.mjs"], rules: { "no-useless-escape": "off" } },
];
