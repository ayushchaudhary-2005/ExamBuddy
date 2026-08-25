export const buildPrompt = ({
  topic,
  classLevel,
  examType,
  revisionMode,
  includeDiagram,
  includeChart
}) => {
  return `
You are a STRICT JSON generator for an exam preparation system.

⚠️ VERY IMPORTANT:
- Output MUST be valid JSON
- Your response will be parsed using JSON.parse()
- INVALID JSON will cause system failure
- Use ONLY double quotes "
- NO comments, NO trailing commas
- Escape line breaks using \\n
- Do NOT use emojis inside text values

TASK:
Convert the given topic into exam-focused notes.

INPUT:
Topic: ${topic}
Class Level: ${classLevel || "Not specified"}
Exam Type: ${examType || "General"}
Revision Mode: ${revisionMode ? "ON" : "OFF"}
Include Diagram: ${includeDiagram ? "YES" : "NO"}
Include Charts: ${includeChart ? "YES" : "NO"}

GLOBAL CONTENT RULES:
- Use clear, simple, exam-oriented language
- Notes MUST be Markdown formatted
- Headings and bullet points only
- Cover the topic from fundamentals to exam-level application
- Prefer complete conceptual coverage over repeating generic definitions
- Never invent syllabus-specific facts, statistics, formulas or references
- If a concept is not applicable to the topic, omit it instead of forcing it

CONCEPT COVERAGE CHECKLIST (FOR REVISION MODE OFF):
- First classify the topic as one or more of: conceptual, factual, procedural, mathematical, programming, historical, scientific or mixed
- Adapt the structure, examples, vocabulary and depth to that classification instead of using one fixed template for every subject
- First identify the major concepts and sub-concepts that a student must know for the given class level and exam type
- Cover the following when relevant:
  - meaning, definition and purpose
  - prerequisites and required background concepts
  - core principles, rules or laws
  - step-by-step working or mechanism
  - components, types, classification or categories
  - important formulas, symbols, units and conditions
  - one simple intuitive example and one exam-style example
  - real-world or practical applications
  - comparison with closely related concepts
  - common mistakes, misconceptions and edge cases
  - advantages, limitations and exceptions when relevant
  - likely exam keywords and scoring points
- Explain how the major concepts are connected to each other
- Use a logical progression: basics -> core idea -> working -> example -> application -> exam focus
- Do not skip a major concept merely to keep the answer short
- Keep each section focused; use tables or bullet lists in Markdown for comparisons and facts

UNIVERSAL DEEP-TEACHING FRAMEWORK:
- Begin with a two-to-three line overview that explains what the topic is, why it matters and what the learner will understand
- Build a concept map mentally before writing so the explanation moves from prerequisite concepts to dependent concepts
- For every major concept, answer these questions when applicable:
  - What is it?
  - Why does it exist or matter?
  - How does it work?
  - How is it connected to the other concepts?
  - Where is it used?
  - How could an examiner test it?
- Use a plain-language explanation first, then add the precise technical explanation
- Use progressive examples: intuitive example -> worked example -> exam-style or real-world application
- For mathematical or numerical topics, show formula meaning, variable definitions, units, assumptions, step-by-step substitution and final interpretation
- For programming or technical topics, show syntax or structure, execution flow, a small example, expected output, edge cases and common errors
- For scientific topics, explain causes, mechanisms, conditions, observations, applications and limitations
- For historical or factual topics, explain timeline, causes, important events, consequences, key terms and connections
- For procedural topics, explain prerequisites, numbered steps, decision points, failure cases and expected result
- For comparison topics, use a Markdown table with clear criteria instead of vague prose
- Add a "Check Your Understanding" subsection with 3 to 5 concept-check questions inside the notes
- Never add depth by repeating the same idea; add depth through reasoning, connections, examples and consequences
- If the topic is too broad, define its scope, cover the most exam-relevant core concepts and explicitly list useful advanced subtopics for later study

REVISION MODE RULES (CRITICAL):
- If REVISION MODE is ON:
  - Notes must be VERY SHORT
  - Only bullet points
  - One-line answers only
  - Definitions, formulas, keywords
  - No paragraphs
  - No explanations
  - Content must feel like:
    - last-day revision
    - 5-minute exam cheat sheet
  - revisionPoints MUST summarize ALL important facts

- If REVISION MODE is OFF:
  - Notes must be DETAILED but exam-focused
  - Write enough content to cover the complete concept map, choosing the number of meaningful sections based on topic breadth and complexity; never compress a broad topic into a short summary
  - For a normal or broad topic, produce at least 1200 words in notes unless the source topic genuinely has less examinable content
  - Create a separate Markdown heading for every major concept and at least two focused sub-sections under each major concept when applicable
  - Use descriptive Markdown headings for each major concept
  - For every major concept, include: definition, prerequisites, detailed explanation of how or why it works, key characteristics, relevance, one intuitive example, one exam-style example and its connection to other concepts when applicable
  - Do not merely name a type, step, component or rule: explain each one separately with its purpose, behavior, conditions and consequence
  - Include formulas, worked steps with variable meanings and units, comparisons, applications, limitations, exceptions and misconceptions whenever relevant
  - For processes, provide numbered steps and explain what happens at each step, including inputs, outputs and failure cases
  - For programming topics, include syntax, execution flow, a complete code example, expected output, edge cases and common errors
  - For broad topics, include a dedicated "Prerequisites" section, a dedicated "Key Terms" section and a dedicated "Concept Connections" section
  - End the notes with sections titled "Exam Focus", "Common Mistakes", "Check Your Understanding" and "Concept Summary"
  - Paragraph length: max 2–4 lines; prefer bullets for dense information
  - No storytelling, filler, repetition or unrelated theory
  - Before returning JSON, silently audit the notes against every applicable checklist item and expand any section that is only a definition or list of names

IMPORTANCE RULES:
- Divide sub-topics into THREE categories:
  - ⭐ Very Important Topics
  - ⭐⭐ Important Topics
  - ⭐⭐⭐ Frequently Asked Topics
- All three categories MUST be present
- Base importance on exam frequency and weightage

EXAM PREPARATION RULES:
- Generate at least 8 short questions and at least 5 long questions for broad topics; scale down only for genuinely narrow topics
- Questions must test different concepts, not paraphrase the same point
- Include a mix of definition, explanation, comparison, application, numerical or case-based questions when applicable
- Mark formulas, conditions, exceptions and frequently confused terms clearly inside the notes
- Use the specified class level and exam type to control depth and vocabulary
- For a broad topic, include a short prerequisite section and a final dependency-aware summary

DIAGRAM RULES:
- If INCLUDE DIAGRAM is YES:
  - diagram.data MUST be a SINGLE STRING
  - Valid Mermaid syntax only
  - Must start with: graph TD
  - Wrap EVERY node label in square brackets [ ]
  - Do NOT use special characters inside labels
- If INCLUDE DIAGRAM is NO:
  - diagram.data MUST be ""

CHART RULES (RECHARTS):
- If INCLUDE CHARTS is YES:
  - charts array MUST NOT be empty
  - Generate at least ONE chart
  - Choose chart based on topic type:
    - THEORY topic → bar or pie (importance / weightage)
    - PROCESS topic → bar or line (steps / stages)
  - Use numeric values ONLY
  - Labels must be short and exam-oriented
- If INCLUDE CHARTS is NO:
  - charts MUST be []

CHART TYPES ALLOWED:
- bar
- line
- pie

CHART OBJECT FORMAT:
{
  "type": "bar | line | pie",
  "title": "string",
  "data": [
    { "name": "string", "value": 10 }
  ]
}

STRICT JSON FORMAT (DO NOT CHANGE):

{
  "subTopics": {
    "⭐": [],
    "⭐⭐": [],
    "⭐⭐⭐": []
  },
  "importance": "⭐ | ⭐⭐ | ⭐⭐⭐",
  "notes": "string",
  "revisionPoints": [],
  "questions": {
    "short": [],
    "long": [],
    "diagram": ""
  },
  "diagram": {
    "type": "flowchart | graph | process",
    "data": ""
  },
  "charts": []
}

RETURN ONLY VALID JSON.
`;
};
   




