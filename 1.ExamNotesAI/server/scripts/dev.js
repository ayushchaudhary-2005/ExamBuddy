import { randomBytes } from "node:crypto"
import { spawn } from "node:child_process"
import { existsSync } from "node:fs"
import path from "node:path"
import { fileURLToPath } from "node:url"
import "dotenv/config"

const serverDirectory = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..")
const isProduction = process.env.NODE_ENV === "production" || process.env.RENDER === "true"
const configuredUrl = process.env.PYQ_SERVICE_URL?.trim()

const isLocalRetrievalUrl = (value) => {
    if (!value) {
        return true
    }

    try {
        const { hostname, port } = new URL(value)
        return ["127.0.0.1", "localhost", "::1"].includes(hostname) &&
            (!port || port === "8100")
    } catch {
        return false
    }
}

const startLocalRetrieval = !isProduction && isLocalRetrievalUrl(configuredUrl)
const localRetrievalUrl = (configuredUrl || "http://127.0.0.1:8100").replace(/\/+$/, "")
const children = new Set()
let shuttingDown = false

const stopChildren = (signal = "SIGTERM") => {
    if (shuttingDown) {
        return
    }
    shuttingDown = true
    for (const child of children) {
        if (!child.killed) {
            child.kill(signal)
        }
    }
}

const startChild = (command, args, label) => {
    const child = spawn(command, args, {
        cwd: serverDirectory,
        env: process.env,
        stdio: "inherit",
        windowsHide: true
    })
    children.add(child)
    child.once("error", (error) => {
        console.error(`${label} failed to start: ${error.message}`)
        process.exitCode = 1
        stopChildren()
    })
    child.once("exit", (code, signal) => {
        children.delete(child)
        if (!shuttingDown) {
            console.error(`${label} stopped${signal ? ` after ${signal}` : ` with exit code ${code}`}.`)
            process.exitCode = code || 1
            stopChildren()
        }
    })
    return child
}

const healthCheck = async (url) => {
    try {
        const response = await fetch(`${url}/health`, {
            signal: AbortSignal.timeout(1500)
        })
        return response.ok
    } catch {
        return false
    }
}

const startDevelopmentServices = async () => {
    if (startLocalRetrieval) {
        const retrievalAlreadyRunning = await healthCheck(localRetrievalUrl)

        if (retrievalAlreadyRunning) {
            console.info("Reusing the PYQ retrieval service already running on 127.0.0.1:8100.")
        } else {
            const windowsPython = path.join(serverDirectory, ".venv", "Scripts", "python.exe")
            const unixPython = path.join(serverDirectory, ".venv", "bin", "python")
            const python = existsSync(windowsPython)
                ? windowsPython
                : existsSync(unixPython)
                    ? unixPython
                    : process.platform === "win32" ? "python" : "python3"

            if (!process.env.PYQ_SERVICE_TOKEN) {
                process.env.PYQ_SERVICE_TOKEN = randomBytes(32).toString("hex")
                console.info("Using a temporary PYQ service token for this local development session.")
            }

            console.info("Starting the local PYQ retrieval service on 127.0.0.1:8100.")
            startChild(python, [
                "-m",
                "uvicorn",
                "pyq_ingestion.retrieval_api:app",
                "--host",
                "127.0.0.1",
                "--port",
                "8100"
            ], "Local PYQ retrieval service")
        }
    } else if (!isProduction && !configuredUrl) {
        console.warn("PYQ_SERVICE_URL is not configured; PYQ retrieval will be unavailable.")
    }

const nodemon = path.join(serverDirectory, "node_modules", "nodemon", "bin", "nodemon.js")
if (!existsSync(nodemon)) {
    console.error("nodemon is not installed. Run npm install in the server directory.")
    process.exitCode = 1
    stopChildren()
    } else {
        startChild(process.execPath, [
            nodemon,
            "--watch",
            ".",
            "--ext",
            "js,mjs,cjs,json",
            "--ignore",
            "pyqs/*",
            "--ignore",
            "pyq_ingestion/*",
            "--ignore",
            "node_modules/*",
            "index.js"
        ], "Express API")
    }
}

process.once("SIGINT", () => stopChildren("SIGINT"))
process.once("SIGTERM", () => stopChildren("SIGTERM"))

await startDevelopmentServices()
