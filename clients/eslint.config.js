import js from "@eslint/js";
import tseslint from "typescript-eslint";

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
        projectService: {
          allowDefaultProject: [
            "eslint.config.js",
            "scripts/*.mjs",
            "tests/e2e/*.mjs",
            "tests/espn-live/*.mjs",
            "tests/sleeper-live/*.mjs",
            "src/dashboard/public/sw.js",
            "src/dashboard/public/boot-guard.js",
            "src/dashboard/public/offline.js",
            "src/dashboard/public/app-mode.js",
          ],
          // The default is 8; the scripts and e2e files above are a few more than that.
          maximumDefaultProjectFileMatchCount_THIS_WILL_SLOW_DOWN_LINTING: 80,
        },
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
      "no-restricted-syntax": [
        "error",
        {
          selector: "JSXAttribute[name.name='dangerouslySetInnerHTML']",
          message: "Render text, never HTML from a string.",
        },
      ],
      eqeqeq: "error",
    },
  },
  {
    // Older iPhones lack these list methods, and the build translates words, not methods.
    files: ["src/**"],
    rules: {
      "no-restricted-properties": [
        "error",
        ...["innerHTML", "outerHTML", "insertAdjacentHTML"].map((property) => ({
          property,
          message: "Render text, never HTML from a string.",
        })),
        ...["toSorted", "toReversed", "toSpliced", "with", "findLast", "findLastIndex"].map(
          (property) => ({ property, message: "iOS 15 has no such method. Use an older one." }),
        ),
      ],
    },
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
      "tests/espn-live/*.mjs",
      "tests/sleeper-live/*.mjs",
      "eslint.config.js",
      "src/dashboard/public/sw.js",
      "src/dashboard/public/boot-guard.js",
      "src/dashboard/public/offline.js",
      "src/dashboard/public/app-mode.js",
    ],
    ...tseslint.configs.disableTypeChecked,
    languageOptions: {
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
      },
    },
  },
);
