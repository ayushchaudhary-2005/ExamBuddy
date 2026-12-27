import { spawnSync } from "node:child_process"
import { existsSync } from "node:fs"
import path from "node:path"
import { fileURLToPath } from "node:url"
import "dotenv/config"

const serverDirectory = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..")
const windowsPython = path.join(serverDirectory, ".venv", "Scripts", "python.exe")
const unixPython = path.join(serverDirectory, ".venv", "bin", "python")
const python = existsSync(windowsPython)
    ? windowsPython
    : existsSync(unixPython)
        ? unixPython
        : process.platform === "win32" ? "python" : "python3"

const result = spawnSync(
    python,
    [path.join(serverDirectory, "pyq_ingestion", "ingest_pyqs.py"), ...process.argv.slice(2)],
    { cwd: serverDirectory, env: process.env, stdio: "inherit" }
)

if (result.error) {
    console.error(`PYQ ingestion failed to start: ${result.error.message}`)
    process.exitCode = 1
} else {
    process.exitCode = result.status ?? 1
}
