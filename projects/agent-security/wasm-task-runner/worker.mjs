// No JavaScript host functions, memory, tables or WASI descriptors are imported.
const chunks = [];
let length = 0;
for await (const chunk of process.stdin) {
  length += chunk.length;
  if (length > 1024 * 1024) process.exit(2);
  chunks.push(chunk);
}
try {
  const module = new WebAssembly.Module(Buffer.concat(chunks));
  if (WebAssembly.Module.imports(module).length !== 0) process.exit(2);
  const instance = new WebAssembly.Instance(module, {});
  const [name, args] = process.argv.slice(2);
  if (!Object.hasOwn(instance.exports, name) || typeof instance.exports[name] !== "function") process.exit(2);
  const values = JSON.parse(args);
  if (instance.exports[name].length !== values.length) process.exit(2);
  const result = instance.exports[name](...values);
  if (typeof result === "number" && Number.isFinite(result)) {
    process.stdout.write(JSON.stringify({value: result}));
  } else if (typeof result === "bigint") {
    process.stdout.write(JSON.stringify({value: result.toString(), type: "i64"}));
  } else {
    process.exit(2);
  }
} catch {
  process.exit(2);
}
