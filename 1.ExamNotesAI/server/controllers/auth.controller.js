import UserModel from "../models/user.model.js"
import { getToken } from "../utils/token.js"
import bcrypt from "bcrypt"
import crypto from "node:crypto"
import { sendVerificationEmail } from "../utils/sendEmail.js"

const isProduction = process.env.NODE_ENV === "production"
const cookieOptions = {
    httpOnly: true,
    secure: isProduction,
    sameSite: isProduction ? "none" : "lax",
    maxAge: 7 * 24 * 60 * 60 * 1000
}

const sanitizeUser = (user) => {
    const safeUser = user.toObject ? user.toObject() : { ...user }
    delete safeUser.passwordHash
    return safeUser
}

const hashPassword = async (password) => {
    return bcrypt.hash(password, 10)
}

const verifyPassword = async (password, storedHash) => {
    return bcrypt.compare(password, storedHash)
}

const issueAuthCookie = async (res, userId) => {
    const token = await getToken(userId)
    res.cookie("token", token, cookieOptions)
}

const createVerificationToken = () => crypto.randomBytes(32).toString("hex")

const hashToken = (token) => crypto.createHash("sha256").update(token).digest("hex")

export const signup = async (req, res) => {
    try {
        const name = req.body.name?.trim()
        const email = req.body.email?.trim().toLowerCase()
        const password = req.body.password

        if (!name || !email || !password) {
            return res.status(400).json({ message: "Name, email and password are required" })
        }
        if (name.length < 2) {
            return res.status(400).json({ message: "Name must be at least 2 characters" })
        }
        if (!/^\S+@\S+\.\S+$/.test(email)) {
            return res.status(400).json({ message: "Please enter a valid email" })
        }
        if (password.length < 6) {
            return res.status(400).json({ message: "Password must be at least 6 characters" })
        }

        const existingUser = await UserModel.findOne({ email }).select("+passwordHash")
        if (existingUser) {
            return res.status(409).json({ message: "An account with this email already exists" })
        }

        const rawToken = createVerificationToken()
        const user = await UserModel.create({
            name,
            email,
            passwordHash: await hashPassword(password),
            emailVerificationToken: hashToken(rawToken),
            emailVerificationExpires: Date.now() + 15 * 60 * 1000
        })
        const verificationUrl = `${process.env.SERVER_URL || "http://localhost:8000"}/api/auth/verify-email/${rawToken}`
        try {
            await sendVerificationEmail(email, name, verificationUrl)
        } catch (emailError) {
            await UserModel.findByIdAndDelete(user._id)
            throw emailError
        }

        return res.status(201).json({
            message: "Account created. Please verify your email before logging in."
        })
    } catch (error) {
        console.error("Signup error:", error.message)
        if (error.code === 11000) {
            return res.status(409).json({ message: "An account with this email already exists" })
        }
        return res.status(500).json({ message: "Signup failed. Please check your email configuration and try again." })
    }
}

export const login = async (req, res) => {
    try {
        const email = req.body.email?.trim().toLowerCase()
        const password = req.body.password
        const user = await UserModel.findOne({ email }).select("+passwordHash")

        if (!user || !user.passwordHash || !(await verifyPassword(password || "", user.passwordHash))) {
            return res.status(401).json({ message: "Invalid email or password" })
        }

        if (!user.isVerified) {
            return res.status(403).json({ message: "Please verify your email before logging in" })
        }

        await issueAuthCookie(res, user._id)
        return res.status(200).json(sanitizeUser(user))
    } catch (error) {
        return res.status(500).json({ message: "Login failed" })
    }
}

export const googleAuth = async (req,res) => {
    try {
        
        const {name , email} = req.body
        let user = await UserModel.findOne({email})
        if(!user){
            user = await UserModel.create({
                name , email, isVerified: true
            })
        } else if (!user.isVerified) {
            user.isVerified = true
            await user.save()
        }
        await issueAuthCookie(res, user._id)
        return res.status(200).json(sanitizeUser(user))
    } catch (error) {
        return res.status(500).json({message:`googleSignup Error  ${error}`})
    }
    
}

export const logOut = async (req,res) => {
    try {
        res.clearCookie("token", cookieOptions)
         return res.status(200).json({message:"LogOut Successfully"})
    } catch (error) {
        return res.status(500).json({message:`Logout Error  ${error}`})
    }
}

export const verifyEmail = async (req, res) => {
    try {
        const hashedToken = hashToken(req.params.token)
        const user = await UserModel.findOne({
            emailVerificationToken: hashedToken,
            emailVerificationExpires: { $gt: Date.now() }
        }).select("+emailVerificationToken +emailVerificationExpires")

        if (!user) {
            return res.redirect(`${process.env.CLIENT_URL}/auth?verified=invalid`)
        }

        user.isVerified = true
        user.emailVerificationToken = undefined
        user.emailVerificationExpires = undefined
        await user.save()
        return res.redirect(`${process.env.CLIENT_URL}/auth?verified=success`)
    } catch (error) {
        return res.redirect(`${process.env.CLIENT_URL}/auth?verified=invalid`)
    }
}

export const resendVerification = async (req, res) => {
    try {
        const email = req.body.email?.trim().toLowerCase()
        const user = await UserModel.findOne({ email })

        if (!user || user.isVerified) {
            return res.status(200).json({ message: "If verification is needed, a new email has been sent" })
        }

        const rawToken = createVerificationToken()
        user.emailVerificationToken = hashToken(rawToken)
        user.emailVerificationExpires = Date.now() + 15 * 60 * 1000
        await user.save()

        const verificationUrl = `${process.env.SERVER_URL || "http://localhost:8000"}/api/auth/verify-email/${rawToken}`
        await sendVerificationEmail(user.email, user.name, verificationUrl)

        return res.status(200).json({ message: "A new verification email has been sent" })
    } catch (error) {
        console.error("Verification email error:", error.message)
        return res.status(500).json({ message: "Verification email could not be sent" })
    }
}