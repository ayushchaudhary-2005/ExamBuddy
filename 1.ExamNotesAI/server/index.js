import express from "express"
import dotenv from "dotenv"
import connectDb from "./utils/connectDb.js"
import authRouter from "./routes/auth.route.js"
import cookieParser from "cookie-parser"
import cors from "cors"
import userRouter from "./routes/user.route.js"
import notesRouter from "./routes/genrate.route.js"
import pdfRouter from "./routes/pdf.route.js"
import creditRouter from "./routes/credits.route.js"
import pyqRouter from "./routes/pyq.route.js"
import { stripeWebhook } from "./controllers/credits.controller.js"
import path from "node:path"
dotenv.config()




const app = express()

const normalizeOrigin = (value) => {
  try {
    return new URL(value.trim()).origin
  } catch {
    return null
  }
}
const allowedOrigins = new Set([
  "https://aiexamnotesclient-7unx.onrender.com",
  "http://localhost:5173",
  "http://localhost:5174",
  process.env.CLIENT_URL,
  ...(process.env.CLIENT_URLS || "").split(",")
].map((origin) => origin && normalizeOrigin(origin)).filter(Boolean))

app.post(
  "/api/credits/webhook",
  express.raw({ type: "application/json" }),
  stripeWebhook
);

app.use(cors({
  origin: (origin, callback) => {
    if (!origin || allowedOrigins.has(normalizeOrigin(origin))) {
      return callback(null, true)
    }
    console.warn(`CORS rejected origin: ${origin}`)
    return callback(new Error("Origin is not allowed by CORS"))
  },
  credentials: true,
  methods: ["GET", "POST", "PUT", "DELETE", "OPTIONS"]
}))

app.use(express.json())
app.use(cookieParser())
app.use("/pyq-assets", express.static(path.resolve(process.cwd(), "pyq_assets")))
const PORT = process.env.PORT || 5000
app.get("/",(req,res)=>{
    res.json({message:"ExamBuddy Backend Running 🚀"})

})
app.use("/api/auth" , authRouter)
app.use("/api/user", userRouter)
app.use("/api/notes", notesRouter)
app.use("/api/pyqs", pyqRouter)
app.use("/api/pdf", pdfRouter)
app.use("/api/credit",creditRouter)



app.listen(PORT,()=>{
    console.log(`✅ Server running on port ${PORT}`)
    connectDb()
})
