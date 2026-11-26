import { cp, mkdir, writeFile } from "node:fs/promises";
import { compile } from "sass";
import { build } from "esbuild";

const output = "static/build";
await mkdir(output, { recursive: true });
const css = compile("assets/scss/app.scss", {
  loadPaths: ["node_modules"],
  style: "compressed",
  silenceDeprecations: ["import", "global-builtin", "color-functions", "if-function"],
});
await writeFile(output + "/app.css", css.css);
await cp("node_modules/bootstrap/dist/js/bootstrap.bundle.min.js", output + "/bootstrap.bundle.min.js");
await cp(
  "node_modules/@fontsource-variable/source-sans-3/files/source-sans-3-latin-wght-normal.woff2",
  output + "/source-sans-3-latin-wght-normal.woff2",
);
await cp("node_modules/@fontsource-variable/source-sans-3/LICENSE", output + "/font-LICENSE.txt");
await cp("assets/mark.svg", output + "/mark.svg");
await cp("assets/admin.css", output + "/admin.css");
await cp("assets/js/app.js", output + "/app.js");
await build({entryPoints: ["assets/js/trips.js"], outfile: output + "/trips.js", bundle: true, minify: true, format: "iife", target: "es2022"});
console.log("Built local styles, Bootstrap, font and brand assets.");
