# LangGraph Workflow Architecture

This document describes the **actual compiled LangGraph workflow** implemented in the AI Mock Interview Simulator backend (`app/graph/builder.py`).

---

## 1. Generated Artifacts

The following visualization artifacts have been generated directly from the compiled graph:

| File | Type | Description |
| :--- | :--- | :--- |
| [`workflow_graph.png`](./workflow_graph.png) | PNG Image | Rendered raster visualization generated directly by LangGraph's compiled `get_graph().draw_mermaid_png()`. |
| [`workflow_graph.mmd`](./workflow_graph.mmd) | Mermaid | Raw Mermaid syntax generated directly by LangGraph's compiled `get_graph().draw_mermaid()`. |
| [`workflow_graph_annotated.mmd`](./workflow_graph_annotated.mmd) | Mermaid | Annotated Mermaid diagram with explicit routing conditions, subgraphs, and parallel branch annotations. |

---

## 2. Visual Workflow Diagram

```mermaid
flowchart TD
    classDef startEnd fill:#4f46e5,stroke:#3730a3,stroke-width:2px,color:#ffffff,font-weight:bold
    classDef initNode fill:#e0e7ff,stroke:#6366f1,stroke-width:2px,color:#1e1b4b
    classDef routerNode fill:#fef3c7,stroke:#f59e0b,stroke-width:2px,color:#78350f
    classDef parallelNode fill:#ecfdf5,stroke:#10b981,stroke-width:2px,color:#064e3b
    classDef mergeNode fill:#d1fae5,stroke:#059669,stroke-width:2px,color:#064e3b
    classDef handlerNode fill:#f1f5f9,stroke:#64748b,stroke-width:2px,color:#0f172a
    classDef terminalNode fill:#fee2e2,stroke:#ef4444,stroke-width:2px,color:#7f1d1d

    START(["__start__"]):::startEnd
    END(["__end__"]):::startEnd

    subgraph InitializationFlow ["1. Session Initialization Path"]
        initialize_session["initialize_session\n(Validates session state)"]:::initNode
        load_interview_plan["load_interview_plan\n(Loads competencies & questions)"]:::initNode
        select_first_question["select_first_question\n(Sets active question index 0)"]:::initNode
    end

    subgraph ExecutionFlow ["2. Interaction & Intent Path"]
        classify_intent{"classify_intent\n(Evaluates candidate utterance)"}:::routerNode
        dispatch_answer["dispatch_answer\n(Fan-out coordinator)"]:::parallelNode
    end

    subgraph ParallelEvaluation ["3. Parallel Evaluation Branch (Fan-Out / Fan-In)"]
        direction TB
        evaluate_technical["evaluate_technical\n(Assesses technical depth & correctness)"]:::parallelNode
        evaluate_communication["evaluate_communication\n(Assesses clarity & structure)"]:::parallelNode
        merge_evaluations["merge_evaluations\n(Fan-in: joins scores & feedback)"]:::mergeNode
    end

    subgraph OptimizationFlow ["4. Score Optimization & Progression"]
        score_optimizer{"score_optimizer\n(Analyzes score vs threshold)"}:::routerNode
        generate_follow_up["generate_follow_up\n(Constructs targeted drill-down question)"]:::handlerNode
        proceed_next_question["proceed_next_question\n(Increments index & updates status)"]:::handlerNode
    end

    subgraph ExceptionHandlers ["5. Intent Handlers"]
        handle_hint["handle_hint\n(Retrieves hint without advancing)"]:::handlerNode
        handle_clarification["handle_clarification\n(Rephrases question without advancing)"]:::handlerNode
        handle_skip["handle_skip\n(Marks question skipped & advances)"]:::handlerNode
        handle_end["handle_end\n(Flags session for early completion)"]:::handlerNode
    end

    subgraph CompletionFlow ["6. Final Synthesis"]
        generate_final_report["generate_final_report\n(Generates comprehensive evaluation)"]:::terminalNode
    end

    %% Entry Routing
    START -. "candidate_answer is empty\n(Initial start)" .-> initialize_session
    START -. "candidate_answer is present\n(Candidate message)" .-> classify_intent

    %% Initialization Transitions
    initialize_session --> load_interview_plan
    load_interview_plan --> select_first_question
    select_first_question --> END

    %% Intent Routing Branches
    classify_intent -. "intent == ANSWER" .-> dispatch_answer
    classify_intent -. "intent == HINT" .-> handle_hint
    classify_intent -. "intent == UNCLEAR" .-> handle_clarification
    classify_intent -. "intent == SKIP" .-> handle_skip
    classify_intent -. "intent == END" .-> handle_end

    %% Parallel Evaluation Fan-out
    dispatch_answer ==> evaluate_technical
    dispatch_answer ==> evaluate_communication

    %% Parallel Evaluation Fan-in
    evaluate_technical ==> merge_evaluations
    evaluate_communication ==> merge_evaluations
    merge_evaluations --> score_optimizer

    %% Optimizer Decision Routing
    score_optimizer -. "score < threshold AND follow_ups < max\n(ASK_TARGETED_FOLLOW_UP)" .-> generate_follow_up
    score_optimizer -. "score >= threshold OR follow_ups >= max\n(PROCEED_TO_NEXT_QUESTION)" .-> proceed_next_question

    %% Non-advancing Handlers return to candidate
    generate_follow_up --> END
    handle_hint --> END
    handle_clarification --> END

    %% Question Progression Completion Routing
    proceed_next_question -. "current_index >= total_questions\n(interview_status == completed)" .-> generate_final_report
    proceed_next_question -. "has more questions\n(end)" .-> END

    handle_skip -. "current_index >= total_questions\n(interview_status == completed)" .-> generate_final_report
    handle_skip -. "has more questions\n(end)" .-> END

    %% Termination Path
    handle_end --> generate_final_report
    generate_final_report --> END
```

---

## 3. Implemented Nodes & Roles

The compiled `StateGraph(InterviewState)` contains **16 operational nodes** plus `__start__` and `__end__`:

| # | Node Name | Implementation Source | Operational Role |
| :--- | :--- | :--- | :--- |
| 1 | `initialize_session` | `app.graph.nodes.initialize` | Initializes interview state from database session data. |
| 2 | `load_interview_plan` | `app.graph.nodes.initialize` | Validates and attaches the structured interview plan and questions. |
| 3 | `select_first_question` | `app.graph.nodes.initialize` | Sets `current_question_index = 0` and formats initial opening turn. |
| 4 | `classify_intent` | `app.graph.nodes.execution` | Invokes `IntentClassifier` to classify candidate utterance (`ANSWER`, `HINT`, `UNCLEAR`, `SKIP`, `END`). |
| 5 | `dispatch_answer` | `app.graph.builder` | Synchronization fan-out node triggering parallel evaluation branches. |
| 6 | `evaluate_technical` | `app.graph.nodes.evaluation` | Parallel branch: evaluates technical accuracy, depth, missing concepts, and misconceptions (0–10). |
| 7 | `evaluate_communication` | `app.graph.nodes.evaluation` | Parallel branch: evaluates clarity, structure, articulation, and problem-solving explanation (0–10). |
| 8 | `merge_evaluations` | `app.graph.nodes.evaluation` | Fan-in synchronization barrier: joins evaluations and computes the composite average score. |
| 9 | `score_optimizer` | `app.graph.nodes.evaluation` | Decides whether to trigger a targeted follow-up question or proceed to the next question. |
| 10 | `generate_follow_up` | `app.graph.nodes.execution` | Generates a targeted follow-up question addressing missing concepts or ambiguities. |
| 11 | `proceed_next_question` | `app.graph.nodes.execution` | Records question result, resets follow-up counters, and increments `current_question_index`. |
| 12 | `handle_hint` | `app.graph.nodes.execution` | Provides progressive guidance without giving away the direct answer; does not advance question. |
| 13 | `handle_clarification` | `app.graph.nodes.execution` | Rephrases the question or resolves ambiguous prompts; does not advance question. |
| 14 | `handle_skip` | `app.graph.nodes.execution` | Records question as skipped with score 0.0 and advances to the next question. |
| 15 | `handle_end` | `app.graph.nodes.execution` | Handles candidate request to conclude interview early; marks session for final reporting. |
| 16 | `generate_final_report` | `app.graph.nodes.execution` | Invokes `ReportGenerator` to synthesize overall scores, radar/competency metrics, strengths, and study plan. |

---

## 4. Conditional Routing & Decision Logic

All branching edges use pure decision functions defined in `app/graph/routing/routing.py` and `app/graph/builder.py`:

### A. Graph Entry Router (`route_entry_point`)
- **Source**: `__start__`
- **Logic**:
  - If `candidate_answer` is present: routes to **`classify_intent`** (conversation turn processing).
  - If `candidate_answer` is absent: routes to **`initialize_session`** (session setup and initial prompt retrieval).

### B. Intent Router (`route_by_intent`)
- **Source**: `classify_intent`
- **Logic**:
  - `intent == "ANSWER"` $\rightarrow$ **`dispatch_answer`**
  - `intent == "HINT"` $\rightarrow$ **`handle_hint`**
  - `intent == "UNCLEAR"` $\rightarrow$ **`handle_clarification`**
  - `intent == "SKIP"` $\rightarrow$ **`handle_skip`**
  - `intent == "END"` $\rightarrow$ **`handle_end`**

### C. Optimizer Decision Router (`route_by_optimizer_decision`)
- **Source**: `score_optimizer`
- **Logic**:
  - If `average_score < FOLLOW_UP_SCORE_THRESHOLD` (default 6.0) AND `follow_up_count < MAX_FOLLOW_UPS_PER_QUESTION` (default 2):
    $\rightarrow$ **`generate_follow_up`**
  - Else (score is passing or follow-up limit reached):
    $\rightarrow$ **`proceed_next_question`**

### D. Interview Completion Router (`route_by_interview_completion`)
- **Sources**: `proceed_next_question`, `handle_skip`
- **Logic**:
  - If `interview_status == "completed"` (`current_question_index >= total_questions`):
    $\rightarrow$ **`generate_final_report`**
  - If more questions remain:
    $\rightarrow$ **`__end__`** (returns the new active question to the candidate and awaits their next response).

---

## 5. Parallel Execution & Fan-Out / Fan-In

The graph executes technical and communication evaluation independently and in parallel:

```
                  ┌───► evaluate_technical ─────────┐
dispatch_answer ──┤                                 ├──► merge_evaluations
                  └───► evaluate_communication ─────┘
```

1. **`dispatch_answer`** serves as the parallel split point.
2. **`evaluate_technical`** and **`evaluate_communication`** are dispatched concurrently by LangGraph.
3. **`merge_evaluations`** acts as the join/barrier synchronization node. It receives updates from both branches via `InterviewState`, combines the structured dictionaries, computes the unified average score, and produces the `MergedEvaluation`.

---

## 6. Multi-Turn Loops & Checkpointing

LangGraph workflows in conversational applications terminate at `__end__` when waiting for human input. Multi-turn looping occurs through thread checkpointing:

1. **Turn Execution**:
   - The user submits an answer $\rightarrow$ `Orchestrator.process_message()` passes `candidate_answer` and the session's `thread_id`.
   - The graph classifies intent, evaluates in parallel, optimizes, and terminates at `__end__` returning the response message.
2. **State Persistence**:
   - PostgreSQL checkpointer (`PostgresSaver`) records the current node outputs, question index, and conversation history.
3. **Turn Resumption**:
   - When the candidate answers the next question or follow-up, the graph resumes with the saved checkpoint and executes the next evaluation turn.

---

## 7. How to View Diagram Files in VS Code

### Option 1: Viewing the Rendered PNG (`workflow_graph.png`)
1. Open VS Code.
2. In the Explorer pane (left sidebar), expand `docs/workflow/`.
3. Click on **`workflow_graph.png`**.
4. VS Code's built-in image viewer will display the complete high-resolution diagram.

### Option 2: Viewing the Mermaid Markdown Preview (`README.md`)
1. Open `docs/workflow/README.md` in VS Code.
2. Press **`Ctrl+Shift+V`** (Windows/Linux) or **`Cmd+Shift+V`** (macOS) to open the Markdown Preview.
3. Alternatively, click the **Open Preview to the Side** icon (split window with magnifying glass) in the top right corner of the editor.
4. VS Code natively renders Mermaid blocks inside markdown previews.

### Option 3: Viewing Raw Mermaid Files (`.mmd`)
To view `workflow_graph.mmd` or `workflow_graph_annotated.mmd` directly with real-time live preview, you can use any of the popular VS Code extensions:
- **Markdown Preview Mermaid Support** (by Matt Bierner)
- **Mermaid Preview** (by vstirbu)
- **Mermaid Chart** (official extension)
