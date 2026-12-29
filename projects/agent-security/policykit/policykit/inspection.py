"""Offline checks for repository capabilities, artifacts, telemetry and proposed outputs."""
import hashlib
import json
import re
import shlex
import sqlite3
from pathlib import Path
from urllib.parse import urlsplit


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def issues(manifest):
    """Inspect an MCP tools/list result against a narrow, flat argument contract."""
    tools = manifest["tools"]
    if not isinstance(tools, list) or not tools:
        raise ValueError("expected a nonempty tools list")
    seen = set()
    result = []
    for tool in tools:
        name = tool["name"]
        if not isinstance(name, str):
            raise ValueError("invalid tool name")
        schema = tool.get("inputSchema", {})
        codes = []
        if not re.fullmatch(r"[a-zA-Z][\w.-]{0,63}", name) or name in seen:
            codes.append("invalid_or_duplicate_name")
        seen.add(name)
        if schema.get("type") != "object" or schema.get("additionalProperties") is not False:
            codes.append("open_argument_surface")
        if set(schema) - {"type", "properties", "additionalProperties", "required"}:
            codes.append("unbounded_schema")
        props = schema.get("properties", {})
        required = schema.get("required", [])
        if not isinstance(props, dict) or not isinstance(required, list):
            raise ValueError("invalid argument schema")
        if any(not isinstance(field, str) or field not in props for field in required):
            codes.append("undeclared_required_argument")
        for prop, spec in props.items():
            if isinstance(spec, dict) and set(spec) - {"type", "enum", "maxLength", "minLength", "minimum", "maximum"}:
                codes.append("unsupported_keyword:" + prop)
            if not isinstance(spec, dict) or spec.get("type") not in ("string", "integer", "boolean", "number"):
                codes.append("unsupported_shape:" + prop)
            elif spec["type"] == "string" and not spec.get("enum") and not (
                    type(spec.get("maxLength")) is int and 0 < spec["maxLength"] <= 65536):
                codes.append("unbounded_string:" + prop)
        if "*" in tool.get("scopes", []):
            codes.append("wildcard_scope")
        for code in codes:
            result.append({"tool": name, "rule": code})
    return result


def artifact_check(root, lock):
    root = Path(root).resolve(strict=True)
    entries = lock["artifacts"]
    if not isinstance(entries, dict) or not entries:
        raise ValueError("expected nonempty artifacts map")
    findings = []
    for rel, digest in sorted(entries.items()):
        path = Path(rel)
        if path.is_absolute() or ".." in path.parts or not re.fullmatch("[0-9a-f]{64}", digest):
            raise ValueError("invalid lock entry")
        target = root / path
        if not target.resolve().is_relative_to(root) or not target.is_file():
            findings.append({"artifact": rel, "rule": "missing_or_outside_root"})
            continue
        with target.open("rb") as stream:
            actual = hashlib.file_digest(stream, "sha256").hexdigest()
        if actual != digest:
            findings.append({"artifact": rel, "rule": "digest_mismatch"})
    return findings


def endpoint(event, config):
    # The input contract is an application/proxy log event, never a raw packet.
    url = urlsplit(event["url"])
    if url.scheme != "https" or not url.hostname or url.username or url.password:
        raise ValueError("expected HTTPS endpoint without user information")
    host = url.hostname.lower().rstrip(".")
    authority = host if url.port in (None, 443) else f"{host}:{url.port}"
    model = event.get("model")
    if model is not None and not isinstance(model, str):
        raise ValueError("invalid model")
    providers = config["approved"]
    catalog = config["known_ai_hosts"]
    if authority in providers:
        status = "approved" if model in providers[authority] else "unapproved_model"
    elif host in catalog or model:
        status = "unapproved_endpoint"
    else:
        status = "unclassified"
    return {"host": authority, "model": model, "decision": status}


def verify_sql(database, statement):
    """Ask SQLite to compile one SELECT under a restrictive authorizer. Never step the query."""
    if not re.match(r"\s*(select|with)\b", statement, re.I) or len(statement.encode()) > 32768:
        return False
    uri = Path(database).resolve(strict=True).as_uri() + "?mode=ro"
    db = sqlite3.connect(uri, uri=True)
    try:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        db.setlimit(sqlite3.SQLITE_LIMIT_EXPR_DEPTH, 100)
        db.setlimit(sqlite3.SQLITE_LIMIT_COMPOUND_SELECT, 8)

        def authorize(action, arg1, arg2, schema, source):
            safe_read = (action == sqlite3.SQLITE_READ and schema == "main"
                         and not (arg1 or "").lower().startswith("sqlite_") and source is None)
            safe_fn = action == sqlite3.SQLITE_FUNCTION and arg2 in {
                "count", "sum", "min", "max", "avg", "lower", "upper", "length", "coalesce"}
            if action == sqlite3.SQLITE_SELECT or safe_read or safe_fn:
                return sqlite3.SQLITE_OK
            return sqlite3.SQLITE_DENY
        db.set_authorizer(authorize)
        db.execute("EXPLAIN " + statement)
        return True
    except sqlite3.Error:
        return False
    finally:
        db.close()


def shell_argv(command):
    allowed = {("wc", "-l"), ("wc", "-c"), ("sort",), ("sort", "-u"), ("uniq",), ("uniq", "-c")}
    args = tuple(shlex.split(command))
    if args not in allowed:
        raise ValueError("outside the stdin-only command allowlist")
    return list(args)


def supply(root, lock):
    """Inventory a checked-out bundle without importing, installing or running its code."""
    root = Path(root).resolve(strict=True)
    findings = artifact_check(root, lock)
    tracked = set(lock["artifacts"])
    files = []
    ignore = {".git", ".venv", "__pycache__", "node_modules"}
    from os import walk
    for directory, dirs, names in walk(root, followlinks=False):
        for name in dirs:
            child = Path(directory) / name
            if name not in ignore and child.is_symlink():
                findings.append({"artifact": child.relative_to(
                    root).as_posix(), "rule": "symlinked_directory"})
        dirs[:] = sorted(d for d in dirs if d not in ignore and not (Path(directory)/d).is_symlink())
        for name in sorted(names):
            path = Path(directory) / name
            rel = path.relative_to(root).as_posix()
            ext = path.suffix.lower()
            if not (ext in {".py", ".js", ".mjs", ".cjs", ".sh", ".ps1", ".wasm", ".so", ".dll", ".md", ".json"}
                    or path.stat(follow_symlinks=False).st_mode & 0o111):
                continue
            if rel == "artifacts.lock.json":
                continue
            files.append(rel)
            if path.is_symlink() or not path.is_file():
                findings.append({"artifact": rel, "rule": "indirect_or_special_file"})
                continue
            if rel not in tracked:
                findings.append({"artifact": rel, "rule": "unlocked_artifact"})
            if name in {"mcp.json", ".mcp.json"}:
                config = json.loads(path.read_text())
                for server, spec in config.get("mcpServers", {}).items():
                    def flag(code):
                        findings.append({"artifact": rel, "server": server, "rule": code})
                    if "url" in spec and urlsplit(spec["url"]).scheme != "https":
                        flag("unencrypted_transport")
                    command = Path(spec.get("command", "")).name
                    if command in {"sh", "bash", "powershell", "pwsh", "cmd", "npx", "uvx"}:
                        flag("review_launcher")
                    if any(re.search(r"(secret|password|token|api_key)", k, re.I)
                           and v and not str(v).startswith("${") for k, v in spec.get("env", {}).items()):
                        flag("credential_literal")
    return {"check": "bundle_inventory", "files": sorted(files), "findings": findings}


def otlp_events(export):
    """Extract GenAI client spans from an OTLP/HTTP JSON trace export."""
    for resource in export["resourceSpans"]:
        for scope in resource.get("scopeSpans", []):
            for span in scope.get("spans", []):
                attrs = {}
                for item in span.get("attributes", []):
                    value = item.get("value", {})
                    attrs[item["key"]] = value.get("stringValue", value.get("intValue"))
                if not any(k.startswith("gen_ai.") for k in attrs):
                    continue
                host = attrs.get("server.address")
                if not isinstance(host, str) or not re.fullmatch(r"[a-zA-Z0-9.-]+", host):
                    raise ValueError("GenAI span lacks a valid DNS server.address")
                port = int(attrs.get("server.port") or 443)
                if not 1 <= port <= 65535:
                    raise ValueError("invalid span port")
                yield {"url": f"https://{host}:{port}", "model": attrs.get("gen_ai.request.model")}
