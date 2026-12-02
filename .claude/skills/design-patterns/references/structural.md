# Structural Patterns

Patterns that deal with **composition** — how objects and classes are assembled into larger structures.

---

## Adapter

**Problem:** You need to use an existing class/module but its interface is incompatible with what your code expects.

**Structure:**
```
// Existing incompatible interface
class LegacyPaymentGateway {
  processPaymentV1(amount, currency, cardNumber): string
}

// Your expected interface
interface PaymentProvider {
  charge(amount: Money): Result
}

// Adapter wraps the legacy class
class LegacyPaymentAdapter implements PaymentProvider {
  constructor(private legacy: LegacyPaymentGateway) {}
  
  charge(amount: Money): Result {
    const ref = this.legacy.processPaymentV1(
      amount.value, amount.currency, amount.card
    )
    return Result.fromRef(ref)
  }
}
```

**Real example:** Wrapping a third-party Python library's function signature to match your plugin's `execute(context)` interface.

**When to use:**
- Integrating third-party libraries with incompatible APIs
- Making legacy code work with a new system without rewriting it
- Testing: wrapping real implementations to match a mock interface

**When NOT to use:**
- You control both sides — just align the interfaces directly
- The adaptation is trivial (rename one field) — inline it

---

## Decorator

**Problem:** You want to add behavior to an object dynamically, without modifying its class or subclassing.

**Structure:**
```
interface Logger {
  log(msg: string): void
}

class ConsoleLogger implements Logger {
  log(msg) { console.log(msg) }
}

class TimestampDecorator implements Logger {
  constructor(private inner: Logger) {}
  log(msg) { this.inner.log(`[${Date.now()}] ${msg}`) }
}

class LevelDecorator implements Logger {
  constructor(private inner: Logger, private level: string) {}
  log(msg) { this.inner.log(`[${this.level}] ${msg}`) }
}

// Compose:
const logger = new LevelDecorator(
  new TimestampDecorator(new ConsoleLogger()), 
  "INFO"
)
```

**Real example (Tensorify):** Wrapping an HTTP node executor with a retry decorator, then a timeout decorator, then a logging decorator — each adds one concern, all composable.

**When to use:**
- Adding cross-cutting concerns: logging, auth, caching, retry, rate limiting
- When subclassing would cause an explosion of combinations
- When you want to compose behaviors at runtime

**When NOT to use:**
- You only need to add behavior in one place permanently — just add it to the class
- The decoration order matters in complex/non-obvious ways — consider Middleware chain instead

---

## Facade

**Problem:** A subsystem is complex with many moving parts. Callers shouldn't need to know the internals.

**Structure:**
```
// Complex subsystem
class JobQueue { ... }
class ContainerOrchestrator { ... }
class OutputStreamer { ... }
class MetricsRecorder { ... }

// Facade hides all of it
class ExecutorService {
  run(workflow: Workflow): RunResult {
    const job = this.queue.enqueue(workflow)
    const container = this.orchestrator.spin(job)
    const output = this.streamer.collect(container)
    this.metrics.record(job, output)
    return output
  }
}
```

**Real example (Tensorify):** `executor.tensorify.io` is itself a Facade — triggers doesn't know about BullMQ, k3s, or output streaming. It just calls `ExecutorService.run(workflow)`.

**When to use:**
- Simplifying a complex subsystem for external callers
- Service-to-service boundaries (each service is a Facade over its internals)
- When you want to decouple callers from implementation details

**When NOT to use:**
- The subsystem is simple — a facade adds indirection for no reason
- Callers legitimately need fine-grained control over the subsystem

---

## Proxy

**Problem:** You need to control access to an object — for lazy loading, access control, caching, or logging.

**Types:**
- **Virtual Proxy:** Defers expensive creation until first use
- **Protection Proxy:** Controls access based on permissions
- **Caching Proxy:** Returns cached results instead of calling through

**Real example:** A `WorkflowProxy` that checks if the user has permission to run a workflow before delegating to the real `WorkflowRunner`. The caller doesn't know a proxy is in the middle.

**When to use:**
- You need lazy initialization of expensive objects
- You need to add access control without modifying the real object
- Caching: you want transparent result caching on an interface

**When NOT to use:**
- Adds latency without benefit (don't proxy cheap operations)
- When Decorator would be simpler (Proxy vs Decorator is subtle: Proxy controls access, Decorator adds behavior)

---

## Composite

**Problem:** You need to treat individual objects and compositions of objects uniformly — tree structures.

**Real example:** A workflow node tree where a `SequenceNode` contains other nodes (including other `SequenceNode`s), and every node has the same `execute(context)` interface.

**When to use:**
- Tree structures: file systems, UI component trees, workflow DAGs
- When clients should treat leaf nodes and container nodes identically

**When NOT to use:**
- Your structure isn't actually recursive/tree-shaped — don't force it

---

## Bridge

**Problem:** You want to decouple an abstraction from its implementation so both can vary independently — avoiding a Cartesian explosion of subclasses.

**Real example:** A `Notifier` abstraction (Email, SMS, Push) decoupled from a `Formatter` implementation (Plain, HTML, Markdown) — 3 notifiers × 3 formatters = 9 combinations without 9 subclasses.

**When to use:**
- Two orthogonal dimensions of variation (type × format, platform × feature)
- When subclassing both dimensions would create N×M classes

**When NOT to use:**
- Only one dimension varies — Strategy is simpler
