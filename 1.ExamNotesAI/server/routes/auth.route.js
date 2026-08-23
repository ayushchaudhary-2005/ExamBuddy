import express from "express"
import { googleAuth, logOut, login, signup, verifyEmail, resendVerification } from "../controllers/auth.controller.js"

const authRouter = express.Router()

authRouter.post("/signup", signup)
authRouter.post("/login", login)
authRouter.post("/resend-verification", resendVerification)
authRouter.get("/verify-email/:token", verifyEmail)
authRouter.post("/google" , googleAuth)
authRouter.get("/logout" , logOut)
export default authRouter