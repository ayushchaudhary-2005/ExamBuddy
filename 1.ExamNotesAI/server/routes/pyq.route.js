import express from "express"
import isAuth from "../middleware/isAuth.js"
import { generateQuestions, loadMoreQuestions } from "../controllers/generate.controller.js"

const pyqRouter = express.Router()

// Search the stored PYQ collection and return the matching questions to the client.
pyqRouter.post("/search", isAuth, generateQuestions)
pyqRouter.post("/more", isAuth, loadMoreQuestions)

export default pyqRouter
