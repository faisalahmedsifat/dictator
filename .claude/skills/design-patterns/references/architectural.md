# Architectural Patterns

Higher-level patterns that govern how entire systems and services are structured.

---

## Repository

**Problem:** Business logic is directly coupled to data access (raw SQL, ORM calls scattered everywhere). Changes to the DB schema ripple through all your business code.

**Structure:**
```
// Business logic never touches DB directly
interface WorkflowRepository {
  findById(id: string): Workflow
  findByUserId(userId: string): Workflow[]
  save(workflow: Workflow): void
  delete(id: string): void
}

// Implementation is swappable (Postgres, in-memory for tests, etc.)
class PostgresWorkflowRepository implements WorkflowRepository { ... }
class InMemoryWorkflowRepository implements WorkflowRepository { ... }

// Service uses the interface, not the implementation
class WorkflowService {
  constructor(private repo: WorkflowRepository) {}
  
  getWorkflow(id: string) {
    const workflow = this.repo.findById(id)
    if (!workflow) throw new NotFoundError()
    return workflow
  }
}
```

**When to use:**
- Any service that persists data
- When you want testable business logic (inject InMemory repo in tests)
- When you might change DB or ORM later

**When NOT to use:**
- Simple CRUD with no business logic — a direct ORM call is fine
- Scripts or one-off tools — abstraction overhead isn't worth it

---

## Service Layer

**Problem:** Business logic leaks into controllers/handlers (too much logic in route handlers) or into data models (too much logic in DB models).

**Structure:**
```
// Controller: only handles HTTP concerns
async function runWorkflowHandler(req, res) {
  const result = await workflowService.run(req.body.workflowId, req.user)
  res.json(result)
}

// Service Layer: all business logic lives here
class WorkflowService {
  async run(workflowId: string, user: User): Promise<RunResult> {
    const workflow = await this.repo.findById(workflowId)
    this.authService.assertCanRun(user, workflow)
    await this.quotaService.consume(user)
    return this.executor.run(workflow)
  }
}
```

**When to use:**
- Any application with non-trivial business logic
- When the same logic needs to be called from multiple entry points (HTTP + queue + CLI)
- Standard practice for production services

**When NOT to use:**
- Genuinely trivial apps (CRUD with no rules) — adds layers with no benefit

---

## CQRS (Command Query Responsibility Segregation)

**Problem:** Read and write operations have different performance, scaling, and complexity needs. Mixing them in one model creates trade-offs.

**Structure:**
```
// Commands (writes) — optimized for consistency and validation
class CreateWorkflowCommand { ... }
class RunWorkflowCommand { ... }

// Queries (reads) — optimized for performance, can use different data stores
class GetWorkflowQuery { returns: WorkflowDTO }
class ListWorkflowRunsQuery { returns: RunSummary[] }

// Separate handlers
class WorkflowCommandHandler { handle(cmd: CreateWorkflowCommand) { ... } }
class WorkflowQueryHandler { handle(query: GetWorkflowQuery) { ... } }
```

**When to use:**
- High-read, low-write systems (reads can use a read replica or cache)
- Complex domains where write validation and read projection differ significantly
- Event sourcing systems

**When NOT to use:**
- Simple CRUD — massive overkill, two models for no reason
- Small teams where the added complexity has no payoff

---

## Event-Driven Architecture

**Problem:** Services are tightly coupled — Service A directly calls Service B and C, creating a fragile dependency web.

**Structure:**
```
// Instead of:
triggerService.call(executorService.run(workflow))

// Events flow through a bus:
eventBus.emit('workflow.triggered', { workflowId, userId, payload })

// Executor subscribes independently:
eventBus.on('workflow.triggered', async (event) => {
  await executor.run(event.workflowId)
  eventBus.emit('workflow.completed', { runId, output })
})
```

**Real example (Tensorify):** Hooks ingress emits `hook.received` → executor picks it up → emits `run.completed` → billing service records usage. No direct coupling.

**When to use:**
- Multiple services need to react to the same event
- You want services to be independently deployable and scalable
- Async workflows where immediate response isn't required

**When NOT to use:**
- Simple request-response flows — adds async complexity for no gain
- When you need strong consistency (events can arrive out of order)
- Small monoliths — over-engineering for the scale

---

## Plugin / Extension Pattern

**Problem:** You want third parties (or users) to extend your system without modifying your core code.

**Structure:**
```
// Core defines the contract
interface Plugin {
  name: string
  version: string
  execute(context: ExecutionContext): Promise<PluginOutput>
  teardown?(): Promise<void>
}

// Registry holds plugins
class PluginRegistry {
  private plugins = new Map<string, Plugin>()
  
  register(plugin: Plugin) {
    this.plugins.set(plugin.name, plugin)
  }
  
  get(name: string): Plugin {
    const plugin = this.plugins.get(name)
    if (!plugin) throw new PluginNotFoundError(name)
    return plugin
  }
}

// Canonical and user plugins both implement the same interface
class HttpPlugin implements Plugin { ... }
class PostgresPlugin implements Plugin { ... }
class UserCustomPlugin implements Plugin { ... }
```

**Real example (Tensorify):** All 12 canonical plugins implement `Plugin`. User-defined plugins implement the same interface. The workflow runner doesn't know or care which plugins it's running.

**When to use:**
- Platform products where users/third parties extend functionality
- When you have a growing set of integrations that all do "the same thing differently"
- CLI tools, IDEs, workflow engines

**When NOT to use:**
- Internal code where you control all implementations — just add to the interface directly

---

## Pipeline Pattern

**Problem:** Data goes through a series of sequential transformations, each step passing its output as the next step's input.

**Structure:**
```
interface PipelineStep<T, U> {
  process(input: T): U
}

class Pipeline<T> {
  private steps: PipelineStep<any, any>[] = []
  
  pipe(step: PipelineStep<any, any>): this {
    this.steps.push(step)
    return this
  }
  
  run(input: T): any {
    return this.steps.reduce((acc, step) => step.process(acc), input)
  }
}

// Usage:
const result = new Pipeline()
  .pipe(new ValidateInputStep())
  .pipe(new ParseWorkflowStep())
  .pipe(new ResolvePluginsStep())
  .pipe(new ExecuteStep())
  .pipe(new FormatOutputStep())
  .run(rawInput)
```

**When to use:**
- Data transformation sequences (ETL, request processing, code compilation)
- When each step is independently testable
- When steps might be reordered, added, or removed

**When NOT to use:**
- Non-linear flows (branching, merging) — use a DAG or workflow engine instead

---

## Saga Pattern

**Problem:** A distributed transaction spans multiple services. If one step fails, you need to compensate (roll back) the previous steps.

**Structure:**
```
class RunWorkflowSaga {
  steps = [
    { execute: () => billing.reserve(user),      compensate: () => billing.release(user) },
    { execute: () => executor.createJob(wf),     compensate: () => executor.cancelJob(jobId) },
    { execute: () => logs.initSession(jobId),    compensate: () => logs.deleteSession(jobId) },
  ]
  
  async run() {
    const completed = []
    for (const step of this.steps) {
      try {
        await step.execute()
        completed.push(step)
      } catch (err) {
        // Compensate in reverse
        for (const done of completed.reverse()) await done.compensate()
        throw err
      }
    }
  }
}
```

**When to use:**
- Multi-service transactions (billing + execution + logging must all succeed or all roll back)
- When you can't use a distributed database transaction

**When NOT to use:**
- Single-service operations — a DB transaction is simpler and stronger
- When eventual consistency is acceptable and compensation isn't needed
