import test from "node:test";
import assert from "node:assert/strict";
import { mkdtemp, writeFile, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const header = "0061736d01000000";
const binary = {
  // (func (export "add") (param i32 i32) (result i32) local.get 0 local.get 1 i32.add)
  add: header + "01070160027f7f017f030201000707010361646400000a09010700200020016a0b",
  // (import "env" "f" (func)) (export "f" (func 0))
  imported: header + "01040160000002090103656e760166000007050101660000",
  // (func (export "spin") (loop br 0))
  spin: header + "01040160000003020100070801047370696e00000a0901070003400c000b0b",
};
for (const [which, name, args, expected] of [
  ["add","add",["17","25"],42], ["add","missing",[],null],
  ["imported","f",[],null], ["spin","spin",[],null], ["add","add",["NaN"],null],
]) {
  test(which + "/" + name + "/" + args.join(","), async () => {
    const dir = await mkdtemp(join(tmpdir(),"wasm-task-"));
    try {
      const path = join(dir, "module.wasm");
      const bytes = Buffer.from(binary[which], "hex");
      assert.ok(WebAssembly.validate(bytes));
      await writeFile(path, bytes);
      const cli = fileURLToPath(new URL("./cli.mjs", import.meta.url));
      const run = spawnSync(process.execPath,[cli,path,name,...args],{encoding:"utf8",timeout:8000});
      assert.ifError(run.error);
      if (expected === null) {
        assert.notEqual(run.status,0);
        if (which === "spin") assert.match(run.stderr,/budget exhausted/);
      } else {
        assert.equal(run.status,0,run.stderr);
        assert.equal(JSON.parse(run.stdout).value,expected);
      }
    } finally { await rm(dir,{recursive:true,force:true}); }
  });
}

test("reject a named pipe before reading", async () => {
  const dir = await mkdtemp(join(tmpdir(), "wasm-pipe-"));
  try {
    const fifo = join(dir, "input.wasm");
    assert.equal(spawnSync("mkfifo", [fifo]).status, 0);
    const cli = fileURLToPath(new URL("./cli.mjs", import.meta.url));
    const run = spawnSync(process.execPath, [cli, fifo, "add"], {encoding: "utf8", timeout: 3000});
    assert.ifError(run.error);
    assert.equal(run.status, 1);
    assert.match(run.stderr, /invalid module size or type/);
  } finally {
    await rm(dir, {recursive: true, force: true});
  }
});
