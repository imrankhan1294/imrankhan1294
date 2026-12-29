# Wasm Task Runner

Run a function from an existing WebAssembly module with finite numeric inputs. The guest receives zero host imports. The parent ships module bytes to a separate Node process over stdin, watches the deadline and emits one JSON result. A successful numeric result looks like `{"value":42}`. An i64 result uses a decimal string with `"type":"i64"`.

```sh
npm install --global .
wasm-task-runner ./math.wasm add 17 25
npm test
```

Compile your own pure function to a standalone `.wasm` file. Export the function name, omit runtime imports and accept numeric arguments compatible with JavaScript numbers. i64 inputs, WASI programs, file access, network clients, imported memory and host callbacks are outside the interface.

| Boundary | Limit |
| --- | --- |
| Input | Regular module file up to 1 MiB, up to 16 finite arguments |
| Guest linear memory / table | 256 pages (16 MiB) per memory, 2,048 entries per table |
| Worker | Linux address-space limit of 4 GiB, 48 MiB JS old-space setting, 32 open files, disabled core dumps |
| Execution | 2 seconds soft CPU, 3 seconds hard CPU, 2.5 seconds parent wall deadline including compilation |
| Output | 8 KiB pipe limit, one validated scalar result |

Linux, Node 22+ and `/usr/bin/prlimit` are required. The worker starts with a minimal environment and an empty import object. Its guest isolation depends on the V8 Wasm runtime and the host kernel. Engine-level memory settings are per memory/table, while the OS limit bounds the entire address space. Use independent OS tenancy for mutually hostile tenants. The runner's deadline applies per invocation; the calling service owns aggregate concurrency and quotas.
