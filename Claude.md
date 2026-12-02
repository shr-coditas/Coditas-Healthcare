# Healthcare Document Intelligence Harness

## 1. Project Overview

Build a learning-oriented AI agent harness for the US healthcare domain.

The initial goal is deliberately narrow:

Accept healthcare lab reports in PDF, JPG, JPEG and PNG formats, extract their contents, detect and redact sensitive information (PHI), and generate validated structured JSON output.

This project is intended to help understand how reliable AI agent harnesses are designed and implemented. It is not intended to be a fully production-ready healthcare platform.

The architecture should be modular enough to evolve into a system that could eventually be evaluated for organisational and healthcare-client use cases.

## 2. Scope and Priorities

### MVP features

1. Upload PDF and image documents.
2. Validate file type, size and content.
3. Extract text using PDF parsing and OCR.
4. Detect and redact Protected Health Information (PHI).
5. Extract lab report information using an LLM-powered extraction component.
6. Generate structured JSON using a predefined schema.
7. Validate extracted information using deterministic rules.
8. Display extracted information in a React dashboard.
9. Allow users to review, correct and approve extracted results.
10. Maintain document processing history and basic audit trails.

### Out of Scope

Do not implement the following in the initial MVP:

- Processing every type of healthcare document.
- Diagnosis or treatment recommendations.
- Clinical decision support.
- Medical summarisation.
- RAG or vector databases.
- Multi-agent orchestration.
- Complex distributed infrastructure.
- EHR integrations.
- Production authentication and enterprise RBAC.
- Automated medical decision-making.

Do not expand the scope without first discussing the requirement and its impact.

## 3. Core Engineering Principles

- Prefer simple, maintainable and modular solutions.
- Use deterministic Python functions wherever LLM reasoning is unnecessary.
- Never use an LLM when a reliable conventional tool can solve the problem.
- Keep the LLM responsible for bounded extraction tasks.
- Never assume LLM output is correct.
- Validate every structured output.
- Preserve source information and traceability.
- Never invent missing medical information.
- Represent unavailable or uncertain values explicitly.
- Maintain separation between document ingestion, OCR, redaction, extraction and validation.
- Keep all LLM-specific code in one module (`agent/llm_client.py`) so the provider can be refactored later; do not build multi-provider support in the MVP.
- Avoid premature abstractions and unnecessary infrastructure.

## 4. Healthcare Safety and Guardrails

Treat all uploaded documents as untrusted input.

Implement appropriate safeguards for:

- PHI detection and redaction.
- Prompt injection within uploaded documents.
- Malformed or unsupported files.
- Excessively large files and resource exhaustion.
- Invalid LLM responses.
- Hallucinated values.
- Missing or ambiguous information.
- Unauthorized access to original documents.
- Accidental PHI exposure in application logs.

Never send unredacted documents or PHI to an external LLM provider.

Use synthetic healthcare documents and synthetic patient information during development and testing.

Preserve original documents separately from redacted derivatives.

Implement redaction as an independently testable component. Verify that sensitive information cannot be recovered from the redacted output.

Do not claim HIPAA compliance. Treat HIPAA requirements as architectural and security considerations that require separate professional assessment before any real-world deployment.

## 5. Agent Harness Architecture

Build the harness incrementally.

Explore and introduce the following concepts when they provide actual value:

- Agents
- Tools
- Hooks
- Skills
- Rules
- Guardrails
- Context management
- Execution loops
- Subagents
- MCP servers
- Feedback mechanisms
- Observability
- Evaluation

Do not introduce these components merely for architectural complexity.

The initial extraction workflow should use one bounded agent with explicitly defined tools.

Keep deterministic operations outside the agent.

Every tool should have:
- A clearly defined responsibility.
- Typed input and output.
- Validation.
- Error handling.
- Appropriate logging.
- Explicit execution permissions.

The execution loop should support:
- Input validation.
- Tool selection and execution.
- Output validation.
- Bounded retries.
- Failure handling.
- Execution trace recording.

## 6. Model Strategy

This is a cost-conscious learning project.

Use inexpensive models initially.

Do not compensate for weaker models by blindly adding more agent calls.

Instead:

- Keep prompts focused.
- Provide clear extraction schemas.
- Use deterministic preprocessing.
- Provide relevant context only.
- Validate outputs programmatically.
- Retry only when justified.
- Track token consumption and processing cost.
- Benchmark alternative models using the same evaluation dataset.

The MVP uses one direct Groq integration in `agent/llm_client.py`, with no base class, registry or provider switch. Only the model name is configuration, so different models on that provider can be evaluated without changing business logic. Extract a provider interface only if a second provider is ever required.

## 7. Database Design

Use PostgreSQL.

Design the database around separate responsibilities:

- Documents
- Processing runs
- Extracted results
- Redaction records
- Review feedback
- Agent execution events

Avoid storing unnecessary copies of sensitive information.

Store original documents separately from extracted and redacted content.

Use appropriate relationships, constraints, indexes and timestamps.

Document important database design decisions.

## 8. Frontend

Use React and TypeScript.

Build a clean dashboard that allows users to:

- Upload documents.
- View processing status.
- View extracted information.
- Inspect validation warnings.
- Review redaction status.
- Correct extracted fields.
- Approve or reject results.
- Inspect processing history.

Prioritise usability and visibility into what the harness is doing over visual complexity.

## 9. Observability

The system should make agent execution understandable.

Track:

- Document processing stages.
- Tool invocations.
- Agent execution steps.
- Model and provider used.
- Token usage.
- Processing duration.
- Validation failures.
- Retry attempts.
- Extraction quality.
- Errors and failure reasons.

Never include raw PHI or other sensitive data in ordinary logs or traces.

## 10. Spec-Driven Development

Follow Spec-Driven Development (SDD).

Specifications are the source of truth for implementation.

Before implementing a feature:

1. Understand the requirement.
2. Review the existing specifications.
3. Identify affected components.
4. Document functional and non-functional requirements.
5. Define acceptance criteria.
6. Identify edge cases and failure scenarios.
7. Define the testing strategy.
8. Update the specification before implementation.

Implement features in small, independently verifiable increments.

Do not implement multiple milestones simultaneously.

If a requirement is ambiguous, ask for clarification instead of making significant architectural assumptions.

## 11. Testing Requirements

Testing is mandatory.

Use Pytest for backend testing.

Include:

- Unit tests.
- Integration tests.
- API tests.
- OCR and parsing tests.
- PHI detection and redaction tests.
- LLM output validation tests.
- Agent execution tests.
- Error-handling tests.
- End-to-end workflow tests.

Maintain a sample dataset of synthetic healthcare documents with manually verified expected outputs.

Measure extraction accuracy rather than relying on whether the application appears to work.

Include negative tests and edge cases.

Manually test every milestone through the dashboard.

Never claim that a feature works without running the relevant tests.

## 12. Development and Communication Rules

Act as a senior engineer and technical mentor.

The developer is experienced in application development but is learning AI agent harness architecture and healthcare document processing.

Explain unfamiliar concepts in plain English.

When proposing an architectural decision:

- Explain what it does.
- Explain why it is needed.
- Explain alternatives.
- Explain the trade-offs.
- Avoid unnecessary jargon.
- Use small examples where helpful.

Do not blindly follow suggested implementations if a simpler or safer solution exists.

Challenge unnecessary complexity and explain your reasoning.

Before adding a dependency, explain why it is needed.

Do not silently change specifications, database schemas or architectural decisions.

Keep README and technical documentation updated as implementation evolves.

## 13. Definition of Done

A feature is complete only when:

- Its specification is updated.
- Its implementation is complete.
- Relevant automated tests pass.
- Important edge cases are covered.
- Manual testing has been performed where applicable.
- Errors are handled appropriately.
- Security and PHI implications are considered.
- Documentation is updated.

The priority is correctness, explainability, testability and learning — not the number of features implemented.