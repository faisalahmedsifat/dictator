# Behavioral Patterns

Patterns that deal with **communication and responsibility** between objects.

---

## Strategy

**Problem:** You have multiple algorithms or behaviors that are interchangeable. The caller shouldn't be coupled to a specific one.

**Structure:**
```
interface ExecutionStrategy {
  run(workflow: Workflow): Output
  cleanup(runId: string): void
}

class TestModeStrategy implements ExecutionStrategy {
  run(workflow) { /* spin up Job, wait, teardown */ }
  cleanup(runId) { /* delete completed Job */ }
}

class ServerModeStrategy implements ExecutionStrategy {
  run(workflow) { /* create Deployment, expose endpoint */ }
  cleanup(runId) { /* scale Deployment to 0 or delete */ }
}

class WorkflowRunner {
  constructor(private strategy: ExecutionStrategy) {}
  execute(workflow) { return this.strategy.run(workflow) }
}
```

**Real example (Tensorify):** Test mode vs server mode. Both execute a workflow, but the underlying mechanics are completely different. Strategy lets you swap modes without touching `WorkflowRunner`.

**When to use:**
- Multiple variants of an algorithm that must be swappable
- Runtime selection of behavior based on config or user choice
- Eliminating large `if/else` or `switch` blocks based on a type field

**When NOT to use:**
- You only have one algorithm — don't abstract until you have the second
- The variants are trivially small — a simple conditional is fine

---

## Observer (Event/Pub-Sub)

**Problem:** When one object changes state, others need to be notified — but you don't want tight coupling between them.

**Structure:**
```
interface EventBus {
  emit(event: string, payload: any): void
  on(event: string, handler: Function): void
}

// Publisher
jobRunner.on('complete', (result) => metricsService.record(result))
jobRunner.on('complete', (result) => notificationService.send(result))
jobRunner.on('failed', (error) => alertService.trigger(error))

// Publisher just emits — doesn't know who's listening
jobRunner.emit('complete', { jobId, output })
```

**Real example (Tensorify):** When a workflow run completes, multiple things happen: output is returned, metrics are recorded, the hook is acknowledged, logs are flushed. Observer decouples these reactions from the runner itself.

**When to use:**
- One event needs to trigger multiple independent reactions
- You want to add/remove reactions without modifying the source
- Cross-service notifications (webhooks are Observer over HTTP)

**When NOT to use:**
- Simple sequential calls — don't add event bus overhead for 2 subscribers
- When order of execution matters and must be guaranteed — Observer ordering is unreliable

---

## Command

**Problem:** You want to encapsulate a request as an object — enabling queuing, logging, undo, or retry of operations.

**Structure:**
```
interface Command {
  execute(): Result
  undo(): void  // optional
}

class RunWorkflowCommand implements Command {
  constructor(private workflow: Workflow, private runner: Runner) {}
  execute() { return this.runner.run(this.workflow) }
  undo() { this.runner.cancel(this.workflow.id) }
}

// Commands can be queued, serialized, retried:
queue.push(new RunWorkflowCommand(workflow, runner))
```

**Real example:** BullMQ jobs are Commands — they encapsulate the work, can be retried, have metadata, and can be inspected in a queue.

**When to use:**
- Undo/redo functionality
- Job queues (each job is a command object)
- Audit logging (log the command, not the side effect)
- Retry logic with full context

**When NOT to use:**
- Simple one-shot calls with no retry/undo need — overkill

---

## Chain of Responsibility

**Problem:** A request passes through a series of handlers. Each handler decides to process it, pass it along, or stop the chain.

**Structure:**
```
interface Middleware {
  handle(request: Request, next: () => Response): Response
}

class AuthMiddleware implements Middleware {
  handle(req, next) {
    if (!req.token) throw new UnauthorizedError()
    return next()
  }
}

class RateLimitMiddleware implements Middleware { ... }
class LoggingMiddleware implements Middleware { ... }

// Chain: Auth → RateLimit → Logging → Handler
```

**Real example (Tensorify):** Incoming hook requests go through: auth check → rate limit → payload validation → workflow lookup → execution. Each step can short-circuit.

**When to use:**
- HTTP middleware pipelines
- Request validation chains
- Processing pipelines where any step can reject/transform

**When NOT to use:**
- Linear processing where every step always runs — use Pipeline instead
- When you need all handlers to run regardless of prior results

---

## Template Method

**Problem:** An algorithm has a fixed skeleton, but some steps need to be customized by subclasses or implementors.

**Structure:**
```
abstract class WorkflowExecutor {
  // Template method — fixed algorithm
  final run(workflow: Workflow): Output {
    this.setup()
    const result = this.execute(workflow)  // abstract
    this.teardown()
    return result
  }
  
  abstract execute(workflow: Workflow): Output
  
  setup() { /* default: log start */ }
  teardown() { /* default: log end */ }
}
```

**When to use:**
- Multiple implementations share the same algorithm skeleton
- You want to enforce a sequence (setup → execute → teardown always happens)

**When NOT to use:**
- Strategy is usually more flexible (composition > inheritance)
- When there's only one implementation

---

## State

**Problem:** An object's behavior changes based on its internal state, and it needs to transition between states explicitly.

**Structure:**
```
type JobState = 'pending' | 'running' | 'completed' | 'failed'

class Job {
  state: JobState = 'pending'
  
  start() {
    if (this.state !== 'pending') throw new Error('Cannot start')
    this.state = 'running'
  }
  
  complete(output) {
    if (this.state !== 'running') throw new Error('Cannot complete')
    this.state = 'completed'
    this.output = output
  }
}
```

**When to use:**
- Object has distinct states with different valid operations per state
- Many `if (this.status === X)` checks throughout the codebase — consolidate into State
- Workflow engines, order processing, job lifecycle

**When NOT to use:**
- Only 2 states (a boolean flag is fine)
- States don't restrict which operations are valid
