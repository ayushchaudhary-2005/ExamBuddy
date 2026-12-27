import express from "express"
import isAuth from "../middleware/isAuth.js"
import { generateQuestions, loadMoreQuestions } from "../controllers/generate.controller.js"
import { getMyNotes, getSingleNotes } from "../controllers/notes.controller.js"



const notesRouter = express.Router()


notesRouter.post("/generate-questions", isAuth, generateQuestions)
notesRouter.post("/load-more-questions", isAuth, loadMoreQuestions)
notesRouter.get("/getnotes", isAuth,getMyNotes)
notesRouter.get("/:id" , isAuth , getSingleNotes)

export default notesRouter