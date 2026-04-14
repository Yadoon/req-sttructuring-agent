# Requirement Structuring Agent Demo Notes

## One-Line Summary
Turn策划写出来的自然语言需求 into a session-based, structured requirement workflow that can be refined over multiple rounds and later used for test generation.

## What This Demo Shows
- A multi-turn agent experience instead of one-shot parsing.
- Structured extraction with `SourceFact`, `DerivedLogic`, and `TestCase`.
- A session API that keeps context across turns.
- A lightweight static frontend for local testing.
- Loading state, draft recovery, session switching, and archive management.

## 3-Minute Talk Track

### 1. Problem
Planning documents are usually long and incomplete. A one-shot parser can easily confuse facts, inferred rules, and test scenarios.

### 2. Core Idea
We split the workflow into three layers:
- `SourceFact` keeps evidence-backed statements.
- `DerivedLogic` keeps rules inferred from facts.
- `TestCase` keeps executable scenarios derived from logic.

### 3. Interaction Model
Instead of sending a single request, the user works through a session:
- create a session with the first requirement draft
- receive a first round of extraction and missing-field questions
- send follow-up answers in the same session
- continue refining until the result is complete enough

### 4. Product Experience
The frontend is intentionally minimal:
- left sidebar for recent sessions
- center input area for initial and follow-up text
- right side for structured JSON output
- loading overlay during slow model calls

### 5. Value
This turns requirement analysis into a memory-backed agent flow:
- less manual整理
- fewer fact/rule mixups
- better traceability
- easier test-case generation later

## PPT Structure

### Slide 1: Title
- `Requirement Structuring Agent`
- Subtitle: `From natural language planning docs to structured, testable requirement inputs`

### Slide 2: Why This Exists
- Planning docs are long
- Important rules are often buried in prose
- One-shot parsing is fragile
- Multi-turn refinement is more reliable

### Slide 3: Architecture
- User / Planner
- Static frontend
- Session API
- Structured conversation
- Structuring engine
- LLM extraction and question planning
- Structured requirement document

### Slide 4: Data Model
- `SourceFact`
- `DerivedLogic`
- `TestCase`
- `PromptContext`
- `ExtractionResult`
- `QuestionPlan`
- `ValidationResult`

### Slide 5: Demo Flow
- create a session
- inspect extracted result
- answer follow-up questions
- switch sessions
- archive or restore local session cards

### Slide 6: Why It Matters
- turns static docs into a conversational workflow
- supports incremental refinement
- keeps structured output auditable
- runs locally on a single workstation

## Suggested Horizontal Flow Diagram
```text
Planner/User
   |
   v
Paste requirement draft
   |
   v
Static Frontend
   |
   v
Create Session
   |
   v
Session Manager
   |
   v
StructuredConversation
   |
   v
StructuringEngine
   |
   v
LLM extraction + question planning
   |
   v
RequirementDocument
```

## Suggested Demo Script
1. Open the static frontend.
2. Paste a long planning document.
3. Create a new session.
4. Show the returned `skill_name`, `document`, and `question_plan`.
5. Add a follow-up rule or boundary condition.
6. Send the message and show the refined output.
7. Switch to another session from the sidebar.
8. Show draft recovery and archived-session handling.

## Common Q&A

### Why not one-shot output?
Because planning docs are incomplete and the system needs to ask follow-up questions before generating useful test inputs.

### Why split facts and logic?
Because rules are often inferred from multiple facts, and keeping them separate improves traceability and test coverage.

### Why session-based?
Because the workflow is inherently conversational and needs memory.

### Why a static frontend?
Because this is a demo and a thin UI keeps the focus on the agent flow.

## Closing Line
We are not building a simple parser. We are building a requirement-analysis agent that can ask, refine, and converge on a structured requirement document.
