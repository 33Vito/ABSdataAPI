// Syntax only: Microsoft parser is not an M evaluation engine.
const fs = require("node:fs");
const path = require("node:path");
const parserDirectory = process.argv[2];
if (!parserDirectory) {
  throw new Error("Pass the external npm prefix containing node_modules");
}
const parser = require(path.resolve(parserDirectory, "node_modules/@microsoft/powerquery-parser"));
(async () => {
  const files = fs.readdirSync(__dirname).filter((name) => name.endsWith(".pq"));
  for (const name of files) {
    const result = await parser.TaskUtils.tryLexParse(parser.DefaultSettings, fs.readFileSync(path.join(__dirname, name), "utf8"));
    if (result.stage !== "Parse" || result.resultKind !== "Ok") {
      console.error(name, result.error);
      process.exitCode = 1;
    } else {
      console.log(`${name}: Parse Ok (syntax only; M execution unverified)`);
    }
  }
})().catch((error) => { console.error(error); process.exitCode = 1; });
