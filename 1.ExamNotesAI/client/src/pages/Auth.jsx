import { useState } from "react"
import { AnimatePresence, motion } from "motion/react"
import { FcGoogle } from "react-icons/fc"
import { signInWithPopup } from "firebase/auth"
import axios from "axios"
import { useDispatch } from "react-redux"
import { useNavigate, useSearchParams } from "react-router-dom"
import { auth, provider } from "../utils/firebase"
import { serverUrl } from "../App"
import { setUserData } from "../redux/userSlice"
import logo from "../assets/logo.png"

function Auth() {
    const dispatch = useDispatch()
    const navigate = useNavigate()
    const [searchParams] = useSearchParams()
    const [isSignup, setIsSignup] = useState(false)
    const [form, setForm] = useState({ name: "", email: "", password: "" })
    const [error, setError] = useState("")
    const [loading, setLoading] = useState(false)
    const [showPassword, setShowPassword] = useState(false)
    const [canResend, setCanResend] = useState(false)
    const [pointer, setPointer] = useState({ x: 50, y: 50 })
    const [notice, setNotice] = useState(() => {
        const status = searchParams.get("verified")
        if (status === "success") return "Email verified successfully. You can now log in."
        if (status === "invalid") return "This verification link is invalid or expired."
        return ""
    })

    const handleChange = (event) => {
        setForm({ ...form, [event.target.name]: event.target.value })
        setError("")
    }

    const handleSubmit = async (event) => {
        event.preventDefault()
        setError("")
        setLoading(true)
        setCanResend(false)
        try {
            const endpoint = isSignup ? "/api/auth/signup" : "/api/auth/login"
            const payload = isSignup ? form : { email: form.email, password: form.password }
            const result = await axios.post(serverUrl + endpoint, payload, { withCredentials: true })
            if (isSignup) {
                setNotice(result.data.message)
                setForm({ name: "", email: "", password: "" })
            } else {
                dispatch(setUserData(result.data))
                navigate("/")
            }
        } catch (requestError) {
            const status = requestError.response?.status
            const message = requestError.response?.data?.message
            if (status === 403 && !isSignup) setCanResend(true)
            if (status === 409 && isSignup) {
                setError("This email is already registered. Switch to Login, then resend verification if needed.")
            } else {
                setError(message || "Something went wrong. Please try again.")
            }
        } finally {
            setLoading(false)
        }
    }

    const handleGoogleAuth = async () => {
        setError("")
        setNotice("")
        setCanResend(false)
        setLoading(true)
        try {
            const response = await signInWithPopup(auth, provider)
            const result = await axios.post(serverUrl + "/api/auth/google", {
                name: response.user.displayName,
                email: response.user.email
            }, { withCredentials: true })
            dispatch(setUserData(result.data))
            navigate("/")
        } catch (requestError) {
            setError(requestError.response?.data?.message || "Google sign-in failed")
        } finally {
            setLoading(false)
        }
    }

    const handleResendVerification = async () => {
        setError("")
        setLoading(true)
        try {
            const result = await axios.post(serverUrl + "/api/auth/resend-verification", { email: form.email })
            setNotice(result.data.message)
        } catch (requestError) {
            setError(requestError.response?.data?.message || "Verification email could not be sent")
        } finally {
            setLoading(false)
        }
    }

    const switchMode = () => {
        setIsSignup(!isSignup)
        setForm({ name: "", email: "", password: "" })
        setError("")
        setShowPassword(false)
    }

    return (
        <main className="auth-page" onPointerMove={(event) => { const bounds = event.currentTarget.getBoundingClientRect(); setPointer({ x: ((event.clientX - bounds.left) / bounds.width) * 100, y: ((event.clientY - bounds.top) / bounds.height) * 100 }) }} style={{ "--pointer-x": `${pointer.x}%`, "--pointer-y": `${pointer.y}%` }}>
            <motion.div className="auth-topbar" initial={{ opacity: 0, y: -14 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.55, ease: "easeOut" }}>
                <motion.div className="auth-brand" whileHover={{ y: -2 }} transition={{ type: "spring", stiffness: 280, damping: 18 }}><motion.img src={logo} alt="" initial={{ scale: 0.7, rotate: -12 }} animate={{ scale: 1, rotate: 0 }} transition={{ duration: 0.55, delay: 0.15, type: "spring" }} /><span>ExamNotes <b>AI</b></span></motion.div>
                <motion.span className="auth-topbar-note" initial={{ opacity: 0, x: 12 }} animate={{ opacity: 1, x: 0 }} transition={{ duration: 0.45, delay: 0.25 }}>Your next exam, better prepared.</motion.span>
            </motion.div>

            <section className="auth-layout">
                <motion.div className="auth-intro" initial={{ opacity: 0, x: -28 }} animate={{ opacity: 1, x: 0 }} transition={{ duration: 0.55 }}>
                    <span className="auth-kicker">A calmer way to study</span>
                    <h1>Turn a blank page<br /><em>into a head start.</em></h1>
                    <p className="auth-intro-copy">Build sharp, exam-ready notes in minutes. Keep every idea, diagram and revision plan in one focused workspace.</p>
                    <motion.div className="auth-benefits" initial="hidden" animate="visible" variants={{ visible: { transition: { staggerChildren: 0.12, delayChildren: 0.3 } } }}>
                        <Benefit number="01" title="Start instantly" text="50 free credits are waiting for you." />
                        <Benefit number="02" title="Learn clearly" text="Structured notes made for real revision." />
                        <Benefit number="03" title="Stay ready" text="Export polished PDFs whenever you need." />
                    </motion.div>
                </motion.div>

                <motion.div className="auth-panel" initial={{ opacity: 0, y: 18 }} animate={{ opacity: 1, y: [0, -5, 0] }} transition={{ opacity: { duration: 0.55, delay: 0.08 }, y: { duration: 7, repeat: Infinity, ease: "easeInOut" } }}>
                    <div className="auth-panel-heading">
                        <div><span className="auth-kicker">{isSignup ? "Create your workspace" : "Welcome back"}</span><h2>{isSignup ? "Make studying feel lighter." : "Pick up where you left off."}</h2></div>
                        <span className="auth-mode">{isSignup ? "SIGN UP" : "LOG IN"}</span>
                    </div>

                    <div className="auth-switch"><span>{isSignup ? "Already have an account?" : "New to ExamNotes AI?"}</span><motion.button type="button" onClick={switchMode} whileHover={{ x: 3 }} whileTap={{ scale: 0.96 }}>{isSignup ? "Log in" : "Create account"}</motion.button></div>
                    {error && <p className="auth-error">{error}</p>}
                    {notice && <p className="auth-success">{notice}</p>}
                    {canResend && <button type="button" onClick={handleResendVerification} className="auth-resend">Resend verification email</button>}

                    <AnimatePresence mode="wait" initial={false}>
                        <motion.form key={isSignup ? "signup" : "login"} onSubmit={handleSubmit} className="auth-form" initial={{ opacity: 0, x: isSignup ? 15 : -15 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0, x: isSignup ? -15 : 15 }} transition={{ duration: 0.22 }}>
                            {isSignup && <label>Full name<input name="name" value={form.name} onChange={handleChange} placeholder="Your name" autoComplete="name" className="auth-input" required /></label>}
                            <label>Email address<input name="email" value={form.email} onChange={handleChange} type="email" placeholder="you@example.com" autoComplete="email" className="auth-input" required /></label>
                            <label>Password<div className="auth-password-wrap"><input name="password" value={form.password} onChange={handleChange} type={showPassword ? "text" : "password"} placeholder="At least 6 characters" autoComplete={isSignup ? "new-password" : "current-password"} className="auth-input" minLength={6} required /><button type="button" className="auth-password-toggle" onClick={() => setShowPassword(!showPassword)} aria-label={showPassword ? "Hide password" : "Show password"}>{showPassword ? "Hide" : "Show"}</button></div></label>
                            <motion.button type="submit" disabled={loading} className="auth-primary" whileHover={{ y: -2 }} whileTap={{ scale: 0.98 }}>{loading ? "Please wait..." : isSignup ? "Create my account" : "Log in to ExamNotes"}<span>↗</span></motion.button>
                        </motion.form>
                    </AnimatePresence>

                    <div className="auth-divider"><span>or continue with</span></div>
                    <motion.button type="button" onClick={handleGoogleAuth} disabled={loading} className="auth-google" whileHover={{ y: -2 }} whileTap={{ scale: 0.98 }}><FcGoogle size={20} /> Google</motion.button>
                    <p className="auth-terms">By continuing, you agree to use ExamNotes AI for personal study.</p>
                </motion.div>
            </section>
        </main>
    )
}

function Benefit({ number, title, text }) {
    return <motion.div className="auth-benefit" variants={{ hidden: { opacity: 0, x: -12 }, visible: { opacity: 1, x: 0, transition: { duration: 0.35 } } }} whileHover={{ x: 6 }}><span>{number}</span><div><strong>{title}</strong><p>{text}</p></div></motion.div>
}

export default Auth
