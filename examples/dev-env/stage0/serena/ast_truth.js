// Ground truth: symbol tree (name paths, line ranges, bodies) from the TypeScript compiler API. Read-only on the copy.
const ts = require("C:/dev/harness-runs/serena-s0/cogic/node_modules/typescript");
const fs = require("fs");
const ROOT = "C:/dev/harness-runs/serena-s0/cogic/";
const files = JSON.parse(process.argv[2]);
const out = {};
function kind(n) {
  if (ts.isFunctionDeclaration(n)) return "function"; if (ts.isClassDeclaration(n)) return "class"; if (ts.isInterfaceDeclaration(n)) return "interface";
  if (ts.isTypeAliasDeclaration(n)) return "type"; if (ts.isEnumDeclaration(n)) return "enum"; if (ts.isMethodDeclaration(n)) return "method";
  if (ts.isVariableDeclaration(n)) return "variable"; if (ts.isPropertyDeclaration(n)) return "property"; if (ts.isConstructorDeclaration(n)) return "constructor";
  return null;
}
for (const rel of files) {
  const text = fs.readFileSync(ROOT + rel, "utf8");
  const sf = ts.createSourceFile(rel, text, ts.ScriptTarget.Latest, true, rel.endsWith("x") ? ts.ScriptKind.TSX : ts.ScriptKind.TS);
  const syms = [];
  function name(n) { return n.name ? n.name.getText(sf) : (ts.isConstructorDeclaration(n) ? "constructor" : null); }
  function visit(node, path) {
    const k = kind(node); let next = path;
    if (k) {
      const nm = name(node);
      if (nm) {
        const full = path ? path + "/" + nm : nm;
        const start = node.getStart(sf), end = node.getEnd();
        const s = sf.getLineAndCharacterOfPosition(start).line + 1, e = sf.getLineAndCharacterOfPosition(end).line + 1;
        // for variable declarations the LSP/Serena range covers the declaration statement; keep the declaration range
        syms.push({ path: full, kind: k, s, e, bytes: Buffer.byteLength(text.slice(start, end)), init: (k === "variable" && node.initializer) ? ts.SyntaxKind[node.initializer.kind] : null });
        next = full;
      }
    }
    ts.forEachChild(node, c => visit(c, next));
  }
  visit(sf, "");
  out[rel] = { bytes: Buffer.byteLength(text), lines: text.split("\n").length, symbols: syms };
}
fs.writeFileSync(process.argv[3], JSON.stringify(out));
