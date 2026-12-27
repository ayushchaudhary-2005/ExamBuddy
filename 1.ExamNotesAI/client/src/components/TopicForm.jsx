import React, { useState } from "react"
import { useDispatch } from "react-redux"
import { searchPyqs } from "../services/api"
import { updateCredits } from "../redux/userSlice"

const SUBJECTS = ["Mathematics", "Physics", "Chemistry", "Biology"]

function TopicForm({ setResult, setLoading, loading, setError }) {
    const [topic, setTopic] = useState("")
    const [subject, setSubject] = useState("")
    const dispatch = useDispatch()

    const handleSubmit = async (event) => {
        event.preventDefault()
        if (!subject) {
            setError("Please select a subject.")
            return
        }
        if (!topic.trim()) {
            setError("Please enter a topic.")
            return
        }

        setError("")
        setResult(null)
        setLoading(true)
        try {
            const response = await searchPyqs({
                classLevel: "Class 12",
                subject,
                topic: topic.trim()
            })
            if (!response?.data) {
                throw new Error("empty_response")
            }

            setResult({
                ...response.data,
                ...(response.noteId ? { noteId: response.noteId } : {})
            })
            setTopic("")
            if (typeof response.creditsLeft === "number") {
                dispatch(updateCredits(response.creditsLeft))
            }
        } catch (error) {
            setError(
                error.response?.data?.message ||
                "Could not retrieve questions right now. Please try again."
            )
        } finally {
            setLoading(false)
        }
    }

    const inputClassName = "w-full rounded-xl border border-white/20 bg-white/10 p-3 text-white focus:outline-none focus:ring-2 focus:ring-white/40"

    return (
        <form
            onSubmit={handleSubmit}
            className="space-y-5 rounded-2xl border border-white/10 bg-gradient-to-br from-black/90 via-black/80 to-black/90 p-6 text-white shadow-[0_25px_60px_rgba(0,0,0,0.75)] sm:p-8"
        >
            <div className="grid gap-5 md:grid-cols-2">
                <label className="space-y-2 text-sm font-medium">
                    <span>Class</span>
                    <select className={inputClassName} value="Class 12" disabled>
                        <option className="text-black" value="Class 12">Class 12</option>
                    </select>
                </label>

                <label className="space-y-2 text-sm font-medium">
                    <span>Subject</span>
                    <select
                        className={inputClassName}
                        value={subject}
                        onChange={(event) => setSubject(event.target.value)}
                        required
                    >
                        <option className="text-black" value="">Select a subject</option>
                        {SUBJECTS.map((item) => (
                            <option className="text-black" key={item} value={item}>
                                {item}
                            </option>
                        ))}
                    </select>
                </label>
            </div>

            <label className="block space-y-2 text-sm font-medium">
                <span>Topic</span>
                <input
                    className={`${inputClassName} placeholder:text-gray-400`}
                    type="text"
                    placeholder="Enter a Class 12 topic (e.g. Matrices)"
                    value={topic}
                    onChange={(event) => setTopic(event.target.value)}
                    maxLength={160}
                    required
                />
            </label>

            <button
                type="submit"
                disabled={loading}
                className={`w-full rounded-xl py-3 font-semibold transition ${
                    loading
                        ? "cursor-not-allowed bg-gray-300 text-gray-600"
                        : "bg-gradient-to-br from-white to-gray-200 text-black shadow-[0_15px_35px_rgba(0,0,0,0.4)]"
                }`}
            >
                {loading ? "Finding relevant questions..." : "Find Practice Questions"}
            </button>

            <p className="text-center text-xs text-gray-400">
                Questions are selected from the uploaded PYQ database. No new questions are generated.
            </p>
        </form>
    )
}

export default TopicForm
