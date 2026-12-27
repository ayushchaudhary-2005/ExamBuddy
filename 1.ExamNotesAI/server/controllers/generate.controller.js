import Notes from "../models/notes.model.js"
import UserModel from "../models/user.model.js"
import {
    rankRetrievedQuestions,
    simplifyRetrievedQuestions,
    validateTopicWithGroq
} from "../services/grok.services.js"
import { retrievePyqQuestions } from "../services/pyqRetrieval.services.js"

const CLASS_LEVEL = "Class 12"
const SUBJECTS = new Map([
    ["mathematics", "Mathematics"],
    ["physics", "Physics"],
    ["chemistry", "Chemistry"],
    ["biology", "Biology"]
])
const QUESTION_LIMIT = 25
const LOAD_MORE_LIMIT = 10
const RETRIEVAL_LIMIT = 45
const MORE_RETRIEVAL_LIMIT = 40
const CREDIT_COST = 10

const unavailableMessage =
    "Relevant questions for this topic are currently unavailable in the question database."

const getQuestionText = (content) => {
    const match = content.match(
        /^Source: (.*?) \| Page: (\d+) \| Extracted question: (\d+)\r?\n([\s\S]*)$/
    )

    if (!match) {
        return { text: content }
    }

    return {
        text: match[4],
        source: match[1],
        page: Number(match[2]),
        sourceQuestionNumber: Number(match[3])
    }
}

const normalizeQuestionKey = (content) => {
    const { text } = getQuestionText(typeof content === "string" ? content : "")
    return text.toLocaleLowerCase().replace(/\s+/g, " ").trim()
}

const deduplicateCandidates = (candidates, existingTexts = new Set()) => {
    const seenContent = new Set(existingTexts)
    const uniqueCandidates = []

    for (const candidate of candidates) {
        if (typeof candidate?.content !== "string" || !candidate.content.trim()) {
            continue
        }

        const normalized = normalizeQuestionKey(candidate.content)
        if (!normalized || seenContent.has(normalized)) {
            continue
        }

        seenContent.add(normalized)
        uniqueCandidates.push(candidate)
    }

    return uniqueCandidates
}

const formatRetrievedQuestions = async (selectedCandidates) => {
    const retrievedQuestions = selectedCandidates.map((candidate) => ({
        id: String(candidate.id),
        score: candidate.score ?? 0,
        ...getQuestionText(candidate.content),
        metadata: candidate.metadata || {}
    }))
    const simplifiedQuestions = await simplifyRetrievedQuestions({
        questions: retrievedQuestions
    })
    return simplifiedQuestions.map((question) => ({
        ...question,
        text: question.readableText,
        originalText: retrievedQuestions.find(
            (item) => item.id === question.id
        )?.text
    }))
}

export const generateQuestions = async (req, res) => {
    try {
        const rawTopic = req.body?.topic
        const rawClassLevel = req.body?.classLevel
        const rawSubject = req.body?.subject
        const topic = typeof rawTopic === "string" ? rawTopic.trim() : ""

        if (!topic) {
            return res.status(400).json({ message: "Please enter a topic." })
        }
        if (topic.length > 160) {
            return res.status(400).json({ message: "Topic must be 160 characters or fewer." })
        }
        if (rawClassLevel !== "12" && rawClassLevel !== CLASS_LEVEL) {
            return res.status(400).json({ message: "Only Class 12 is supported." })
        }

        const subject = SUBJECTS.get(
            typeof rawSubject === "string" ? rawSubject.trim().toLocaleLowerCase() : ""
        )
        if (!subject) {
            return res.status(400).json({
                message: "Select Mathematics, Physics, Chemistry, or Biology."
            })
        }

        const user = await UserModel.findById(req.userId)
        if (!user) {
            return res.status(404).json({ message: "User account was not found." })
        }
        if (user.credits < CREDIT_COST) {
            user.isCreditAvailable = false
            await user.save()
            return res.status(403).json({ message: "Insufficient credits." })
        }

        const validation = await validateTopicWithGroq({
            classLevel: CLASS_LEVEL,
            subject,
            topic
        })

        if (validation.status !== "valid") {
            return res.status(422).json({
                message: validation.message ||
                    "This topic could not be confidently recognized. Please enter a more specific Class 12 topic."
            })
        }

        const validatedTopic = validation.correctedTopic
        const retrieved = await retrievePyqQuestions({
            query: `${CLASS_LEVEL} ${subject} ${validatedTopic} ${validation.retrievalQuery}`,
            classLevel: CLASS_LEVEL,
            subject,
            topic: validatedTopic,
            limit: RETRIEVAL_LIMIT
        })
        const sortedRetrieved = retrieved
            .slice()
            .sort((left, right) => (right.score ?? 0) - (left.score ?? 0))
        const candidates = deduplicateCandidates(sortedRetrieved)

        if (candidates.length === 0) {
            return res.status(200).json({
                data: {
                    kind: "question_practice",
                    classLevel: CLASS_LEVEL,
                    subject,
                    topic: validatedTopic,
                    questions: [],
                    message: unavailableMessage
                },
                creditsLeft: user.credits
            })
        }

        const selectedIds = await rankRetrievedQuestions({
            classLevel: CLASS_LEVEL,
            subject,
            topic: validatedTopic,
            candidates: candidates.slice(0, RETRIEVAL_LIMIT),
            limit: QUESTION_LIMIT
        })
        const candidateById = new Map(
            candidates.map((candidate) => [String(candidate.id), candidate])
        )
        const selectedCandidates = []
        const selectedSeen = new Set()

        for (const id of selectedIds) {
            const candidate = candidateById.get(String(id))
            if (!candidate || selectedSeen.has(String(id))) {
                continue
            }
            selectedSeen.add(String(id))
            selectedCandidates.push(candidate)
            if (selectedCandidates.length === QUESTION_LIMIT) {
                break
            }
        }
        selectedCandidates.sort(
            (left, right) => (right.score ?? 0) - (left.score ?? 0)
        )

        if (selectedCandidates.length === 0) {
            return res.status(200).json({
                data: {
                    kind: "question_practice",
                    classLevel: CLASS_LEVEL,
                    subject,
                    topic: validatedTopic,
                    questions: [],
                    message: unavailableMessage
                },
                creditsLeft: user.credits
            })
        }

        const retrievedQuestions = await formatRetrievedQuestions(selectedCandidates)
        const questions = retrievedQuestions
        const hasMore = candidates.length > selectedCandidates.length ||
            retrieved.length >= RETRIEVAL_LIMIT
        const result = {
            kind: "question_practice",
            classLevel: CLASS_LEVEL,
            subject,
            topic: validatedTopic,
            retrievalQuery: validation.retrievalQuery,
            hasMore,
            questions,
            ...(questions.length < QUESTION_LIMIT
                ? {
                    message: `Showing ${questions.length} relevant question${questions.length === 1 ? "" : "s"} currently available in the database.`
                }
                : {})
        }

        const note = await Notes.create({
            user: user._id,
            topic: validatedTopic,
            classLevel: CLASS_LEVEL,
            subject,
            content: result
        })

        user.credits -= CREDIT_COST
        if (user.credits <= 0) user.isCreditAvailable = false
        if (!Array.isArray(user.notes)) user.notes = []
        user.notes.push(note._id)
        await user.save()

        return res.status(200).json({
            data: result,
            noteId: note._id,
            creditsLeft: user.credits
        })
    } catch (error) {
        console.error("Question retrieval failed:", error.message)
        const statusCode = Number.isInteger(error.statusCode)
            ? error.statusCode
            : 500
        const message = Number.isInteger(error.statusCode)
            ? error.message
            : "Question retrieval is temporarily unavailable. Please try again later."
        return res.status(statusCode).json({ message })
    }
}

export const loadMoreQuestions = async (req, res) => {
    try {
        const rawTopic = req.body?.topic
        const rawClassLevel = req.body?.classLevel
        const rawSubject = req.body?.subject
        const rawRetrievalQuery = req.body?.retrievalQuery
        const rawNoteId = req.body?.noteId
        const rawExcludeIds = Array.isArray(req.body?.excludeIds) ? req.body.excludeIds : []

        const topic = typeof rawTopic === "string" ? rawTopic.trim() : ""
        if (!topic || topic.length > 160) {
            return res.status(400).json({ message: "Valid topic is required." })
        }
        if (rawClassLevel !== "12" && rawClassLevel !== CLASS_LEVEL) {
            return res.status(400).json({ message: "Only Class 12 is supported." })
        }

        const subject = SUBJECTS.get(
            typeof rawSubject === "string" ? rawSubject.trim().toLocaleLowerCase() : ""
        )
        if (!subject) {
            return res.status(400).json({
                message: "Select Mathematics, Physics, Chemistry, or Biology."
            })
        }

        const excludeIdsSet = new Set(
            rawExcludeIds
                .filter((id) => typeof id === "string" || typeof id === "number")
                .map((id) => String(id).trim())
                .filter(Boolean)
                .slice(0, 500)
        )
        const existingTexts = new Set()

        let note = null
        if (typeof rawNoteId === "string" && rawNoteId.trim()) {
            note = await Notes.findOne({ _id: rawNoteId.trim(), user: req.userId }).catch(() => null)
            const storedQuestions = note?.content?.questions
            if (Array.isArray(storedQuestions)) {
                for (const item of storedQuestions) {
                    if (item?.id !== undefined && item?.id !== null) {
                        excludeIdsSet.add(String(item.id))
                    }
                    const textKey = normalizeQuestionKey(item?.originalText || item?.text || "")
                    if (textKey) {
                        existingTexts.add(textKey)
                    }
                }
            }
        }

        const retrievalQuery = typeof rawRetrievalQuery === "string" && rawRetrievalQuery.trim()
            ? rawRetrievalQuery.trim().slice(0, 500)
            : topic
        const excludeIds = Array.from(excludeIdsSet).slice(0, 500)

        const retrieved = await retrievePyqQuestions({
            query: `${CLASS_LEVEL} ${subject} ${topic} ${retrievalQuery}`,
            classLevel: CLASS_LEVEL,
            subject,
            topic,
            limit: MORE_RETRIEVAL_LIMIT,
            excludeIds
        })
        const sortedRetrieved = retrieved
            .slice()
            .sort((left, right) => (right.score ?? 0) - (left.score ?? 0))
        const candidates = deduplicateCandidates(sortedRetrieved, existingTexts)
            .filter((candidate) => !excludeIdsSet.has(String(candidate.id)))

        if (candidates.length === 0) {
            if (note && note.content?.kind === "question_practice") {
                note.content = { ...note.content, hasMore: false }
                note.markModified("content")
                await note.save()
            }
            return res.status(200).json({
                questions: [],
                hasMore: false
            })
        }

        const selectedCandidates = candidates.slice(0, LOAD_MORE_LIMIT)
        const hasMore = candidates.length > LOAD_MORE_LIMIT
        const newQuestions = await formatRetrievedQuestions(selectedCandidates)

        if (note && note.content?.kind === "question_practice") {
            const existingQuestions = Array.isArray(note.content.questions)
                ? note.content.questions
                : []
            note.content = {
                ...note.content,
                questions: [...existingQuestions, ...newQuestions],
                hasMore
            }
            note.markModified("content")
            await note.save()
        }

        return res.status(200).json({
            questions: newQuestions,
            hasMore
        })
    } catch (error) {
        console.error("Load more questions failed:", error.message)
        const statusCode = Number.isInteger(error.statusCode)
            ? error.statusCode
            : 500
        const message = Number.isInteger(error.statusCode)
            ? error.message
            : "Could not load more questions right now. Please try again."
        return res.status(statusCode).json({ message })
    }
}
