/**
 * Collects the words a person can see or hear from the page code: text between tags,
 * labels for screen readers, tooltips, and sentences kept in strings. Code words (class
 * names, keys, addresses) are left out by shape. Used by one-voice.test.ts.
 */
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";

import ts from "typescript";

export interface Visible {
  line: number;
  /** Text with every computed part written as {}. */
  text: string;
}

/** Attributes whose value is read by a person. */
const SPOKEN = new Set(["alt", "aria-description", "aria-label", "label", "placeholder", "title"]);
/** Attributes and calls whose strings are never shown. */
const CODE_ATTRIBUTES =
  /^(class|className|id|href|src|style|d|viewBox|type|role|name|for|rel|key|transform)$/;
const CODE_CALLS =
  /^(querySelector|querySelectorAll|closest|matches|matchMedia|addEventListener|removeEventListener|getItem|setItem|removeItem|import|debug|warn|error|info|log)$/;

export function walk(dir: string, keep: (name: string) => boolean): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return walk(path, keep);
    return keep(name) ? [path] : [];
  });
}

const tidy = (text: string): string => text.replace(/\s+/g, " ").trim();

/** A string reads as words for people: a capital first, or words with spaces between. */
export function readsAsWords(text: string): boolean {
  if (!/[A-Za-z]{2}/.test(text)) return false;
  if (/^(https?:|\/|\.|#|--|@media|M\d)/.test(text)) return false;
  if (/[{};]\s*$/.test(text.replace(/\{\}/g, "")) || /var\(|\d(px|rem)\b|=>|^\(.*:.*\)$/.test(text))
    return false;
  return /^[A-Z][a-z]+$/.test(text) || /[A-Za-z,.'’]\s+[a-zA-Z{(\d]/.test(text);
}

function textOf(node: ts.Expression): string {
  if (ts.isStringLiteralLike(node)) return node.text;
  if (ts.isTemplateExpression(node)) {
    return node.head.text + node.templateSpans.map((s) => `{}${s.literal.text}`).join("");
  }
  if (ts.isBinaryExpression(node) && node.operatorToken.kind === ts.SyntaxKind.PlusToken) {
    return textOf(node.left) + textOf(node.right);
  }
  if (ts.isParenthesizedExpression(node)) return textOf(node.expression);
  return "{}";
}

/** JSX text loses line breaks with the spaces around them, as the browser gets it. */
function jsxText(node: ts.JsxText): string {
  return node.text
    .split("\n")
    .map((l, i, all) => (i > 0 ? l.trimStart() : l).replace(i < all.length - 1 ? /\s+$/ : /$^/, ""))
    .filter((l) => l !== "")
    .join(" ")
    .replace(/&nbsp;/g, " ")
    .replace(/&amp;/g, "&");
}

const INLINE = new Set(["a", "abbr", "b", "code", "em", "i", "kbd", "small", "span", "strong"]);

function inline(node: ts.JsxChild): boolean {
  if (ts.isJsxText(node) || ts.isJsxExpression(node)) return true;
  return ts.isJsxElement(node) && INLINE.has(node.openingElement.tagName.getText());
}

function flat(node: ts.JsxChild): string {
  if (ts.isJsxText(node)) return jsxText(node);
  if (ts.isJsxExpression(node)) return node.expression === undefined ? "" : textOf(node.expression);
  return ts.isJsxElement(node) ? node.children.map(flat).join("") : " ";
}

export function visibleText(path: string, source = readFileSync(path, "utf8")): Visible[] {
  const kind = path.endsWith(".ts") ? ts.ScriptKind.TS : ts.ScriptKind.TSX;
  const file = ts.createSourceFile(path, source, ts.ScriptTarget.Latest, true, kind);
  const found: Visible[] = [];
  const add = (node: ts.Node, raw: string): void => {
    const text = tidy(raw);
    if (!/[A-Za-z]{2}/.test(text.replace(/\{\}/g, ""))) return;
    found.push({ line: file.getLineAndCharacterOfPosition(node.getStart()).line + 1, text });
  };
  const visit = (node: ts.Node): void => {
    if (ts.isImportDeclaration(node) || ts.isExportDeclaration(node) || ts.isTypeNode(node)) return;
    if (ts.isJsxAttribute(node)) {
      const name = node.name.getText();
      if (CODE_ATTRIBUTES.test(name)) return;
      const value = node.initializer;
      if (SPOKEN.has(name) && value !== undefined && ts.isStringLiteral(value)) {
        add(node, value.text);
        return;
      }
    }
    if (ts.isCallExpression(node)) {
      const callee = ts.isPropertyAccessExpression(node.expression)
        ? node.expression.name.text
        : node.expression.getText();
      if (CODE_CALLS.test(callee)) return;
    }
    if (ts.isJsxElement(node) || ts.isJsxFragment(node)) {
      const own = node.children.filter(inline);
      if (own.some((c) => ts.isJsxText(c) && c.text.trim() !== "")) {
        add(node, own.map(flat).join(""));
        // Strings inside {…} are still visited, so either arm of a choice is seen.
        const deeper = (n: ts.Node): void => {
          if (ts.isJsxText(n)) return;
          if (ts.isJsxElement(n) && inline(n)) {
            ts.forEachChild(n.openingElement, visit);
            n.children.forEach(deeper);
          } else visit(n);
        };
        if (ts.isJsxElement(node)) visit(node.openingElement);
        node.children.forEach(deeper);
        return;
      }
    }
    if (
      ts.isTemplateExpression(node) ||
      ts.isStringLiteralLike(node) ||
      (ts.isBinaryExpression(node) &&
        node.operatorToken.kind === ts.SyntaxKind.PlusToken &&
        /["'`]/.test(node.getText()))
    ) {
      const text = textOf(node);
      if (readsAsWords(tidy(text))) add(node, text);
      if (ts.isStringLiteralLike(node)) return;
      if (ts.isBinaryExpression(node)) {
        const parts = (n: ts.Expression): void => {
          if (ts.isBinaryExpression(n) && n.operatorToken.kind === ts.SyntaxKind.PlusToken) {
            parts(n.left);
            parts(n.right);
          } else if (!ts.isStringLiteralLike(n) && !ts.isTemplateExpression(n)) visit(n);
          else if (ts.isTemplateExpression(n))
            n.templateSpans.forEach((s) => {
              visit(s.expression);
            });
        };
        parts(node);
        return;
      }
    }
    ts.forEachChild(node, visit);
  };
  visit(file);
  return found;
}
