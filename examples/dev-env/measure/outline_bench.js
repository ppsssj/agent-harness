const ts = require("C:/dev/Cogic/node_modules/typescript");
const fs = require("fs");
const files = ["webview-ui/src/components/CanvasPane.tsx","webview-ui/src/webgl/scene.ts","webview-ui/src/App.tsx","src/analyzer/analyze.ts","webview-ui/src/components/Inspector.tsx","src/panel/CodeGraphPanel.ts","src/shared/obstacleRoute.ts"];
const kindOf = (n) => ts.isFunctionDeclaration(n) ? "function" : ts.isClassDeclaration(n) ? "class" : ts.isInterfaceDeclaration(n) ? "interface" : ts.isTypeAliasDeclaration(n) ? "type" : ts.isEnumDeclaration(n) ? "enum" : ts.isMethodDeclaration(n) ? "method" : ts.isVariableStatement(n) ? "const" : null;
function nameOf(n) {
  if (ts.isVariableStatement(n)) return n.declarationList.declarations.map(d => d.name.getText()).join(",");
  return n.name ? n.name.getText() : "(anon)";
}
for (const rel of files) {
  const full = "C:/dev/Cogic/" + rel; const text = fs.readFileSync(full, "utf8");
  const sf = ts.createSourceFile(full, text, ts.ScriptTarget.Latest, true, rel.endsWith("x") ? ts.ScriptKind.TSX : ts.ScriptKind.TS);
  const syms = [];   // {depth,name,kind,bytes,startLine,endLine}
  function visit(node, depth) {
    const k = kindOf(node);
    let next = depth;
    if (k && (depth <= 1 || ts.isFunctionDeclaration(node) || ts.isVariableStatement(node) || ts.isMethodDeclaration(node))) {
      const b = Buffer.byteLength(text.slice(node.getStart(sf), node.getEnd()));
      if (b >= 300 || depth === 0) {
        const s = sf.getLineAndCharacterOfPosition(node.getStart(sf)).line + 1, e = sf.getLineAndCharacterOfPosition(node.getEnd()).line + 1;
        syms.push({ depth, name: nameOf(node), kind: k, bytes: b, s, e }); next = depth + 1;
      }
    }
    ts.forEachChild(node, c => visit(c, next));
  }
  visit(sf, 0);
  const bytes = Buffer.byteLength(text), lines = text.split("\n").length;
  const top = syms.filter(s => s.depth === 0), deep = syms.filter(s => s.depth >= 1);
  const outline = (arr) => arr.map(s => `${"  ".repeat(s.depth)}${s.kind} ${s.name} [${s.s}-${s.e}]`).join("\n");
  const outTop = Buffer.byteLength(outline(top)), outAll = Buffer.byteLength(outline(syms));
  const maxTop = top.reduce((a, b) => b.bytes > a.bytes ? b : a, { bytes: 0 });
  const maxDeep = deep.reduce((a, b) => b.bytes > a.bytes ? b : a, { bytes: 0 });
  const med = (a) => { const s = a.map(x => x.bytes).sort((x, y) => x - y); return s.length ? s[Math.floor(s.length / 2)] : 0; };
  console.log(`${rel}\n  file ${bytes.toLocaleString()} B (~${Math.round(bytes/4).toLocaleString()} tok), ${lines} lines | top-level symbols ${top.length}, nested(>=300B) ${deep.length}\n  outline(top) ${outTop} B, outline(top+nested) ${outAll} B | median top symbol ${med(top)} B | LARGEST top: ${maxTop.name} ${maxTop.bytes.toLocaleString()} B (${(100*maxTop.bytes/bytes).toFixed(0)}% of file) | largest nested: ${maxDeep.name||"-"} ${(maxDeep.bytes||0).toLocaleString()} B`);
}
