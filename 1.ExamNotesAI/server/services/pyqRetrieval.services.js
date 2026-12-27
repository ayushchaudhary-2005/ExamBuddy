const RETRIEVAL_TIMEOUT_MS = 90_000

const serviceError = (statusCode, message) => {
    const error = new Error(message)
    error.statusCode = statusCode
    return error
}

export const retrievePyqQuestions = async ({
    query,
    classLevel,
    subject,
    topic,
    limit,
    excludeIds = []
}) => {
    const configuredServiceUrl = process.env.PYQ_SERVICE_URL?.trim()
    const isProduction = process.env.NODE_ENV === "production" || process.env.RENDER === "true"
    const serviceUrl = configuredServiceUrl || (isProduction ? "" : "http://127.0.0.1:8100")
    const serviceToken = process.env.PYQ_SERVICE_TOKEN
    if (!serviceUrl) {
        throw serviceError(
            503,
            "PYQ_SERVICE_URL is not configured. Deploy the retrieval service and set its internal URL on the backend."
        )
    }
    if (!serviceToken) {
        throw serviceError(503, "PYQ retrieval service is not configured.")
    }

    let response
    try {
        response = await fetch(`${serviceUrl.replace(/\/+$/, "")}/search`, {
            method: "POST",
            headers: {
                Authorization: `Bearer ${serviceToken}`,
                "Content-Type": "application/json"
            },
            body: JSON.stringify({ query, classLevel, subject, topic, limit, excludeIds }),
            signal: AbortSignal.timeout(RETRIEVAL_TIMEOUT_MS)
        })
    } catch (error) {
        let host = "invalid-url"
        try {
            host = new URL(serviceUrl).host
        } catch {
            // Keep the API response safe and log only that the configured URL is malformed.
        }
        console.error("PYQ retrieval request failed", {
            host,
            reason: error.name === "TimeoutError" ? "timeout" : "connection"
        })
        if (error.name === "TimeoutError") {
            throw serviceError(504, "PYQ search timed out while querying the question database. Please retry.")
        }
        throw serviceError(503, "PYQ retrieval service could not be reached. Check the configured service URL.")
    }

    if (!response.ok) {
        throw serviceError(503, "PYQ database search failed.")
    }

    const result = await response.json().catch(() => {
        throw serviceError(503, "PYQ retrieval service returned an invalid response.")
    })
    if (!Array.isArray(result.questions)) {
        throw serviceError(503, "PYQ retrieval service returned an invalid response.")
    }

    return result.questions.filter((question) =>
        question &&
        (typeof question.id === "string" || typeof question.id === "number") &&
        typeof question.content === "string"
    )
}
