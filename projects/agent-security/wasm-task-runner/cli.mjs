#!/usr/bin/env node
import { constants } from "node:fs";
import { open } from "node:fs/promises";
import { spawn } from "node:child_process";
import { fileURLToPath } from "node:url";

const MAX_BYTES = 1024 * 1024;
const MAX_OUTPUT = 8192;

async function readModule(path) {
  const file = await open(path, constants.O_RDONLY | constants.O_NONBLOCK);
  try {
    const stat = await file.stat();
    if (!stat.isFile() || stat.size < 8 || stat.size > MAX_BYTES) throw Error("invalid module size or type");
    const bytes = Buffer.alloc(stat.size);
    let offset = 0;
    while (offset < bytes.length) {
      const { bytesRead } = await file.read(bytes, offset, bytes.length - offset, null);
      if (!bytesRead) throw Error("file changed during read");
      offset += bytesRead;
    }
    return bytes;
  } finally {
    await file.close();
  }
}

async function main() {
  const [path, name, ...raw] = process.argv.slice(2);
  if (process.platform !== "linux" || !path || !/^[A-Za-z_][A-Za-z_0-9]{0,63}$/.test(name ?? "")) {
    throw Error("usage on Linux: wasm-task-runner module.wasm export_name [numbers...]");
  }
  const numbers = raw.map(Number);
  if (raw.length > 16 || raw.some(s => s.trim() === "") || numbers.some(n => !Number.isFinite(n))) {
    throw Error("expected at most 16 finite numeric arguments");
  }
  const bytes = await readModule(path);
  const worker = fileURLToPath(new URL("./worker.mjs", import.meta.url));
  const child = spawn("/usr/bin/prlimit", [
    "--as=4294967296", "--cpu=2:3", "--nofile=32", "--core=0", "--", process.execPath,
    "--disable-wasm-trap-handler", "--no-wasm-tier-up", "--wasm-max-mem-pages=256",
    "--wasm-max-table-size=2048", "--max-old-space-size=48", worker, name, JSON.stringify(numbers)
  ], {env: {LANG: "C"}, cwd: "/", stdio: ["pipe", "pipe", "ignore"]});
  let count = 0;
  const chunks = [];
  let deadline = false;
  const timer = setTimeout(() => { deadline = true; child.kill("SIGKILL"); }, 2500);
  try {
    child.stdout.on("data", chunk => {
      count += chunk.length;
      if (count <= MAX_OUTPUT) chunks.push(chunk);
      else child.kill("SIGKILL");
    });
    child.stdin.on("error", () => {}); // A rejected module may close the pipe early.
    const exit = new Promise((resolve, reject) => {
      child.once("error", reject);
      child.once("close", (code, signal) => resolve({code, signal}));
    });
    child.stdin.end(bytes);
    const {code, signal} = await exit;
    if (deadline || signal === "SIGXCPU") throw Error("execution budget exhausted");
    if (code !== 0 || count > MAX_OUTPUT) throw Error("worker rejected the module or exceeded a resource limit");
    const result = JSON.parse(Buffer.concat(chunks).toString("utf8"));
    if (!Object.hasOwn(result, "value")) throw Error("invalid worker reply");
    process.stdout.write(JSON.stringify(result) + "\n");
  } finally {
    clearTimeout(timer);
    if (child.exitCode === null && child.signalCode === null) child.kill("SIGKILL");
  }
}

main().catch(error => { console.error(error.message); process.exitCode = 1; });
