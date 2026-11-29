const fs = require('fs');
const {mathjax} = require('mathjax-full/js/mathjax.js');
const {TeX} = require('mathjax-full/js/input/tex.js');
const {SVG} = require('mathjax-full/js/output/svg.js');
const {liteAdaptor} = require('mathjax-full/js/adaptors/liteAdaptor.js');
const {RegisterHTMLHandler} = require('mathjax-full/js/handlers/html.js');
const {AllPackages} = require('mathjax-full/js/input/tex/AllPackages.js');

const adaptor = liteAdaptor();
RegisterHTMLHandler(adaptor);
const tex = new TeX({packages: AllPackages});
const svg = new SVG({fontCache: 'none'});
const doc = mathjax.document('', {InputJax: tex, OutputJax: svg});

const raw = fs.readFileSync(process.argv[2] || 0, 'utf8');
const items = JSON.parse(raw);
const out = items.map((it) => {
  try {
    const node = doc.convert(it.tex, {display: false, em: 16, ex: 8});
    const html = adaptor.outerHTML(node);
    const m = html.match(/<svg[\s\S]*?<\/svg>/);
    return m ? '<span style="vertical-align:middle;">' + m[0] + '</span>' : html;
  } catch (e) {
    return 'ERROR: ' + e.message;
  }
});
if (process.argv[3]) {
  fs.writeFileSync(process.argv[3], JSON.stringify(out), 'utf8');
} else {
  process.stdout.write(JSON.stringify(out));
}
