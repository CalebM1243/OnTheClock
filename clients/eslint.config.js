import js from "@eslint/js";
import tseslint from "typescript-eslint";

const NO_HTML = {
  selector: "JSXAttribute[name.name='dangerouslySetInnerHTML']",
  message: "Render text, never HTML from a string.",
};

// The build doesn't translate methods, and iPhones before iOS 16 lack these: a page that
// calls one stays blank there (#1223). tsconfig's "lib" refuses them too, and `with` on
// arrays, which only types can tell from other `with`s. Tests run in Node and may use them.
const NO_NEW_ARRAY_METHODS = {
  selector:
    "MemberExpression > Identifier.property[name=/^(toSorted|toReversed|toSpliced|findLast|findLastIndex)$/]",
  message:
    "Older iPhones lack this array method. Copy first ([...list].sort()), or filter and take .at(-1).",
};

export default tseslint.config(
  {
    ignores: [
      "dist/",
      "coverage/",
      "node_modules/",
      "src/core/api.gen.ts",
      "src/site/theme-init.js",
    ],
  },
  js.configs.recommended,
  ...tseslint.configs.strictTypeChecked,
  {
    languageOptions: {
      parserOptions: {
        projectService: true,
        tsconfigRootDir: import.meta.dirname,
      },
    },
    rules: {
      // Numbers and booleans in template strings are what the wording code is made of.
      "@typescript-eslint/restrict-template-expressions": [
        "error",
        { allowNumber: true, allowBoolean: true },
      ],
      "@typescript-eslint/no-unused-vars": [
        "error",
        { argsIgnorePattern: "^_", varsIgnorePattern: "^_" },
      ],
      // `void promise` is how a promise that is handled elsewhere is marked here.
      "@typescript-eslint/no-confusing-void-expression": [
        "error",
        { ignoreArrowShorthand: true, ignoreVoidOperator: true },
      ],
      "@typescript-eslint/no-meaningless-void-operator": "off",
      // The server's payloads are checked at the edge, then trusted by type; extra
      // guards on them are deliberate.
      "@typescript-eslint/no-unnecessary-condition": "off",
      // No HTML from strings anywhere: everything a server or a page sends is text.
      "no-restricted-properties": [
        "error",
        { property: "innerHTML", message: "Render text, never HTML from a string." },
        { property: "outerHTML", message: "Render text, never HTML from a string." },
        { property: "insertAdjacentHTML", message: "Render text, never HTML from a string." },
      ],
      "no-restricted-syntax": ["error", NO_HTML],
      eqeqeq: "error",
    },
  },
  {
    files: ["src/**"],
    rules: { "no-restricted-syntax": ["error", NO_HTML, NO_NEW_ARRAY_METHODS] },
  },
  {
    files: ["tests/**"],
    rules: {
      "@typescript-eslint/no-explicit-any": "off",
      "@typescript-eslint/no-unsafe-assignment": "off",
      "@typescript-eslint/no-unsafe-member-access": "off",
      "@typescript-eslint/no-unsafe-call": "off",
      "@typescript-eslint/no-unsafe-return": "off",
      "@typescript-eslint/no-unsafe-argument": "off",
      "@typescript-eslint/no-non-null-assertion": "off",
      "@typescript-eslint/no-dynamic-delete": "off",
      "@typescript-eslint/no-empty-function": "off",
      "@typescript-eslint/no-extraneous-class": "off",
      "@typescript-eslint/unbound-method": "off",
    },
  },
  {
    files: [
      "scripts/**/*.mjs",
      "tests/e2e/*.mjs",
      "tests/e2e/league-screens/*.mjs",
      "tests/espn-live/*.mjs",
      "tests/sleeper-live/*.mjs",
      "eslint.config.js",
      "src/site/page-row-lists.mjs",
      "src/site/league-row-lists.mjs",
      "src/dashboard/public/sw.js",
      "src/dashboard/public/boot-guard.js",
      "src/dashboard/public/offline.js",
      "src/dashboard/public/app-mode.js",
    ],
    ...tseslint.configs.disableTypeChecked,
    languageOptions: {
      parserOptions: { program: null, project: false, projectService: false },
      globals: {
        console: "readonly",
        URL: "readonly",
        process: "readonly",
        Buffer: "readonly",
        setTimeout: "readonly",
        clearTimeout: "readonly",
        document: "readonly",
        history: "readonly",
        self: "readonly",
        Event: "readonly",
        HTMLDetailsElement: "readonly",
        MessageEvent: "readonly",
        WebSocket: "readonly",
      },
    },
  },
);
