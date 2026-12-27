import React, { useEffect, useState } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkMath from 'remark-math'
import rehypeKatex from 'rehype-katex'
import 'katex/dist/katex.min.css'
import MermaidSetup from './MermaidSetup';
import RechartSetUp from './RechartSetUp';
import { downloadPdf, loadMorePyqs } from '../services/api';
import { serverUrl } from '../config';
const markDownComponent = {
    h1: ({ children }) => (
        <h1 className="text-2xl font-bold text-indigo-700 mt-6 mb-4 border-b pb-2">
            {children}
        </h1>
    ),
    h2: ({ children }) => (
        <h2 className="text-xl font-semibold text-indigo-600 mt-5 mb-3">
            {children}
        </h2>
    ),
    h3: ({ children }) => (
        <h3 className="text-lg font-semibold text-gray-800 mt-4 mb-2">
            {children}
        </h3>
    ),
    p: ({ children }) => (
        <p className="text-gray-700 leading-relaxed mb-3">
            {children}
        </p>
    ),
    ul: ({ children }) => (
        <ul className="list-disc ml-6 space-y-1 text-gray-700">
            {children}
        </ul>
    ),
    li: ({ children }) => (
        <li className="marker:text-indigo-500">{children}</li>
    ),
}
function FinalResult({ result }) {
    const [quickRevision, setQuickRevision] = useState(false);
    const [practicePage, setPracticePage] = useState(1);
    const [practiceQuestions, setPracticeQuestions] = useState([]);
    const [hasMoreQuestions, setHasMoreQuestions] = useState(false);
    const [loadingMore, setLoadingMore] = useState(false);
    const [loadMoreMessage, setLoadMoreMessage] = useState("");

    useEffect(() => {
        setPracticePage(1)
        setQuickRevision(false)
        setPracticeQuestions(Array.isArray(result?.questions) ? result.questions : [])
        setHasMoreQuestions(
            result?.hasMore !== undefined
                ? Boolean(result.hasMore)
                : Array.isArray(result?.questions) && result.questions.length > 0
        )
        setLoadingMore(false)
        setLoadMoreMessage("")
    }, [result])

    if (result?.kind === "question_practice") {
        const PRACTICE_PAGE_SIZE = 5
        const formatValue = (value) => {
            if (Array.isArray(value)) return value.join("\n")
            if (typeof value === "object" && value !== null) return JSON.stringify(value, null, 2)
            return String(value)
        }
        const totalPages = Math.max(
            1,
            Math.ceil(practiceQuestions.length / PRACTICE_PAGE_SIZE)
        )
        const currentPage = Math.min(practicePage, totalPages)
        const startIndex = (currentPage - 1) * PRACTICE_PAGE_SIZE
        const visibleQuestions = practiceQuestions.slice(
            startIndex,
            startIndex + PRACTICE_PAGE_SIZE
        )
        const handleLoadMore = async () => {
            if (loadingMore || !hasMoreQuestions) return
            setLoadingMore(true)
            setLoadMoreMessage("")
            try {
                const previousCount = practiceQuestions.length
                const response = await loadMorePyqs({
                    noteId: result.noteId,
                    classLevel: result.classLevel,
                    subject: result.subject,
                    topic: result.topic,
                    retrievalQuery: result.retrievalQuery,
                    excludeIds: practiceQuestions.map((question) => String(question.id))
                })
                const incoming = Array.isArray(response?.questions) ? response.questions : []
                const existingIds = new Set(practiceQuestions.map((question) => String(question.id)))
                const uniqueIncoming = incoming.filter(
                    (question) => question?.id !== undefined && !existingIds.has(String(question.id))
                )
                if (uniqueIncoming.length > 0) {
                    setPracticeQuestions((prev) => [...prev, ...uniqueIncoming])
                    setPracticePage(Math.floor(previousCount / PRACTICE_PAGE_SIZE) + 1)
                } else {
                    setLoadMoreMessage("No more matching questions found in the database.")
                }
                setHasMoreQuestions(Boolean(response?.hasMore) && uniqueIncoming.length > 0)
            } catch (error) {
                setLoadMoreMessage(
                    error.response?.data?.message ||
                    "Could not load more questions right now. Please try again."
                )
            } finally {
                setLoadingMore(false)
            }
        }
        const optionalFields = [
            ["Options", "options"],
            ["Answer", "answer"],
            ["Explanation", "explanation"],
            ["Difficulty", "difficulty"],
            ["Year", "year"],
            ["Marks", "marks"]
        ]

        return (
            <section className="space-y-6">
                <header className="space-y-2 border-b border-gray-200 pb-5">
                    <p className="text-sm font-medium text-indigo-600">
                        Search criteria: {result.classLevel} · {result.subject}
                    </p>
                    <h2 className="text-2xl font-bold text-gray-900 sm:text-3xl">
                        PYQ Practice: {result.topic}
                    </h2>
                    <p className="text-sm text-gray-600">
                        {practiceQuestions.length} relevant question{practiceQuestions.length === 1 ? "" : "s"} found in the database.
                    </p>
                </header>

                {result.message && practiceQuestions.length < 25 && (
                    <p className="rounded-lg border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900">
                        {result.message}
                    </p>
                )}

                {practiceQuestions.length === 0 && !result.message && (
                    <p className="rounded-lg border border-gray-200 bg-gray-50 p-4 text-gray-700">
                        Relevant questions are currently unavailable in the database.
                    </p>
                )}

                <ol className="space-y-4">
                    {visibleQuestions.map((question, index) => {
                        const questionNumber = startIndex + index + 1
                        const metadata = question.metadata || {}
                        const figureUrls = Array.isArray(metadata.figureUrls)
                            ? metadata.figureUrls
                            : []
                        const hasQuestionImages = figureUrls.length > 0
                        const fields = optionalFields.filter(([, key]) =>
                            metadata[key] !== undefined &&
                            metadata[key] !== null &&
                            metadata[key] !== ""
                        )

                        return (
                            <li
                                key={question.id}
                                className={`overflow-hidden rounded-xl border border-gray-200 bg-white shadow-sm ${
                                    hasQuestionImages ? "" : "p-5"
                                }`}
                            >
                                {hasQuestionImages ? (
                                    <div className="space-y-3">
                                        {figureUrls.map((figureUrl, figureIndex) => {
                                            const resolvedUrl = figureUrl.startsWith('http')
                                                ? figureUrl
                                                : new URL(figureUrl, serverUrl).toString()
                                            return (
                                                <figure key={`${question.id}-${figureIndex}`} className="overflow-hidden rounded-lg border border-gray-200 bg-white">
                                                    <img
                                                        src={resolvedUrl}
                                                        alt={`Figure for ${question.source || 'retrieved question'}, page ${question.page || figureIndex + 1}`}
                                                        className="w-full object-contain bg-white"
                                                        loading="lazy"
                                                    />
                                                </figure>
                                            )
                                        })}
                                    </div>
                                ) : (
                                    <>
                                        <h3 className="mb-3 text-sm font-semibold uppercase tracking-wide text-indigo-700">
                                            {question.sourceQuestionNumber
                                                ? `Retrieved item ${question.sourceQuestionNumber}`
                                                : `Retrieved question ${questionNumber}`}
                                        </h3>
                                        {question.readableText && (
                                            <p className="mb-2 text-xs font-semibold text-emerald-700">
                                                Easy-to-read version
                                            </p>
                                        )}
                                        <div className="whitespace-pre-wrap break-words text-gray-900">
                                            <ReactMarkdown
                                                remarkPlugins={[remarkMath]}
                                                rehypePlugins={[rehypeKatex]}
                                            >
                                                {question.text}
                                            </ReactMarkdown>
                                        </div>

                                        {(question.source || question.page) && (
                                            <p className="mt-4 text-xs text-gray-500">
                                                Source: {[question.source, question.page ? `page ${question.page}` : ""]
                                                    .filter(Boolean)
                                                    .join(" · ")}
                                            </p>
                                        )}

                                        {fields.length > 0 && (
                                            <dl className="mt-4 space-y-3 border-t border-gray-100 pt-4">
                                                {fields.map(([label, key]) => (
                                                    <div key={key}>
                                                        <dt className="text-sm font-semibold text-gray-700">{label}</dt>
                                                        <dd className="mt-1 whitespace-pre-wrap break-words text-sm text-gray-700">
                                                            {formatValue(metadata[key])}
                                                        </dd>
                                                    </div>
                                                ))}
                                            </dl>
                                        )}
                                    </>
                                )}
                            </li>
                        )
                    })}
                </ol>

                {(practiceQuestions.length > PRACTICE_PAGE_SIZE || hasMoreQuestions) && (
                    <nav
                        className="flex flex-wrap items-center justify-between gap-3 border-t border-gray-200 pt-5"
                        aria-label="Practice question pagination"
                    >
                        <p className="text-sm text-gray-600">
                            Showing {startIndex + 1}-{Math.min(startIndex + PRACTICE_PAGE_SIZE, practiceQuestions.length)} of {practiceQuestions.length}
                        </p>
                        <div className="flex flex-wrap items-center gap-2">
                            <button
                                type="button"
                                onClick={() => setPracticePage((page) => Math.max(1, page - 1))}
                                disabled={currentPage === 1}
                                className="rounded-lg border border-gray-300 px-3 py-2 text-sm font-medium text-gray-700 transition disabled:cursor-not-allowed disabled:opacity-40 hover:bg-gray-50"
                                aria-label="Previous question page"
                            >
                                Previous
                            </button>
                            {Array.from({ length: totalPages }, (_, index) => index + 1).map((page) => (
                                <button
                                    type="button"
                                    key={page}
                                    onClick={() => setPracticePage(page)}
                                    className={`h-9 min-w-9 rounded-lg px-3 text-sm font-semibold transition ${
                                        page === currentPage
                                            ? "bg-indigo-600 text-white"
                                            : "border border-gray-300 text-gray-700 hover:bg-gray-50"
                                    }`}
                                    aria-current={page === currentPage ? "page" : undefined}
                                    aria-label={`Go to question page ${page}`}
                                >
                                    {page}
                                </button>
                            ))}
                            <button
                                type="button"
                                onClick={() => setPracticePage((page) => Math.min(totalPages, page + 1))}
                                disabled={currentPage === totalPages}
                                className="rounded-lg border border-gray-300 px-3 py-2 text-sm font-medium text-gray-700 transition disabled:cursor-not-allowed disabled:opacity-40 hover:bg-gray-50"
                                aria-label="Next question page"
                            >
                                Next
                            </button>
                            <button
                                type="button"
                                onClick={handleLoadMore}
                                disabled={loadingMore || !hasMoreQuestions}
                                className="rounded-lg bg-indigo-600 px-3 py-2 text-sm font-semibold text-white transition hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-40"
                                aria-label="Load 10 more questions"
                            >
                                {loadingMore ? "Loading..." : "More"}
                            </button>
                        </div>
                    </nav>
                )}

                {loadMoreMessage && (
                    <p className="text-right text-xs text-amber-700">
                        {loadMoreMessage}
                    </p>
                )}
            </section>
        )
    }

    if (
        !result ||
        !result.subTopics ||
        !result.questions ||
        !result.questions.short ||
        !result.questions.long ||
        !result.revisionPoints
    ) {
        return null;
    }

    return (
        <div className='mt-6 p-3 space-y-10 bg-white'>

            <div className='flex flex-col md:flex-row md:items-center md:justify-between gap-4'>

                <h2 className='text-3xl font-bold
          bg-gradient-to-r from-indigo-600 to-purple-600
          bg-clip-text text-transparent'>
                    📘 Generated Notes
                </h2>

                <div className='flex gap-3'>
                    <button onClick={() => setQuickRevision(!quickRevision)} className={`
              px-4 py-2 rounded-lg text-sm font-medium transition
              ${quickRevision
                            ? "bg-green-600 text-white"
                            : "bg-green-100 text-green-700 hover:bg-green-200"}
            `}>  {quickRevision ? "Exit Revision Mode" : "Quick Revision (5 min)"}</button>
                    <button onClick={()=>downloadPdf(result)}
                    className='px-4 py-2 rounded-lg text-sm font-medium bg-indigo-600 text-white hover:bg-indigo-700'>
                        ⬇️ Download PDF
                    </button>
                </div>
            </div>


            {!quickRevision && <section>

                <SectionHeader icon="⭐" title="Sub Topics" color="indigo" />
                {
                    Object.entries(result.subTopics).map(([star, topics]) => (
                        <div key={star} className='mb-3
              '>

                            <p className='font-medium text-indigo-600 mb-1'>
                                {star} Priority
                            </p>
                            <ul className='list-disc ml-6 text-gray-700'>
                                {topics.map((t, i) => (
                                    <li key={i}>{t}</li>
                                ))}
                            </ul>
                        </div>
                    ))
                }
            </section>}


            {!quickRevision && <section>
                <SectionHeader icon="📝" title="Detailed Notes" color="purple" />
                <div className='bg-white border border-gray-200 rounded-xl p-6'>
                    <ReactMarkdown components={markDownComponent}>
                        {result.notes}

                    </ReactMarkdown>
                </div>
            </section>}


            {quickRevision &&
                <section className='rounded-xl bg-gradient-to-r from-green-100 to-green-50 border border-green-200 p-6'>
                    <h3 className='font-bold text-green-700 mb-3 text-lg'>
                        ⚡ Exam Quick Revision Points
                    </h3>
                    <ul className='list-disc ml-6 space-y-1 text-gray-800'>
                        {result.revisionPoints.map((p, i) => (
                            <li key={i}>{p}</li>
                        ))}
                    </ul>
                </section>}


            {result.diagram?.data && <section>
                <SectionHeader icon="📊" title="Diagram" color="cyan" />

                <MermaidSetup diagram={result.diagram?.data} />
                <p className="mt-3 text-xs text-gray-500 italic">
                    ℹ️ If you need this diagram for future reference or revision,
                    you can save it by taking a screenshot.
                </p>

            </section>}


            {result.charts?.length > 0 &&
                <section>
                    <SectionHeader icon="📈" title="Visual Charts" color="indigo" />
                    <RechartSetUp charts={result.charts} />
                    <p className="mt-3 text-xs text-gray-500 italic">
                        ℹ️ If you need this Chart for future reference or revision,
                        you can save it by taking a screenshot.
                    </p>

                </section>}

            {result.charts && result.charts.length === 0 && (
                <p className="text-sm text-gray-400 italic">
                    📉 Charts are not relevant for this topic.
                </p>
            )}


            <section>
                <SectionHeader icon="❓" title="Important Questions" color="rose" />

                <p className='font-medium'>Short Questions:</p>
                <ul className='list-disc ml-6 text-gray-700'>
                    {result.questions.short.map((q, i) => (
                        <li key={i}>{q}</li>
                    ))}
                </ul>


                <p className='font-medium mt-4'>Long Questions:</p>
                <ul className='list-disc ml-6 text-gray-700'>
                    {result.questions.long.map((q, i) => (
                        <li key={i}>{q}</li>
                    ))}
                </ul>
                <p className='font-medium mt-4'>Diagram Question:</p>
                <ul className='list-disc ml-6 text-gray-700'>
                    <li>{result.questions.diagram}</li>
                </ul>

            </section>

        </div>
    )
}


function SectionHeader({ icon, title, color }) {
    const colors = {
        indigo: "from-indigo-100 to-indigo-50 text-indigo-700",
        purple: "from-purple-100 to-purple-50 text-purple-700",
        blue: "from-blue-100 to-blue-50 text-blue-700",
        green: "from-green-100 to-green-50 text-green-700",
        cyan: "from-cyan-100 to-cyan-50 text-cyan-700",
        rose: "from-rose-100 to-rose-50 text-rose-700",
    };
    return (
        <div className={`
        mb-4 px-4 py-2 rounded-lg
        bg-gradient-to-r ${colors[color]}
        font-semibold flex items-center gap-2
      `}>
            <span>{icon}</span>
            <span>{title}</span>
        </div>

    )
}

export default FinalResult
