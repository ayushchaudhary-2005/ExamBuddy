import dotenv from "dotenv"
import mongoose from "mongoose"
import UserModel from "../models/user.model.js"

dotenv.config()

try {
    await mongoose.connect(process.env.MONGODB_URL)
    const result = await UserModel.updateMany(
        {},
        { $unset: { credits: "", isCreditAvailable: "" } }
    )
    console.log(`Removed legacy credit fields from ${result.modifiedCount} user accounts.`)
} catch (error) {
    console.error("Could not remove legacy credit fields:", error.message)
    process.exitCode = 1
} finally {
    await mongoose.disconnect()
}
