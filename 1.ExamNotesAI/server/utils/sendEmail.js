import { Resend } from "resend"

const getResendClient = () => {
    if (!process.env.RESEND_API_KEY) {
        throw new Error("RESEND_API_KEY is missing in server/.env")
    }

    return new Resend(process.env.RESEND_API_KEY)
}

export const sendVerificationEmail = async (email, name, verificationUrl) => {
    const resend = getResendClient()

    const { error } = await resend.emails.send({
        from: process.env.RESEND_FROM_EMAIL || "ExamNotes AI <onboarding@resend.dev>",
        to: [email],
        subject: "Verify your ExamNotes AI email",
        html: `
            <div style="font-family:Arial,sans-serif;max-width:560px;margin:auto;color:#111827">
                <h2>Welcome to ExamNotes AI, ${name}!</h2>
                <p>Please verify your email address to activate your account.</p>
                <a href="${verificationUrl}" style="display:inline-block;background:#111827;color:#ffffff;padding:12px 18px;border-radius:8px;text-decoration:none;font-weight:bold">
                    Verify email
                </a>
                <p style="color:#6b7280;font-size:13px">This link expires in 15 minutes.</p>
            </div>
        `
    })

    if (error) {
        console.error("Resend API error:", error.message)
        throw new Error(error.message || "Verification email could not be sent")
    }
}
